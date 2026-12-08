from types import SimpleNamespace
from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies.current_user import get_current_user
from app.api.routes import legal_templates as template_routes
from app.api.routes.legal_templates import router
from app.db.session import get_db
from app.services.legal_template_service import LegalTemplateService


def test_template_selector_passes_match_ranking_to_database_query(monkeypatch):
    result = {"items": [], "pagination": {"page": 1, "page_size": 10,
              "total_records": 0, "total_pages": 0, "has_next": False,
              "has_previous": False}}
    listing = Mock(return_value=result)
    monkeypatch.setattr(LegalTemplateService, "list_templates", listing)
    account = SimpleNamespace(id="00000000-0000-0000-0000-000000000001",
                              is_active=True, is_deleted=False)
    user = SimpleNamespace(id="00000000-0000-0000-0000-000000000002",
        account_id=account.id, account=account,
        role=SimpleNamespace(name="admin", is_system_role=True), permission_codes=[])
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: Mock()
    response = TestClient(app).get("/templates", params={
        "template_kind": "primary", "page_size": 10,
        "preferred_case_type": "divorce-petition-draft",
        "search": "family divorce",
    })
    assert response.status_code == 200
    assert listing.call_args.kwargs["preferred_case_type"] == "divorce-petition-draft"
    assert listing.call_args.kwargs["search"] == "family divorce"
    assert listing.call_args.kwargs["template_kind"] == "primary"


def test_template_version_listing_does_not_use_selector_ranking_parameter(monkeypatch):
    listing = Mock(return_value={"items": [], "latest_usable_versions": {}, "pagination": {
        "page": 1, "page_size": 10, "total_records": 0, "total_pages": 0,
        "has_next": False, "has_previous": False,
    }})
    monkeypatch.setattr(template_routes.Versions, "list_versions", listing)
    monkeypatch.setattr(template_routes.Repository, "get_visible", Mock(return_value=SimpleNamespace()))
    monkeypatch.setattr(template_routes, "version_response", lambda db, template, item: item)
    account = SimpleNamespace(id="00000000-0000-0000-0000-000000000001",
                              is_active=True, is_deleted=False)
    user = SimpleNamespace(id="00000000-0000-0000-0000-000000000002",
        account_id=account.id, account=account,
        role=SimpleNamespace(name="admin", is_system_role=True), permission_codes=[])
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: Mock()
    response = TestClient(app).get("/templates/00000000-0000-0000-0000-000000000003/versions")
    assert response.status_code == 200
    assert "preferred_case_type" not in listing.call_args.kwargs
from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.payment import InitialAdvance, InitialPaymentDetails


def test_initial_payment_details_accepts_payment_without_fee_configuration():
    details = InitialPaymentDetails(advance=InitialAdvance(
        amount=Decimal("120.50"), payment_method="upi", payment_date=date(2025, 1, 2),
        idempotency_key="case-create-payment-1"))
    assert details.fee is None
    assert details.advance.amount == Decimal("120.50")


def test_initial_payment_details_rejects_empty_financial_action():
    with pytest.raises(ValidationError):
        InitialPaymentDetails()
