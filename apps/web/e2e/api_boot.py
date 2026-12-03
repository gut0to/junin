"""Boot an isolated API for Playwright: fresh schema, fictitious owner and demo data.

Refuses to run unless APP_ENV=test and the database name ends with `_e2e`.
Run with: uv run --directory ../api python ../web/e2e/api_boot.py
"""

from __future__ import annotations

import os
import sys

import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


def main() -> None:
    from junin.config import get_settings

    s = get_settings()
    db_name = make_url(s.database_url).database or ""
    if s.app_env != "test" or not db_name.endswith("_e2e"):
        sys.exit("api_boot: recusado (exige APP_ENV=test e banco *_e2e)")
    engine = create_engine(s.database_url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    engine.dispose()
    api_dir = os.getcwd()
    command.upgrade(Config(os.path.join(api_dir, "alembic.ini")), "head")

    from junin.db import session_scope
    from junin.seed import seed_demo
    from junin.services.auth import create_owner

    email = os.environ["E2E_EMAIL"]
    with session_scope() as db:
        create_owner(db, email, os.environ["E2E_PASSWORD"], "Júnior Teste", "America/Sao_Paulo")
    print(seed_demo(email), flush=True)

    from junin.main import create_app

    uvicorn.run(create_app(), host="127.0.0.1", port=int(os.environ.get("E2E_API_PORT", "8001")), log_level="warning")


if __name__ == "__main__":
    main()
