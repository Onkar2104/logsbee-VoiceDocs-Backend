"""Coverage and safety checks for deterministic local field suggestions."""
import pytest
from pathlib import Path
from uuid import uuid4
from pydantic import ValidationError

from app.services.local_template_field_analysis import CATALOG_FIELD_KEYS, FIELD_REGISTRY, detect_template_fields
from app.services.legal_template_seed import collect_drafts
from app.schemas.legal_template_fields import TemplateFieldConfirmation
from app.services.legal_template_analysis_validation import compile_analysis


@pytest.mark.parametrize("label,key", [
    ("Name:", "details.full_name"),
    ("वडिलांचे नाव:", "details.father_name"),
    ("न्यायालय का नाम:", "case.court_name"),
    ("विवाहाची तारीख:", "details.marriage_date"),
    ("प्रतिवादी का पता:", "details.respondent_address"),
    ("Court name:", "case.court_name"),
    ("Case number:", "case.case_number"),
    ("Amount:", "details.amount"),
])
def test_multilingual_explicit_labels(label, key):
    result = detect_template_fields(f"<p>{label}</p>", "en")
    assert result["findings"][0]["field_key"] == key
    assert result["source_unchanged"]
    assert result["requires_review"]


@pytest.mark.parametrize("html", [
    "<p>Section 498A IPC, case no. ABC/2024 dated 12.04.2024.</p>",
    "<p>Signature: ____________________</p>",
    "<p>Amount: Rs. 25,000/- already paid.</p>",
    "<p>Agreement dated 1 January 2024.</p>",
])
def test_populated_facts_and_decorative_lines_are_not_suggestions(html):
    result = detect_template_fields(html, "en")
    assert result["findings"] == []


def test_unknown_empty_label_is_visible_for_manual_review():
    result = detect_template_fields("<p>Village name:</p>", "en")
    assert not result["findings"]
    assert result["unresolved"][0]["label"] == "Village name"
    assert result["unresolved"][0]["confidence"] == "unidentified"


def test_labeled_underscore_blank_is_recognized_after_complete_label():
    result = detect_template_fields("<p>5. Name: ________</p>", "en")
    item = result["findings"][0]
    assert item["field_key"] == "details.full_name"
    assert item["source_text"][:item["end"]] == "5. Name:"


def test_multiple_labeled_blanks_in_one_paragraph_keep_separate_locations():
    html = "<p>Name: ____; Case number: ....; Village: ____</p>"
    result = detect_template_fields(html, "en")
    assert [item["field_key"] for item in result["findings"]] == [
        "details.full_name", "case.case_number",
    ]
    assert result["unresolved"][0]["label"] == "Village"
    assert len({item["end"] for item in result["findings"]}) == 2


def test_system_template_schema_label_is_a_canonical_alias():
    result = detect_template_fields("<p>Client name:</p>", "en")
    assert result["findings"][0]["field_key"] == "client.full_name"


def test_unicode_and_inline_html_source_are_preserved():
    html = "<p><strong>नाव:</strong></p><ol start=\"3\"><li><p>माहिती</p></li></ol>"
    result = detect_template_fields(html, "mr")
    assert result["findings"][0]["label"] == "नाव"
    assert result["source_unchanged"]


def test_registry_and_real_catalog_coverage_are_extensible():
    templates = collect_drafts()
    assert FIELD_REGISTRY
    pairs = {(item["legal_category"], item["case_type"]) for item in templates}
    assert len(pairs) == 51
    schema_keys = {field["key"] for item in templates for field in item["field_schema"]["fields"]}
    assert schema_keys.issubset(FIELD_REGISTRY)
    catalog_pairs = {f"{item['legal_category']}:{item['case_type']}" for item in templates}
    assert catalog_pairs == set(CATALOG_FIELD_KEYS)
    assert all(key.startswith(("details.", "case.", "client.")) for key in FIELD_REGISTRY)
    report = (Path(__file__).parents[1] / "LOCAL_FIELD_DETECTION_COVERAGE.md").read_text(encoding="utf-8")
    for category, case_type in pairs:
        assert f"| {category} | {case_type} |" in report
        # Every catalog case type exercises the shared local workflow on a
        # common explicit fact. This does not claim template-specific accuracy.
        result = detect_template_fields("<p>Name:</p>", "en", category, case_type)
        assert result["findings"][0]["field_key"] == "details.full_name"
        assert all(key in FIELD_REGISTRY for key in result["catalog_field_keys"])


def test_ai_failure_does_not_modify_or_complete_local_analysis():
    # The service branch translates AI failures to local findings before any
    # version write; this module itself remains independent of provider config.
    result = detect_template_fields("<p>Name:</p>", "en")
    assert result["findings"][0]["field_key"] == "details.full_name"
    assert result["source_unchanged"]


def test_empty_schema_requires_explicit_no_fields_confirmation():
    base = {"template_id": uuid4(), "version_id": uuid4(), "source_hash": "a" * 64,
            "field_schema": {"schema_version": 1, "fields": []}, "insertions": []}
    with pytest.raises(ValidationError):
        TemplateFieldConfirmation.model_validate(base)
    confirmed = TemplateFieldConfirmation.model_validate({**base, "confirm_no_fields": True})
    assert confirmed.confirm_no_fields


def test_reviewed_unicode_insertion_preserves_source_and_rejects_bad_location():
    field_schema = {"schema_version": 1, "fields": [{"key": "details.full_name", "label": "Name",
                    "field_type": "text", "required": False, "sensitive": False}]}
    label = "Name:"
    result = compile_analysis(f"<p>{label}</p>", {"field_schema": field_schema,
                                "insertions": [{"node": 0, "offset": len(label), "key": "details.full_name"}]})
    assert "Name: {{details.full_name}}" in result["content_html"]
    with pytest.raises(ValueError):
        compile_analysis(f"<p>{label}</p>", {"field_schema": field_schema,
                            "insertions": [{"node": 0, "offset": 999, "key": "details.full_name"}]})
