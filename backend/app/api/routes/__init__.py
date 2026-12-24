"""Every /v1 router, in the order they appear in the OpenAPI docs."""

from app.api.routes import ask, cases, config, documents, insights, integrations, orgs, review, system

ROUTERS = (
    system.router,
    orgs.router,
    documents.router,
    cases.router,
    review.router,
    ask.router,
    config.router,
    insights.router,
    integrations.router,
)
