"""Operational CLI: `junin <command>`.

Commands: serve, migrate, create-owner, has-owner, reset-password, seed-demo, dispatcher,
check-config, gen-secrets, gen-vapid, backup, restore, eval-rules.
Passwords are read interactively (getpass) or from stdin, never from argv.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys


def _read_password(prompt: str, confirm: bool = True) -> str:
    if not sys.stdin.isatty():
        return sys.stdin.readline().rstrip("\n")
    pw = getpass.getpass(prompt)
    if confirm and getpass.getpass("Confirme a senha: ") != pw:
        print("As senhas não conferem.", file=sys.stderr)
        sys.exit(2)
    return pw


def cmd_migrate(_: argparse.Namespace) -> int:
    from alembic import command
    from alembic.config import Config

    here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    cfg = Config(os.path.join(here, "alembic.ini"))
    command.upgrade(cfg, "head")
    print("Migrações aplicadas.")
    return 0


def cmd_create_owner(args: argparse.Namespace) -> int:
    from junin.db import session_scope
    from junin.errors import AppError
    from junin.services.auth import create_owner

    email = args.email or input("E-mail do titular: ").strip()
    name = args.name or input("Nome de exibição: ").strip() or "Titular"
    password = _read_password("Senha (mín. 12, maiúsc./minúsc. e número): ")
    try:
        with session_scope() as db:
            create_owner(db, email, password, name, args.timezone)
    except AppError as exc:
        print(f"Erro: {exc.detail}", file=sys.stderr)
        return 1
    print("Titular criado. Faça login no aplicativo.")
    return 0


def cmd_has_owner(_: argparse.Namespace) -> int:
    """Exit 0 if an owner account exists, 3 if not (used by the installer)."""
    from sqlalchemy import func, select

    from junin.db import session_scope
    from junin.models import User

    with session_scope() as db:
        return 0 if (db.scalar(select(func.count()).select_from(User)) or 0) > 0 else 3


def cmd_reset_password(args: argparse.Namespace) -> int:
    from junin.db import new_session
    from junin.errors import AppError
    from junin.services.auth import admin_reset_password

    email = args.email or input("E-mail do titular: ").strip()
    password = _read_password("Nova senha: ")
    db = new_session()
    try:
        admin_reset_password(db, email, password)
    except AppError as exc:
        print(f"Erro: {exc.detail}", file=sys.stderr)
        return 1
    finally:
        db.close()
    print("Senha redefinida e sessões revogadas.")
    return 0


def cmd_seed_demo(args: argparse.Namespace) -> int:
    from junin.config import get_settings
    from junin.seed import seed_demo

    if get_settings().is_production:
        print("seed-demo é proibido em produção.", file=sys.stderr)
        return 2
    if not args.yes:
        print("Use --yes para confirmar a criação de dados fictícios de demonstração.", file=sys.stderr)
        return 2
    print(seed_demo(args.email))
    return 0


def cmd_dispatcher(_: argparse.Namespace) -> int:
    from junin.logging_setup import configure_logging
    from junin.worker.dispatcher import run_forever

    configure_logging()
    get_ready()
    run_forever()
    return 0


def get_ready() -> None:
    from junin.config import get_settings

    get_settings().validate_for_boot()


def cmd_check_config(_: argparse.Namespace) -> int:
    from junin.config import ConfigError, get_settings

    try:
        get_settings().validate_for_boot()
    except ConfigError as exc:
        print(f"Configuração inválida: {exc}", file=sys.stderr)
        return 1
    print("Configuração válida.")
    return 0


def cmd_gen_secrets(_: argparse.Namespace) -> int:
    import base64
    import secrets

    print(f"SESSION_SECRET={secrets.token_urlsafe(48)}")
    print(f"CSRF_SECRET={secrets.token_urlsafe(48)}")
    print(f"DATA_ENCRYPTION_KEY={base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip('=')}")
    print(f"BACKUP_ENCRYPTION_KEY={base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip('=')}")
    print(f"WA_SERVICE_TOKEN={secrets.token_urlsafe(48)}")
    print(f"WA_HMAC_KEY={secrets.token_urlsafe(48)}")
    return 0


def cmd_gen_vapid(_: argparse.Namespace) -> int:
    from junin.security.vapid import generate

    pub, priv = generate()
    print(f"VAPID_PUBLIC_KEY={pub}")
    print(f"VAPID_PRIVATE_KEY={priv}")
    return 0


def cmd_backup(args: argparse.Namespace) -> int:
    from junin.backup import backup

    print(backup(args.output))
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    from junin.backup import restore

    if not args.yes:
        print("A restauração substitui o banco de destino. Use --yes para confirmar.", file=sys.stderr)
        return 2
    print(restore(args.file, args.target_url))
    return 0


def cmd_eval_rules(args: argparse.Namespace) -> int:
    from junin.evaluation import run_eval

    report = run_eval(args.dataset)
    print(report)
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run("junin.main:create_app", factory=True, host=args.host, port=args.port, proxy_headers=True, forwarded_allow_ips="*", workers=1)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="junin")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--host", default="0.0.0.0")  # noqa: S104 - inside private container network
    s.add_argument("--port", type=int, default=8000)
    s.set_defaults(fn=cmd_serve)
    sub.add_parser("migrate").set_defaults(fn=cmd_migrate)
    c = sub.add_parser("create-owner")
    c.add_argument("--email")
    c.add_argument("--name")
    c.add_argument("--timezone", default="America/Sao_Paulo")
    c.set_defaults(fn=cmd_create_owner)
    sub.add_parser("has-owner").set_defaults(fn=cmd_has_owner)
    r = sub.add_parser("reset-password")
    r.add_argument("--email")
    r.set_defaults(fn=cmd_reset_password)
    sd = sub.add_parser("seed-demo")
    sd.add_argument("--email", required=False, help="E-mail do titular existente que receberá os dados fictícios")
    sd.add_argument("--yes", action="store_true")
    sd.set_defaults(fn=cmd_seed_demo)
    sub.add_parser("dispatcher").set_defaults(fn=cmd_dispatcher)
    sub.add_parser("check-config").set_defaults(fn=cmd_check_config)
    sub.add_parser("gen-secrets").set_defaults(fn=cmd_gen_secrets)
    sub.add_parser("gen-vapid").set_defaults(fn=cmd_gen_vapid)
    b = sub.add_parser("backup")
    b.add_argument("--output", default=None)
    b.set_defaults(fn=cmd_backup)
    rs = sub.add_parser("restore")
    rs.add_argument("file")
    rs.add_argument("--target-url", default=None, help="Banco de destino (padrão: DATABASE_URL)")
    rs.add_argument("--yes", action="store_true")
    rs.set_defaults(fn=cmd_restore)
    ev = sub.add_parser("eval-rules")
    ev.add_argument("dataset")
    ev.set_defaults(fn=cmd_eval_rules)
    args = p.parse_args(argv)
    return int(args.fn(args))


if __name__ == "__main__":
    raise SystemExit(main())
