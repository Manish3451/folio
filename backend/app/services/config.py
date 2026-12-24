"""Schemas (what to extract) and rules (what to check), edited by admins in the UI.

Schemas are versioned: PUT never edits a row, it adds version N+1 and makes it the active one. Old
extractions keep pointing at the version they were made with, so history stays explainable.

    invoice v1 (inactive) ── extractions from last month
    invoice v2 (active)   ── new uploads

Rule dry run: "what would happen if I added this rule?" on the last N real extractions, writing nothing:

    last N current extractions ─▶ rebuild ParsedDoc + ExtractionResult from rows ─▶ run_checks(rules + candidate)
        ─▶ how many fail it, how many done documents would go to review, review rate before/after
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.auth import OrgContext
from app.db.models import Rule, SchemaRow
from app.docai.schema_tools import to_json_schema, validate_definition
from app.domain.checks import RuleConfig
from app.domain.extraction import Classification
from app.domain.schema import UNKNOWN_TYPE, DocSchema
from app.repositories import mappers
from app.repositories.config import RuleRepository, SchemaRepository
from app.repositories.documents import DocumentRepository
from app.schemas import api
from app.services import events
from app.services.errors import BadRequest, Conflict, NotFound, Unprocessable
from app.services.orgs import seed_rules
from app.services.verification import SavedInputs, check_saved, load_parsed, schema_for
from app.services.views import rule_out, schema_out, schema_summary
from app.verify.catalog import catalog
from app.verify.engine import decide

RESERVED_TYPES = (UNKNOWN_TYPE, "case")
MAX_EXAMPLES = 5


# ---------------- schemas ----------------


def list_schemas(session: Session, ctx: OrgContext) -> list[api.SchemaSummary]:
    repo = SchemaRepository(session, ctx.org_id)
    own = repo.active()
    have = {s.doc_type for s in own}
    return [schema_summary(s) for s in own] + [schema_summary(t) for t in repo.templates() if t.doc_type not in have]


def get_schema(session: Session, ctx: OrgContext, doc_type: str, version: int | None) -> api.SchemaOut:
    repo = SchemaRepository(session, ctx.org_id)
    row = repo.version(doc_type, version) if version else repo.active_for(doc_type)
    if row is not None:
        return schema_out(row, repo.versions(doc_type))
    template = next((t for t in repo.templates() if t.doc_type == doc_type), None)
    if template is None or (version and version != template.version):
        raise NotFound("schema not found")
    return schema_out(template, [template.version])


def _check_definition(definition: DocSchema) -> None:
    if definition.doc_type in RESERVED_TYPES:
        raise Unprocessable(f'"{definition.doc_type}" is a reserved type name')
    problems = validate_definition(definition)
    if problems:
        raise Unprocessable("; ".join(problems))


def _new_row(ctx: OrgContext, definition: DocSchema, version: int) -> SchemaRow:
    definition = definition.model_copy(update={"version": version})
    return SchemaRow(
        org_id=ctx.org_id,
        doc_type=definition.doc_type,
        version=version,
        title=definition.title,
        definition=definition.model_dump(mode="json"),
        json_schema=to_json_schema(definition),
        is_active=True,
        is_template=False,
        created_by=ctx.user_id,
    )


def create_schema(session: Session, ctx: OrgContext, body: api.SchemaCreate) -> api.SchemaOut:
    definition = body.definition
    _check_definition(definition)
    repo = SchemaRepository(session, ctx.org_id)
    if repo.max_version(definition.doc_type):
        raise Conflict(f"{definition.doc_type} already exists; PUT /v1/schemas/{definition.doc_type} adds a version")
    row = _new_row(ctx, definition, 1)
    session.add(row)
    session.flush()
    if not RuleRepository(session, ctx.org_id).list(definition.doc_type):
        seed_rules(session, ctx.org_id, definition.doc_type)
    events.record(session, ctx.org_id, "schema.created", f"{definition.doc_type} v1 created", actor_id=ctx.user_id)
    session.refresh(row)
    return schema_out(row, [1])


def update_schema(session: Session, ctx: OrgContext, doc_type: str, body: api.SchemaCreate) -> api.SchemaOut:
    definition = body.definition.model_copy(update={"doc_type": doc_type})
    _check_definition(definition)
    repo = SchemaRepository(session, ctx.org_id)
    current = repo.max_version(doc_type)
    if not current:
        raise NotFound("schema not found (POST /v1/schemas creates a new type)")
    repo.deactivate(doc_type)
    row = _new_row(ctx, definition, current + 1)
    session.add(row)
    session.flush()
    events.record(
        session, ctx.org_id, "schema.versioned", f"{doc_type} v{current + 1} is now active", actor_id=ctx.user_id
    )
    session.refresh(row)
    return schema_out(row, repo.versions(doc_type))


# ---------------- rules ----------------


def rule_catalog() -> list[api.RuleCheckInfo]:
    return catalog()


def _validated(session: Session, ctx: OrgContext, body: api.RuleIn) -> api.RuleCheckInfo:
    """The catalog entry of the rule's check, after making sure the rule makes sense for this org."""
    info = next((c for c in catalog() if c.check == body.check), None)
    if info is None:
        raise Unprocessable(f"unknown check {body.check!r}; GET /v1/rules/catalog lists them")
    if body.doc_type != "case" and SchemaRepository(session, ctx.org_id).active_for(body.doc_type) is None:
        raise Unprocessable(f"no schema for {body.doc_type!r} in this organisation")
    if "*" not in info.doc_types and body.doc_type not in info.doc_types:
        raise Unprocessable(f"{body.check} does not apply to {body.doc_type}")
    return info


def list_rules(session: Session, ctx: OrgContext, doc_type: str | None) -> list[api.RuleOut]:
    return [rule_out(r) for r in RuleRepository(session, ctx.org_id).list(doc_type)]


def create_rule(session: Session, ctx: OrgContext, body: api.RuleIn) -> api.RuleOut:
    info = _validated(session, ctx, body)
    repo = RuleRepository(session, ctx.org_id)
    if repo.by_name(body.doc_type, body.name) is not None:
        raise Conflict(f"a rule named {body.name} already exists for {body.doc_type}")
    rule = Rule(org_id=ctx.org_id, kind=info.kind, **body.model_dump())
    session.add(rule)
    session.flush()
    events.record(
        session, ctx.org_id, "rule.created", f"rule {body.name} added to {body.doc_type}", actor_id=ctx.user_id
    )
    session.refresh(rule)
    return rule_out(rule)


def _get_rule(session: Session, ctx: OrgContext, rule_id: uuid.UUID) -> Rule:
    rule = RuleRepository(session, ctx.org_id).get(rule_id)
    if rule is None:
        raise NotFound("rule not found")
    return rule


def update_rule(session: Session, ctx: OrgContext, rule_id: uuid.UUID, body: api.RuleIn) -> api.RuleOut:
    rule = _get_rule(session, ctx, rule_id)
    info = _validated(session, ctx, body)
    other = RuleRepository(session, ctx.org_id).by_name(body.doc_type, body.name)
    if other is not None and other.id != rule.id:
        raise Conflict(f"a rule named {body.name} already exists for {body.doc_type}")
    for key, value in body.model_dump().items():
        setattr(rule, key, value)
    rule.kind = info.kind
    session.flush()
    events.record(session, ctx.org_id, "rule.updated", f"rule {rule.name} changed", actor_id=ctx.user_id)
    session.refresh(rule)
    return rule_out(rule)


def delete_rule(session: Session, ctx: OrgContext, rule_id: uuid.UUID) -> None:
    rule = _get_rule(session, ctx, rule_id)
    events.record(session, ctx.org_id, "rule.deleted", f"rule {rule.name} removed", actor_id=ctx.user_id)
    session.delete(rule)
    session.flush()


def test_rule(session: Session, ctx: OrgContext, body: api.RuleTestRequest) -> api.RuleTestResult:
    """Dry run of a candidate rule: runs checks in memory and writes nothing."""
    candidate_in = body.rule
    info = _validated(session, ctx, candidate_in)
    if candidate_in.doc_type == "case":
        raise BadRequest("cross-document rules are tested on a case: POST /v1/cases/{id}/checks")
    candidate = RuleConfig(kind=info.kind, **candidate_in.model_dump())
    current = [
        mappers.rule_config(r)
        for r in RuleRepository(session, ctx.org_id).enabled(candidate.doc_type)
        if r.name != candidate.name
    ]
    docs = DocumentRepository(session, ctx.org_id)
    tested = would_fail = newly = before_review = after_review = 0
    examples: list[api.RuleTestExample] = []
    for ext, doc in docs.recent_current_extractions(candidate.doc_type, body.limit):
        schema = schema_for(session, ctx.org_id, ext)
        if schema is None:
            continue
        inputs = SavedInputs(
            parsed=load_parsed(docs, doc),
            extraction=ext,
            result=mappers.extraction_result(ext, docs.fields(ext.id)),
            schema=schema,
        )
        classification = Classification.model_validate(
            ext.classification or {"doc_type": ext.doc_type, "confidence": 1}
        )
        before = decide([mappers.check_result(c) for c in docs.checks(ext.id)], classification)
        after_checks = check_saved(session, ctx.org_id, doc, inputs, rules=[*current, candidate])
        after = decide(after_checks, classification)
        tested += 1
        before_review += before.status == "needs_review"
        after_review += after.status == "needs_review"
        failing = [c for c in after_checks if c.name == candidate.name and c.status == "fail"]
        if failing:
            would_fail += 1
            if len(examples) < MAX_EXAMPLES:
                examples.append(
                    api.RuleTestExample(document_id=doc.id, filename=doc.filename, message=failing[0].message)
                )
        if doc.status == "done" and after.status == "needs_review":
            newly += 1
    return api.RuleTestResult(
        documents_tested=tested,
        would_fail=would_fail,
        newly_to_review=newly,
        review_rate_before=round(before_review / tested, 4) if tested else 0.0,
        review_rate_after=round(after_review / tested, 4) if tested else 0.0,
        examples=examples,
    )
