"""Schemas and verification rules (admins edit; everyone can read)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.api.deps import Admin, OrgDB, Viewer
from app.schemas import api
from app.services import config

router = APIRouter(tags=["configuration"])


@router.get("/schemas", response_model=list[api.SchemaSummary])
def list_schemas(ctx: Viewer, db: OrgDB) -> list[api.SchemaSummary]:
    return config.list_schemas(db, ctx)


@router.get("/schemas/{doc_type}", response_model=api.SchemaOut)
def get_schema(
    doc_type: str, ctx: Viewer, db: OrgDB, version: Annotated[int | None, Query(ge=1)] = None
) -> api.SchemaOut:
    return config.get_schema(db, ctx, doc_type, version)


@router.post("/schemas", response_model=api.SchemaOut, status_code=201)
def create_schema(body: api.SchemaCreate, ctx: Admin, db: OrgDB) -> api.SchemaOut:
    return config.create_schema(db, ctx, body)


@router.put("/schemas/{doc_type}", response_model=api.SchemaOut)
def update_schema(doc_type: str, body: api.SchemaCreate, ctx: Admin, db: OrgDB) -> api.SchemaOut:
    return config.update_schema(db, ctx, doc_type, body)


@router.get("/rules", response_model=list[api.RuleOut])
def list_rules(
    ctx: Viewer, db: OrgDB, doc_type: Annotated[str | None, Query(max_length=60)] = None
) -> list[api.RuleOut]:
    return config.list_rules(db, ctx, doc_type)


@router.get("/rules/catalog", response_model=list[api.RuleCheckInfo])
def rule_catalog(ctx: Viewer) -> list[api.RuleCheckInfo]:
    return config.rule_catalog()


@router.post("/rules/test", response_model=api.RuleTestResult)
def test_rule(body: api.RuleTestRequest, ctx: Admin, db: OrgDB) -> api.RuleTestResult:
    return config.test_rule(db, ctx, body)


@router.post("/rules", response_model=api.RuleOut, status_code=201)
def create_rule(body: api.RuleIn, ctx: Admin, db: OrgDB) -> api.RuleOut:
    return config.create_rule(db, ctx, body)


@router.put("/rules/{rule_id}", response_model=api.RuleOut)
def update_rule(rule_id: uuid.UUID, body: api.RuleIn, ctx: Admin, db: OrgDB) -> api.RuleOut:
    return config.update_rule(db, ctx, rule_id, body)


@router.delete("/rules/{rule_id}", status_code=204)
def delete_rule(rule_id: uuid.UUID, ctx: Admin, db: OrgDB) -> Response:
    config.delete_rule(db, ctx, rule_id)
    return Response(status_code=204)
