"""Numbers about the org's own documents: the live pipeline board and the analytics page.

Every number is computed from stored rows (documents, pages, review items, jobs). Nothing is estimated.

    straight-through rate = documents finished as done WITHOUT ever going to a person / documents finished
    review rate           = documents that got a review item / documents finished
    seconds per document  = done_at - created_at (upload to final status, queue time included)
"""

from __future__ import annotations

import math
import statistics
import uuid
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import OrgContext
from app.core.config import Settings
from app.db.models import Document, ReviewItem
from app.repositories.accounts import MembersRepository
from app.repositories.documents import DocumentRepository
from app.repositories.operations import JobRepository
from app.schemas import api

COLUMNS = ("queued", "reading", "classifying", "extracting", "verifying")
FINISHED = ("done", "needs_review", "failed")


def _seconds(doc: Document) -> float | None:
    if doc.done_at is None or doc.created_at is None:
        return None
    return max(0.0, (doc.done_at - doc.created_at).total_seconds())


def _percentile(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile (q in 0..1); None when there is nothing to measure."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(0, min(len(ordered) - 1, math.ceil(q * len(ordered)) - 1))
    return round(ordered[rank], 2)


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values), 2) if values else None


def pipeline_view(session: Session, ctx: OrgContext, settings: Settings) -> api.PipelineView:
    repo = DocumentRepository(session, ctx.org_id)
    flying = repo.in_flight()
    oldest = min((d.created_at for d in flying), default=datetime.now(UTC))
    pages_read = repo.page_read_counts([d.id for d in flying], oldest)
    columns: dict[str, list[api.PipelineCard]] = {c: [] for c in COLUMNS}
    for d in flying:
        columns[d.status].append(
            api.PipelineCard(
                document_id=d.id,
                filename=d.filename,
                status=d.status,  # type: ignore[arg-type]
                page_count=d.page_count,
                pages_read=pages_read.get(d.id, 0),
                since=d.started_at or d.created_at,
            )
        )
    midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    finished = [d for d in repo.since(midnight - timedelta(days=7)) if d.done_at and d.done_at >= midnight]
    started_today = repo.since(midnight)
    pages = [p for rows in repo.pages_for([d.id for d in started_today]).values() for p in rows]
    by_strategy = Counter(p.strategy for p in pages)
    org = MembersRepository(session, ctx.org_id).org()
    return api.PipelineView(
        columns=columns,  # type: ignore[arg-type]
        today=api.PipelineToday(
            pages=len(pages),
            text_pages=by_strategy.get("text", 0),
            ocr_pages=by_strategy.get("ocr", 0),
            vlm_pages=by_strategy.get("vlm", 0),
            retries=int(JobRepository(session, ctx.org_id).retries_since(midnight)),
            median_seconds=_median([s for d in finished if d.status != "failed" and (s := _seconds(d)) is not None]),
            done=sum(1 for d in finished if d.status == "done"),
            needs_review=sum(1 for d in finished if d.status == "needs_review"),
            failed=sum(1 for d in finished if d.status == "failed"),
        ),
        vlm_available=settings.paid_vlm_on and bool((org.settings or {}).get("vlm_enabled")),
    )


def analytics(session: Session, ctx: OrgContext, days: int) -> api.Analytics:
    repo = DocumentRepository(session, ctx.org_id)
    since = datetime.now(UTC) - timedelta(days=days)
    docs = repo.since(since)
    finished = [d for d in docs if d.status in FINISHED]
    items = session.scalars(
        select(ReviewItem).where(
            ReviewItem.org_id == ctx.org_id, ReviewItem.document_id.is_not(None), ReviewItem.created_at >= since
        )
    ).all()
    reviewed: set[uuid.UUID] = {i.document_id for i in items if i.document_id}
    straight = [d for d in finished if d.status == "done" and d.id not in reviewed]
    timed = [s for d in finished if d.status != "failed" and (s := _seconds(d)) is not None]

    start = since.date()
    per_day: dict[date, list[int]] = {start + timedelta(days=i): [0, 0] for i in range(days + 1)}
    for d in finished:
        if d.done_at:
            per_day.setdefault(d.done_at.date(), [0, 0])[0] += 1
    for i in items:
        per_day.setdefault(i.created_at.date(), [0, 0])[1] += 1

    reasons = Counter(r for i in items for r in (i.reasons or []))
    total_reasons = sum(reasons.values())

    by_type: dict[str, list[Document]] = defaultdict(list)
    for d in finished:
        by_type[d.doc_type or "unknown"].append(d)
    type_stats = []
    for doc_type, group in sorted(by_type.items()):
        secs = [s for d in group if d.status != "failed" and (s := _seconds(d)) is not None]
        through = [d for d in group if d.status == "done" and d.id not in reviewed]
        type_stats.append(
            api.TypeStats(
                doc_type=doc_type,
                documents=len(group),
                straight_through=round(len(through) / len(group), 4),
                p50_seconds=_median(secs),
                p95_seconds=_percentile(secs, 0.95),
                cost_per_doc_usd=round(sum(d.cost_usd or 0.0 for d in group) / len(group), 6),
            )
        )

    pages = [p for rows in repo.pages_for([d.id for d in docs]).values() for p in rows]
    strategies = Counter(p.strategy for p in pages)
    return api.Analytics(
        days=days,
        documents=len(docs),
        straight_through_rate=round(len(straight) / len(finished), 4) if finished else None,
        review_rate=round(len({d.id for d in finished} & reviewed) / len(finished), 4) if finished else None,
        median_seconds=_median(timed),
        p95_seconds=_percentile(timed, 0.95),
        per_day=[
            api.AnalyticsDay(day=day, processed=v[0], to_review=v[1])
            for day, v in sorted(per_day.items())
            if day >= start
        ],
        reasons=[
            api.ReasonShare(reason=r, count=n, share=round(n / total_reasons, 4)) for r, n in reasons.most_common()
        ],
        by_type=type_stats,
        strategies={s: strategies.get(s, 0) for s in ("text", "ocr", "vlm")},  # type: ignore[misc]
    )
