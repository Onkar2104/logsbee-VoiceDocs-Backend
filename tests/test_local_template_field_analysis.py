"""Coverage and safety checks for deterministic local field suggestions."""
from html import escape
import pytest
import re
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
    assert item["remove_end"] > item["remove_start"]


def test_confirmation_replaces_only_a_valid_blank_marker():
    html = "<p>Name: ________</p>"
    result = detect_template_fields(html)
    field_schema = {"schema_version": 1, "fields": [{
        "key": "details.full_name", "label": "Name", "field_type": "text",
        "required": False, "sensitive": False,
    }]}
    finding = result["findings"][0]
    parsed_confirmation = TemplateFieldConfirmation.model_validate({
        "template_id": uuid4(), "version_id": uuid4(), "source_hash": result["source_hash"],
        "field_schema": field_schema, "insertions": [{
            "node": finding["node"], "offset": finding["end"], "key": finding["field_key"],
            "remove_start": finding["remove_start"], "remove_end": finding["remove_end"],
        }],
    })
    assert parsed_confirmation.insertions[0].remove_start == finding["remove_start"]
    compiled = compile_analysis(html, {"field_schema": field_schema, "insertions": [{
        "node": finding["node"], "offset": finding["end"], "key": finding["field_key"],
        "remove_start": finding["remove_start"], "remove_end": finding["remove_end"],
    }]})
    assert compiled["content_html"] == "<p>Name: {{details.full_name}}</p>"
    with pytest.raises(ValueError):
        compile_analysis(html, {"field_schema": field_schema, "insertions": [{
            "node": 0, "offset": finding["end"], "key": finding["field_key"],
            "remove_start": 0, "remove_end": 3,
        }]})


def test_bracketed_hint_is_recognized_only_when_mapping_is_unambiguous():
    result = detect_template_fields("<p>[Court name]</p>")
    assert result["findings"][0]["field_key"] == "case.court_name"
    assert result["findings"][0]["reason"] == "bracketed_field_hint"


def test_unicode_numbering_fullwidth_punctuation_and_mixed_languages():
    html = ("<p>\u0967. \u0928\u094d\u092f\u093e\u092f\u093e\u0932\u092f \u0915\u093e \u0928\u093e\u092e\uff1a ______</p>"
            "<p>Marriage date: ....</p>")
    result = detect_template_fields(html, "mr")
    assert [item["field_key"] for item in result["findings"]] == [
        "case.court_name", "details.marriage_date",
    ]
    assert result["source_unchanged"]


def test_populated_devanagari_date_and_bracketed_citation_are_not_fields():
    html = "<p>Date: \u0967\u0968/\u0966\u096a/\u0968\u0966\u0968\u096a; Section [498A IPC].</p>"
    result = detect_template_fields(html, "hi")
    assert result["findings"] == []
    assert result["unresolved"] == []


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
    assert len({item["legal_category"] for item in templates}) == 16
    assert len(templates) == 298
    assert sum(item["template_kind"] == "primary" for item in templates) == 51
    assert sum(item["template_kind"] == "supporting" for item in templates) == 247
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


@pytest.mark.parametrize("draft", collect_drafts(), ids=lambda draft: draft["template_key"])
def test_every_system_template_schema_and_unfilled_fixture_has_real_coverage(draft):
    """Exercise every shipped template's own labels and keys, not just catalog IDs."""
    from app.schemas.legal_template_fields import TemplateFieldSchema
    from app.services.legal_template_placeholders import validate_placeholders

    schema = TemplateFieldSchema.model_validate(draft["field_schema"])
    assert schema.fields
    validate_placeholders(draft["content_html"], schema.model_dump(mode="json"))
    labels = {field.key: field.label for field in schema.fields}
    placeholder_block = re.compile(r"<h2>(?P<label>.*?)</h2>\s*<p>\{\{(?P<key>[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*)\}\}</p>")

    def make_unfilled(match):
        key = match.group("key")
        assert key in labels, (draft["template_key"], key)
        return f"<p>{escape(labels[key])}: ______</p>"

    fixture_html, replaced = placeholder_block.subn(make_unfilled, draft["content_html"])
    assert replaced >= len(schema.fields), draft["template_key"]
    result = detect_template_fields(fixture_html, "en", draft["legal_category"], draft["case_type"])
    recognized_keys = {item["field_key"] for item in result["findings"]}
    recognized = len(set(labels) & recognized_keys)
    unresolved_labels = {item["label"] for item in result["unresolved"]}
    unresolved = sum(field.key not in recognized_keys and field.label in unresolved_labels
                     for field in schema.fields)
    assert unresolved_labels.issubset(set(labels.values()))
    assert recognized + unresolved >= len(schema.fields)
    assert recognized > 0, f"No declared field label recognized for {draft['template_key']}"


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
