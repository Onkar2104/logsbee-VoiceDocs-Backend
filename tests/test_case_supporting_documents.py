from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api.routes.cases import BlankCaseDocumentRequest, SupportingDocumentCreateRequest
from app.services.case_blank_document import CaseBlankDocument
from app.services.case_supporting_templates import CaseSupportingTemplates
from app.services.legal_document_catalog import validate_document_metadata


def test_blank_title_required():
    with pytest.raises(ValidationError):
        BlankCaseDocumentRequest(title="   ")


def test_supporting_request_requires_version():
    with pytest.raises(ValidationError):
        SupportingDocumentCreateRequest(title="Affidavit", template_id=uuid4())


def test_supporting_metadata():
    result = validate_document_metadata("legal", "IN", "family-matrimonial-law", "evidence-list")
    assert result["document_type"] == "evidence-list"


def test_blank_creation_uses_case_language_and_association():
    db, user = MagicMock(), MagicMock()
    account, actor, case_id, client_id = (uuid4() for _ in range(4))
    case = SimpleNamespace(id=case_id, is_archived=False, document_language="mr")
    client = SimpleNamespace(id=client_id, is_archived=False)
    with patch("app.services.case_blank_document.ClientService") as clients, patch("app.services.case_blank_document.CaseService") as cases:
        clients.require_permission.return_value = (account, actor, False)
        cases.get_visible.return_value = (case, client)
        result = CaseBlankDocument.create(db, user, case_id, BlankCaseDocumentRequest(title=" Notes "))
        document = db.add.call_args.args[0]
        assert document.id == result
        assert document.case_id == case_id and document.client_id == client_id
        assert document.document_language == "mr"
        assert document.source_type == "blank_case"
        assert document.content == ""
        assert not document.is_primary_case_document
        clients.commit.assert_called_once_with(db)


def test_blank_archived_case_rolls_back():
    db = MagicMock()
    with patch("app.services.case_blank_document.ClientService") as clients, patch("app.services.case_blank_document.CaseService") as cases:
        clients.require_permission.return_value = (uuid4(), uuid4(), False)
        cases.get_visible.return_value = (SimpleNamespace(is_archived=True), SimpleNamespace(id=uuid4()))
        with pytest.raises(HTTPException) as exc:
            CaseBlankDocument.create(db, MagicMock(), uuid4(), BlankCaseDocumentRequest(title="Notes"))
        assert exc.value.status_code == 409
        db.rollback.assert_called_once()
        db.add.assert_not_called()


def test_supporting_discovery_excludes_primary_and_managed_drafts():
    case = SimpleNamespace(is_archived=False, document_language="mr", legal_category="family-matrimonial-law", case_type="divorce-petition-draft")
    with patch("app.services.case_supporting_templates.CaseService") as cases, patch("app.services.case_supporting_templates.ClientService"), patch("app.services.case_supporting_templates.LegalTemplateService") as templates:
        cases.get_visible.return_value = (case, SimpleNamespace(id=uuid4()))
        CaseSupportingTemplates.list(MagicMock(), MagicMock(), uuid4())
        kwargs = templates.list_templates.call_args.kwargs
        assert kwargs["template_kind"] == "supporting"
        assert kwargs["include_managed"] is False
        assert kwargs["language_code"] == "mr"
        assert kwargs["page_size"] == 10
