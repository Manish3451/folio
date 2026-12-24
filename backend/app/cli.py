"""Command line for local runs and operations.

uv run python -m app.cli migrate                              # alembic upgrade head on DATABASE_URL
uv run python -m app.cli seed-demo --email you@example.com    # a demo org you can sign in to (dev auth)
uv run python -m app.cli worker                               # the worker loop (when WORKER_MODE is not inline)
uv run python -m app.cli sweep                                # run due jobs once and exit (a cron could call this)
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from sqlalchemy import select

from app.auth.dev import dev_user_id
from app.core.config import get_settings
from app.db.models import Membership, Org
from app.db.session import system_session
from app.ports import Identity
from app.repositories.accounts import AccountsDirectory
from app.schemas.api import OrgCreate
from app.services.orgs import create_org

DEMO_ORG = "Harbor & Pine Distribution (demo)"
BACKEND_DIR = Path(__file__).resolve().parents[1]


def migrate() -> None:
    from alembic import command
    from alembic.config import Config

    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    print("database is at the newest migration")


def seed_demo(email: str) -> None:
    """Idempotent: running it twice keeps one demo org. The user id is the dev-auth id of that email."""
    settings = get_settings()
    identity = Identity(user_id=dev_user_id(email), email=email.strip().lower(), name=email.split("@")[0])
    with system_session() as s:
        directory = AccountsDirectory(s)
        user = directory.upsert_user(identity)
        existing = s.scalar(
            select(Org)
            .join(Membership, Membership.org_id == Org.id)
            .where(Membership.user_id == user.id, Org.name == DEMO_ORG)
        )
        if existing is not None:
            print(f"demo org already there: {existing.id}")
            return
        org = create_org(s, settings, identity, OrgCreate(name=DEMO_ORG, template="insurance_claim"))
        print(f"demo org {org.id} created for {identity.email} (owner)")
        print("schemas: invoice, claim_form, policy, medical_report; default rules seeded")
    if settings.auth_mode == "dev":
        print(f"sign in on the dev login with {identity.email}, or send the header X-Dev-User: {identity.email}")


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="Folio operations")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="upgrade the database to the newest migration")
    seed = sub.add_parser("seed-demo", help="create a demo org (invoice + insurance claim templates)")
    seed.add_argument("--email", required=True)
    sub.add_parser("worker", help="run the worker loop until Ctrl+C")
    sweep_cmd = sub.add_parser("sweep", help="run due jobs once, then exit")
    sweep_cmd.add_argument("--limit", type=int, default=50)
    args = parser.parse_args(argv)

    if args.command == "migrate":
        migrate()
    elif args.command == "seed-demo":
        seed_demo(args.email)
    elif args.command == "worker":
        from app.worker.runner import run_forever

        print("worker running (Ctrl+C to stop)")
        try:
            run_forever()
        except KeyboardInterrupt:
            print("worker stopped")
    else:
        from app.worker.runner import sweep

        print(f"{sweep(limit=args.limit)} job(s) run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
