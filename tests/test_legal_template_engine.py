from datetime import date
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import Mock

import pytest

from app.services.legal_template_placeholders import validate_placeholders
from app.services.legal_template_client_mapping import map_client_fields
from app.services.legal_template_case_mapping import map_case_fields, map_saved_details
from app.services.legal_template_missing_fields import detect_missing_fields
from app.services.legal_template_value_validation import validate_values
from app.services.legal_template_rendering import render_template
from app.services.legal_template_persistence import save_template_details


def schema(*fields):
    return {"fields": [{"key": k, "label": k, "field_type": t, "required": r}
                       for k, t, r in fields]}


def test_placeholder_order_and_duplicates():
    s = schema(("client.full_name", "text", True))
    assert validate_placeholders("<p>{{client.full_name}} {{client.full_name}}</p>", s) == ["client.full_name"]


@pytest.mark.parametrize("html", [
    "<p>{{client.password}}</p>",
    "<p>{{client.full_name}</p>",
    "<p>{{client.<strong>full_name}}</strong></p>",
    "<p onclick='x'>{{client.full_name}}</p>",
    "<script>{{client.full_name}}</script>",
    "<p>{{client.full_name}}",
])
def test_invalid_placeholder_html(html):
    with pytest.raises(ValueError):
        validate_placeholders(html, schema(("client.full_name", "text", True)))


def test_client_mapping():
    account = uuid4()
    client = SimpleNamespace(account_id=account, is_archived=False,
                             first_name=" Rajesh ", last_name="Patil",
                             date_of_birth=date(1990, 1, 1), address=None)
    s = schema(("client.full_name", "text", True),
               ("client.date_of_birth", "date", False),
               ("client.address", "address", False))
    assert map_client_fields(client, s, account_id=account) == {
        "client.full_name": "Rajesh Patil", "client.date_of_birth": "1990-01-01",
        "client.address": None}
    with pytest.raises(ValueError):
        map_client_fields(client, s, account_id=uuid4())


def case_record():
    return SimpleNamespace(id=uuid4(), account_id=uuid4(), client_id=uuid4(),
                           is_archived=False, case_title="Test", case_number=None,
                           court_name="Court", filing_date=date(2026, 1, 1),
                           next_hearing_date=None)


def test_case_mapping():
    c = case_record()
    s = schema(("case.filing_date", "date", True))
    assert map_case_fields(c, s, account_id=c.account_id, client_id=c.client_id) == {
        "case.filing_date": "2026-01-01"}
    with pytest.raises(ValueError):
        map_case_fields(c, s, account_id=c.account_id, client_id=uuid4())


def test_saved_details_scope_and_encryption():
    c = case_record()
    s = schema(("details.count", "integer", True))
    row = SimpleNamespace(account_id=c.account_id, client_id=c.client_id,
                          case_id=c.id, field_key="details.count", value_json=0,
                          encrypted_value=None)
    def read():
        return map_saved_details(c, [row], s, account_id=c.account_id, client_id=c.client_id)
    assert read() == {"details.count": 0}
    row.encrypted_value = "protected"
    assert read() == {"details.count": None}
    row.case_id = uuid4()
    with pytest.raises(ValueError):
        read()


def test_missing_values_zero_false():
    s = schema(("details.count", "integer", True), ("details.flag", "boolean", True),
               ("details.note", "text", False))
    result = detect_missing_fields("<p>{{details.count}} {{details.flag}} {{details.note}}</p>",
                                   s, {"details.count": 0, "details.flag": False, "details.note": " "})
    assert result["available_count"] == 2
    assert result["missing_optional_count"] == 1
    assert result["required_fields_present"]


@pytest.mark.parametrize("kind,value", [
    ("date", "2026-02-31"), ("integer", True), ("integer", "2.5"),
    ("decimal", "NaN"), ("boolean", "false"), ("text", {}),
])
def test_invalid_values(kind, value):
    result = validate_values(schema(("details.value", kind, True)), {"details.value": value})
    assert not result["valid"]


def test_conditional_required():
    s = schema(("details.children", "boolean", True), ("details.count", "integer", False))
    rules = [{"source": "details.children", "target": "details.count", "equals": True}]
    draft = validate_values(s, {"details.children": True}, required_when=rules)
    assert draft["valid"] and not draft["ready_to_finalize"]
    assert not validate_values(s, {"details.children": True}, required_when=rules, finalize=True)["valid"]
    assert validate_values(s, {"details.children": False}, required_when=rules, finalize=True)["valid"]


def test_render_escapes_values_and_preserves_lists():
    s = schema(("details.note", "textarea", True))
    result = render_template("<ol><li><strong>{{details.note}}</strong></li></ol>", s,
                             {"details.note": "<script>x</script>\nsecond"})
    assert result["content_html"] == "<ol><li><strong>&lt;script&gt;x&lt;/script&gt;<br>second</strong></li></ol>"


def test_render_draft_and_finalize():
    s = schema(("details.note", "text", True))
    html = "<p>{{details.note}}</p>"
    assert "[Required:" in render_template(html, s, {})["content_html"]
    assert render_template(html, s, {}, finalize=True)["content_html"] is None


def test_persistence_permission_denied(monkeypatch):
    from fastapi import HTTPException
    from app.services.case_service import CaseService
    db = Mock()
    def denied(*args, **kwargs):
        raise HTTPException(403, "Denied")
    monkeypatch.setattr(CaseService, "get_visible", denied)
    with pytest.raises(HTTPException) as exc:
        save_template_details(db, object(), uuid4(), schema(("details.note", "text", False)),
                              {"details.note": "test"})
    assert exc.value.status_code == 403
    db.add.assert_not_called()
    db.flush.assert_not_called()


def test_persistence_insert_without_commit(monkeypatch):
    from app.services.case_service import CaseService
    from app.services.client_service import ClientService
    c = case_record()
    client = SimpleNamespace(id=c.client_id, is_archived=False)
    actor = uuid4()
    monkeypatch.setattr(CaseService, "get_visible", lambda *a, **kw: (c, client))
    monkeypatch.setattr(ClientService, "require_permission", lambda *a: (c.account_id, actor, False))
    db = Mock()
    db.scalars.return_value.all.return_value = []
    save_template_details(db, object(), c.id, schema(("details.note", "text", False)),
                          {"details.note": "test"})
    row = db.add.call_args.args[0]
    assert (row.account_id, row.client_id, row.case_id, row.value_json, row.updated_by) == (
        c.account_id, c.client_id, c.id, "test", actor)
    db.flush.assert_called_once()
    db.commit.assert_not_called()
