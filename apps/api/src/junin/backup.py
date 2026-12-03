"""Encrypted backup and verified restore (R20 / docs/10).

Backup = tar.gz(db.dump [pg_dump -Fc], media/, manifest.json) encrypted with
AES-256-GCM in authenticated chunks (truncation-safe) using BACKUP_ENCRYPTION_KEY,
which lives outside the archive. A sidecar manifest carries the checksum.
WhatsApp session data is never included. Restore verifies checksum, restores
into the target database, migrates, re-applies tombstones and checks counts.
"""

from __future__ import annotations

import base64
import io
import json
import os
import shutil
import struct
import subprocess
import tarfile
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import create_engine, text

from junin.config import get_settings
from junin.security.crypto import sha256_hex
from junin.timeutil import utcnow

MAGIC = b"JNBK1"
CHUNK = 1024 * 1024
COUNT_TABLES = ["users", "workspaces", "contacts", "messages", "tasks", "notes", "calendar_events", "reminders", "obligations", "alerts", "memory_facts"]


def _key() -> bytes:
    raw = get_settings().backup_encryption_key
    if not raw:
        raise RuntimeError("BACKUP_ENCRYPTION_KEY não configurada")
    key = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    if len(key) != 32:
        raise RuntimeError("BACKUP_ENCRYPTION_KEY deve ter 32 bytes em base64")
    return key


def encrypt_stream(src: io.BufferedIOBase, dst: io.BufferedIOBase, key: bytes) -> None:
    aes = AESGCM(key)
    dst.write(MAGIC)
    idx = 0
    data = src.read(CHUNK)
    while True:
        nxt = src.read(CHUNK)
        final = not nxt
        nonce = os.urandom(12)
        ct = aes.encrypt(nonce, data, f"junin-backup:{idx}:{int(final)}".encode())
        dst.write(struct.pack(">I", len(ct)) + nonce + ct)
        if final:
            break
        data, idx = nxt, idx + 1


def decrypt_stream(src: io.BufferedIOBase, dst: io.BufferedIOBase, key: bytes) -> None:
    aes = AESGCM(key)
    if src.read(len(MAGIC)) != MAGIC:
        raise ValueError("arquivo não é um backup Junin")
    idx = 0
    while True:
        head = src.read(4)
        if len(head) < 4:
            raise ValueError("backup truncado")
        (n,) = struct.unpack(">I", head)
        nonce = src.read(12)
        ct = src.read(n)
        peek = src.read(1)
        final = not peek
        dst.write(aes.decrypt(nonce, ct, f"junin-backup:{idx}:{int(final)}".encode()))
        if final:
            return
        src.seek(-1, io.SEEK_CUR)
        idx += 1


def _pg_url(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://")


def _counts(url: str) -> dict[str, int]:
    eng = create_engine(url)
    try:
        with eng.connect() as conn:
            return {t: int(conn.execute(text(f"SELECT count(*) FROM {t}")).scalar() or 0) for t in COUNT_TABLES}  # noqa: S608 - fixed table list
    finally:
        eng.dispose()


def _revision(url: str) -> str | None:
    eng = create_engine(url)
    try:
        with eng.connect() as conn:
            return conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    finally:
        eng.dispose()


def backup(output_dir: str | None = None) -> str:
    s = get_settings()
    key = _key()
    out_dir = Path(output_dir or s.backup_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = utcnow().strftime("%Y%m%dT%H%M%SZ")
    name = f"junin-backup-{stamp}"
    with tempfile.TemporaryDirectory() as tmp:
        dump = Path(tmp) / "db.dump"
        subprocess.run(["pg_dump", "-Fc", "--no-owner", "-f", str(dump), _pg_url(s.database_url)], check=True)  # noqa: S603,S607
        manifest: dict[str, Any] = {
            "format": "junin-backup-v1",
            "created_at": utcnow().isoformat(),
            "app_version": "0.1.0",
            "alembic_revision": _revision(s.database_url),
            "counts": _counts(s.database_url),
            "includes": ["database", "media"],
            "excludes": ["whatsapp_session", "secrets", ".env"],
            "db_sha256": sha256_hex(dump.read_bytes()),
        }
        tar_path = Path(tmp) / "bundle.tar.gz"
        with tarfile.open(tar_path, "w:gz") as tar:
            tar.add(dump, arcname="db.dump")
            media = Path(s.media_dir)
            if media.is_dir():
                tar.add(media, arcname="media")
            info = tarfile.TarInfo("manifest.json")
            payload = json.dumps(manifest, indent=2).encode()
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
        enc_path = out_dir / f"{name}.jbk"
        with tar_path.open("rb") as src, enc_path.open("wb") as dst:
            encrypt_stream(src, dst, key)  # type: ignore[arg-type]
    os.chmod(enc_path, 0o600)
    sidecar = {**manifest, "file": enc_path.name, "sha256": sha256_hex(enc_path.read_bytes()), "encryption": "AES-256-GCM chunked, key BACKUP_ENCRYPTION_KEY"}
    side_path = out_dir / f"{name}.manifest.json"
    side_path.write_text(json.dumps(sidecar, indent=2), encoding="utf-8")
    _prune(out_dir, s.retention_backups_days)
    return json.dumps({"backup": str(enc_path), "manifest": str(side_path), "counts": manifest["counts"]}, ensure_ascii=False)


def _prune(out_dir: Path, days: int) -> None:
    cutoff = utcnow() - timedelta(days=days)
    for f in out_dir.glob("junin-backup-*.jbk"):
        stamp = f.stem.removeprefix("junin-backup-")
        try:
            from datetime import UTC, datetime

            created = datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        except ValueError:
            continue
        if created < cutoff:
            f.unlink(missing_ok=True)
            (out_dir / f"{f.stem}.manifest.json").unlink(missing_ok=True)


def apply_tombstones(url: str) -> int:
    """Re-apply deletions recorded after the backup was taken."""
    path = Path(get_settings().tombstone_file)
    if not path.exists():
        return 0
    eng = create_engine(url)
    applied = 0
    try:
        with eng.begin() as conn:
            for line in path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                t = json.loads(line)
                ws = uuid.UUID(t["workspace_id"])
                if t["kind"] == "contact":
                    res = conn.execute(
                        text("DELETE FROM contacts WHERE workspace_id=:ws AND (id=:id OR (external_ref_hash IS NOT NULL AND external_ref_hash=:h))"),
                        {"ws": ws, "id": uuid.UUID(t["contact_id"]), "h": t.get("external_ref_hash")},
                    )
                    applied += int(res.rowcount or 0)
                elif t["kind"] == "workspace_content":
                    for table in ("contacts", "tasks", "task_lists", "notes", "projects", "calendar_events", "reminders", "chat_sessions"):
                        res = conn.execute(text(f"DELETE FROM {table} WHERE workspace_id=:ws AND created_at <= :at"), {"ws": ws, "at": t["at"]})  # noqa: S608
                        applied += int(res.rowcount or 0)
    finally:
        eng.dispose()
    return applied


def restore(file: str, target_url: str | None = None) -> str:
    s = get_settings()
    key = _key()
    enc = Path(file)
    side = enc.with_name(enc.stem + ".manifest.json")
    if side.exists():
        expected = json.loads(side.read_text(encoding="utf-8"))["sha256"]
        if sha256_hex(enc.read_bytes()) != expected:
            raise RuntimeError("checksum do backup não confere")
    target = target_url or s.database_url
    with tempfile.TemporaryDirectory() as tmp:
        bundle = Path(tmp) / "bundle.tar.gz"
        with enc.open("rb") as src, bundle.open("wb") as dst:
            decrypt_stream(src, dst, key)  # type: ignore[arg-type]
        with tarfile.open(bundle, "r:gz") as tar:
            tar.extractall(tmp, filter="data")
        manifest = json.loads((Path(tmp) / "manifest.json").read_text(encoding="utf-8"))
        dump = Path(tmp) / "db.dump"
        if sha256_hex(dump.read_bytes()) != manifest["db_sha256"]:
            raise RuntimeError("checksum do dump não confere")
        subprocess.run(["pg_restore", "--clean", "--if-exists", "--no-owner", "-d", _pg_url(target), str(dump)], check=True)  # noqa: S603,S607
        from alembic import command
        from alembic.config import Config

        cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
        cfg.attributes["database_url"] = target
        command.upgrade(cfg, "head")
        removed = apply_tombstones(target)
        counts = _counts(target)
        media_src = Path(tmp) / "media"
        if media_src.is_dir() and target == s.database_url:
            shutil.copytree(media_src, s.media_dir, dirs_exist_ok=True)
    mismatches = {k: (manifest["counts"][k], counts[k]) for k in COUNT_TABLES if counts[k] > manifest["counts"].get(k, 0)}
    return json.dumps(
        {"restored_to": "target" if target_url else "DATABASE_URL", "backup_created_at": manifest["created_at"], "tombstones_applied": removed, "counts": counts, "unexpected_growth": mismatches},
        ensure_ascii=False,
    )
