import sys
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.services import legal_template_bulk_publication as bulk


def entry(**changes):
    return {
        "template_id": str(uuid4()), "version_id": str(uuid4()),
        "template_kind": "primary", "fingerprint": "a" * 64,
        "reviewed": True, "review_notes": "Reviewed for legal accuracy.",
        **changes,
    }


def manifest(*items):
    return {"schema_version": 1, "templates": list(items)}


@pytest.mark.parametrize("changes", [
    {"reviewed": False}, {"reviewed": "true"},
    {"review_notes": ""}, {"fingerprint": "bad"},
])
def test_requires_explicit_review(changes):
    with pytest.raises(ValueError):
        bulk.reviewed_selection(manifest(entry(**changes)))


def test_filters_and_rejects_duplicates():
    first = entry()
    second = entry(template_kind="supporting")
    assert len(bulk.reviewed_selection(manifest(first, second), "primary")) == 1
    with pytest.raises(ValueError, match="Duplicate"):
        bulk.reviewed_selection(manifest(first, first))


@pytest.mark.parametrize("flags", [[], ["--confirm-reviewed"]])
def test_production_requires_both_permissions(monkeypatch, flags):
    monkeypatch.setattr(bulk.settings, "environment", "production")
    monkeypatch.setattr(sys, "argv", ["bulk", "--apply", "--manifest", "test.json", *flags])
    authenticate = MagicMock()
    monkeypatch.setattr(bulk.logsbee_client, "get_current_user", authenticate)
    with pytest.raises(SystemExit) as exc:
        bulk.main()
    assert exc.value.code == 2
    authenticate.assert_not_called()


@pytest.mark.parametrize("apply", [False, True])
def test_process_uses_existing_publication_workflow(monkeypatch, apply):
    item = entry()
    template = SimpleNamespace(template_kind="primary", status="draft")
    version = SimpleNamespace(published_at=None, review_status="draft")
    service = MagicMock()
    service.require_reviewer.return_value = (uuid4(), uuid4())
    service._locked.return_value = (template, version, uuid4())
    service.submit.side_effect = lambda *a, **kw: setattr(version, "review_status", "pending_review")
    service.review.side_effect = lambda *a, **kw: setattr(version, "review_status", "approved")
    monkeypatch.setattr(bulk, "Publication", service)
    monkeypatch.setattr(bulk, "snapshot", lambda *a: {})
    monkeypatch.setattr(bulk, "fingerprint", lambda *a: "a" * 64)
    messages = []
    result = bulk.process(MagicMock(), object(), manifest(item), apply=apply,
                          progress=messages.append)
    assert messages == [
        f"{'Publication' if apply else 'Dry-run'}: 1 templates selected.",
        "1/1 templates processed (100.0%) | "
        + ("staged for publication (not committed)" if apply else "validated"),
    ]
    assert result["ready"] == 1
    assert result["published"] == int(apply)
    assert service.submit.call_count == int(apply)
    assert service.review.call_count == int(apply)
    assert service.publish.call_count == int(apply)


def test_changed_content_blocks_publication(monkeypatch):
    service = MagicMock()
    service.require_reviewer.return_value = (uuid4(), uuid4())
    service._locked.return_value = (SimpleNamespace(template_kind="primary"), object(), uuid4())
    monkeypatch.setattr(bulk, "Publication", service)
    monkeypatch.setattr(bulk, "snapshot", lambda *a: {})
    monkeypatch.setattr(bulk, "fingerprint", lambda *a: "b" * 64)
    with pytest.raises(ValueError, match="changed"):
        bulk.process(MagicMock(), object(), manifest(entry()), apply=True)
    service.publish.assert_not_called()


def test_progress_counts_already_published(monkeypatch):
    service = MagicMock()
    service.require_reviewer.return_value = (uuid4(), uuid4())
    template = SimpleNamespace(template_kind="primary", status="published")
    version = SimpleNamespace(published_at=object(), review_status="approved")
    service._locked.return_value = (template, version, uuid4())
    monkeypatch.setattr(bulk, "Publication", service)
    monkeypatch.setattr(bulk, "snapshot", lambda *a: {})
    monkeypatch.setattr(bulk, "fingerprint", lambda *a: "a" * 64)
    messages = []
    result = bulk.process(MagicMock(), object(), manifest(entry(), entry()),
                          apply=True, progress=messages.append)
    assert result == {"selected": 2, "ready": 0, "published": 0, "already_published": 2}
    assert messages == [
        "Publication: 2 templates selected.",
        "1/2 templates processed (50.0%) | already published",
        "2/2 templates processed (100.0%) | already published",
    ]
    service.publish.assert_not_called()
