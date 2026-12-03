"""Fictitious demo data (never in production). All names/numbers are invented.

Creates contacts, lists, tasks, notes, an event, a reminder and a few fictitious
conversations imported as `authorized_import`, then analyses them with the real
pipeline so the inbox shows real (rules-engine) results.
"""

from __future__ import annotations

import json
import uuid
from datetime import timedelta

from sqlalchemy import select

from junin.config import get_settings
from junin.db import session_scope
from junin.intelligence.pipeline import analyze_window, assign_window
from junin.models import CalendarEvent, Contact, Membership, Note, Project, Reminder, Task, TaskList, User
from junin.security.crypto import encrypt, lookup_hash
from junin.services.audit import audit
from junin.services.ingest import ingest_envelope
from junin.timeutil import at_local, local_date, utcnow

DEMO_TAG = "demo"

CONVERSATIONS: list[tuple[str, str, list[tuple[str, str, int]]]] = [
    # (contact name, fictitious ref, [(direction, body, minutes ago)])
    (
        "Cliente Fictício Alfa",
        "5500000000001@c.us",
        [
            ("incoming", "Bom dia! Consegue me enviar a proposta revisada até amanhã às 10h?", 50),
            ("incoming", "Preciso apresentar para a diretoria.", 49),
        ],
    ),
    (
        "Fornecedora Fictícia Beta",
        "5500000000002@c.us",
        [
            ("outgoing", "Vou conferir o pagamento da parcela A até sexta.", 300),
            ("incoming", "Cadê o pagamento da parcela A? Já venceu, preciso urgente.", 40),
        ],
    ),
    (
        "Parceiro Fictício Gama",
        "5500000000003@c.us",
        [
            ("incoming", "Podemos fazer a reunião de alinhamento na quinta às 15h?", 120),
        ],
    ),
    (
        "Contato Fictício Delta",
        "5500000000004@c.us",
        [
            ("incoming", "Kkkk vi o jogo ontem, que vitória!", 30),
        ],
    ),
]


def seed_demo(email: str | None) -> str:
    s = get_settings()
    if s.is_production:
        raise RuntimeError("seed-demo é proibido em produção")
    with session_scope() as db:
        q = select(User)
        if email:
            q = q.where(User.email == email.strip().lower())
        user = db.scalars(q.order_by(User.created_at)).first()
        if user is None:
            raise RuntimeError("Crie o titular antes (junin create-owner).")
        ws_id = db.scalar(select(Membership.workspace_id).where(Membership.user_id == user.id))
        assert ws_id is not None
        zone = user.timezone
        if db.scalar(select(Project.id).where(Project.workspace_id == ws_id, Project.tags.contains([DEMO_TAG]))):
            return json.dumps({"status": "already_seeded"})
        now = utcnow()
        today = local_date(now, zone)
        project = Project(workspace_id=ws_id, name="Projeto Fictício Aurora", description="Projeto de demonstração.", tags=[DEMO_TAG])
        work = TaskList(workspace_id=ws_id, name="Trabalho", color="#244A3D", sort_order=0)
        home = TaskList(workspace_id=ws_id, name="Pessoal", color="#629A80", sort_order=1)
        db.add_all([project, work, home])
        db.flush()

        def due(days: int, hour: int) -> dict[str, object]:
            at = at_local(today + timedelta(days=days), f"{hour:02d}:00", zone)
            return {"due_at": at, "due_sort": at}

        db.add_all(
            [
                Task(workspace_id=ws_id, list_id=work.id, project_id=project.id, title="Revisar cronograma do Projeto Aurora", priority="high", tags=[DEMO_TAG], timezone=zone, **due(0, 17)),
                Task(workspace_id=ws_id, list_id=work.id, title="Enviar relatório mensal fictício", tags=[DEMO_TAG], timezone=zone, **due(-1, 12)),
                Task(workspace_id=ws_id, list_id=home.id, title="Comprar presente fictício", tags=[DEMO_TAG], timezone=zone, **due(3, 9)),
                Task(workspace_id=ws_id, list_id=home.id, title="Organizar documentos", tags=[DEMO_TAG], timezone=zone),
            ]
        )
        db.add_all(
            [
                Note(
                    workspace_id=ws_id,
                    title="Ideias para o Projeto Aurora",
                    body="- Simplificar onboarding\n- Revisar orçamento fictício",
                    tags=[DEMO_TAG, "ideias"],
                    project_id=project.id,
                    pinned=True,
                ),
                Note(workspace_id=ws_id, title="Checklist de viagem fictícia", body="Documentos, carregador, guarda-chuva.", tags=[DEMO_TAG]),
            ]
        )
        start = at_local(today + timedelta(days=1), "14:00", zone)
        event = CalendarEvent(workspace_id=ws_id, title="Reunião fictícia com equipe", start_at=start, end_at=start + timedelta(hours=1), start_sort=start, timezone=zone, location="Sala virtual")
        db.add(event)
        rem_at = at_local(today + timedelta(days=1), "09:00", zone)
        db.add(Reminder(workspace_id=ws_id, subject="Pagar conta fictícia de luz", schedule_at=rem_at, next_run_at=rem_at, timezone=zone))
        db.flush()

        windows: set[uuid.UUID] = set()
        ingested = 0
        for name, ref, msgs in CONVERSATIONS:
            contact = Contact(
                workspace_id=ws_id,
                display_name=name,
                source="whatsapp",
                allowed=True,
                allowed_at=now,
                professional=True,
                external_ref_hash=lookup_hash(ref),
                notes="Contato fictício de demonstração.",
            )
            db.add(contact)
            db.flush()
            contact.external_ref_enc = encrypt(ref, f"{ws_id}:contact_ref")
            for i, (direction, body, ago) in enumerate(msgs):
                env = {
                    "schema_version": "1.0",
                    "source": "authorized_import",
                    "connection_id": "demo-seed",
                    "external_id": f"demo-{contact.id}-{i}",
                    "contact_external_ref": ref,
                    "chat_kind": "direct",
                    "direction": direction,
                    "occurred_at": (now - timedelta(minutes=ago)).isoformat(),
                    "kind": "text",
                    "body": body,
                }
                res = ingest_envelope(db, ws_id, env, contact_override=contact, analyze=False)
                if res.message_id and res.status == "created":
                    ingested += 1
                    wid = assign_window(db, res.message_id)
                    if wid:
                        windows.add(wid)
        db.flush()
        for wid in windows:
            analyze_window(db, wid)
        audit(db, ws_id, f"user:{user.id}", "demo.seeded", "workspace", ws_id)
        return json.dumps({"status": "seeded", "messages": ingested, "windows_analyzed": len(windows)})
