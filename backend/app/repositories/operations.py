"""Running it: jobs (the queue), webhooks + deliveries, usage per day, eval runs."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.db.models import EvalRun, Job, Usage, Webhook, WebhookDelivery
from app.repositories.base import OrgRepository


class JobRepository(OrgRepository):
    def add(self, kind: str, *, document_id: uuid.UUID | None = None, payload: dict[str, object] | None = None) -> Job:
        job = Job(org_id=self.org_id, kind=kind, document_id=document_id, payload=payload or {}, status="queued")
        self.session.add(job)
        self.session.flush()
        return job

    def active_for_document(self, document_id: uuid.UUID) -> Job | None:
        return self.session.scalar(
            select(Job).where(
                Job.org_id == self.org_id,
                Job.document_id == document_id,
                Job.kind == "process",
                Job.status.in_(("queued", "running")),
            )
        )

    def retries_since(self, since: datetime) -> int:
        """Attempts beyond the first, over jobs created since `since` (the pipeline view's "retries")."""
        return (
            self.session.scalar(
                select(func.coalesce(func.sum(func.greatest(Job.attempts - 1, 0)), 0)).where(
                    Job.org_id == self.org_id, Job.kind == "process", Job.created_at >= since
                )
            )
            or 0
        )


class WebhookRepository(OrgRepository):
    def list(self) -> list[Webhook]:
        return list(
            self.session.scalars(
                select(Webhook).where(Webhook.org_id == self.org_id).order_by(Webhook.created_at)
            ).all()
        )

    def get(self, webhook_id: uuid.UUID) -> Webhook | None:
        return self.session.scalar(select(Webhook).where(Webhook.org_id == self.org_id, Webhook.id == webhook_id))

    def subscribed(self, event: str) -> list[Webhook]:
        return list(
            self.session.scalars(
                select(Webhook).where(
                    Webhook.org_id == self.org_id, Webhook.enabled.is_(True), Webhook.events.any(event)
                )
            ).all()
        )

    def delivery(self, delivery_id: uuid.UUID) -> WebhookDelivery | None:
        return self.session.scalar(
            select(WebhookDelivery).where(WebhookDelivery.org_id == self.org_id, WebhookDelivery.id == delivery_id)
        )

    def deliveries(self, webhook_id: uuid.UUID, limit: int = 100) -> list[WebhookDelivery]:
        return list(
            self.session.scalars(
                select(WebhookDelivery)
                .where(WebhookDelivery.org_id == self.org_id, WebhookDelivery.webhook_id == webhook_id)
                .order_by(WebhookDelivery.created_at.desc())
                .limit(limit)
            ).all()
        )

    def last_status(self, webhook_id: uuid.UUID) -> str | None:
        return self.session.scalar(
            select(WebhookDelivery.status)
            .where(WebhookDelivery.org_id == self.org_id, WebhookDelivery.webhook_id == webhook_id)
            .order_by(WebhookDelivery.created_at.desc())
            .limit(1)
        )

    def failed_recent(self, webhook_id: uuid.UUID) -> int:
        since = datetime.now(UTC) - timedelta(hours=24)
        return (
            self.session.scalar(
                select(func.count()).where(
                    WebhookDelivery.org_id == self.org_id,
                    WebhookDelivery.webhook_id == webhook_id,
                    WebhookDelivery.status == "failed",
                    WebhookDelivery.created_at >= since,
                )
            )
            or 0
        )


class UsageRepository(OrgRepository):
    def add(self, day: date, *, pages: int = 0, documents: int = 0, cost_usd: float = 0.0) -> None:
        """Upsert: one row per org per day, counters added atomically (two workers may finish at once)."""
        if not (pages or documents or cost_usd):
            return
        stmt = insert(Usage).values(org_id=self.org_id, day=day, pages=pages, documents=documents, cost_usd=cost_usd)
        stmt = stmt.on_conflict_do_update(
            index_elements=[Usage.org_id, Usage.day],
            set_={
                "pages": Usage.pages + stmt.excluded.pages,
                "documents": Usage.documents + stmt.excluded.documents,
                "cost_usd": Usage.cost_usd + stmt.excluded.cost_usd,
            },
        )
        self.session.execute(stmt)

    def between(self, start: date, end: date) -> list[Usage]:
        return list(
            self.session.scalars(
                select(Usage)
                .where(Usage.org_id == self.org_id, Usage.day >= start, Usage.day < end)
                .order_by(Usage.day)
            ).all()
        )

    def cost_between(self, start: date, end: date) -> float:
        return float(
            self.session.scalar(
                select(func.coalesce(func.sum(Usage.cost_usd), 0.0)).where(
                    Usage.org_id == self.org_id, Usage.day >= start, Usage.day < end
                )
            )
            or 0.0
        )


class EvalRepository(OrgRepository):
    def list(self) -> list[EvalRun]:
        """This org's runs plus shared ones (org_id NULL), newest first."""
        return list(
            self.session.scalars(
                select(EvalRun)
                .where((EvalRun.org_id == self.org_id) | EvalRun.org_id.is_(None))
                .order_by(EvalRun.created_at.desc())
                .limit(200)
            ).all()
        )

    def get(self, run_id: uuid.UUID) -> EvalRun | None:
        return self.session.scalar(
            select(EvalRun).where(
                EvalRun.id == run_id, (EvalRun.org_id == self.org_id) | EvalRun.org_id.is_(None)
            )
        )
