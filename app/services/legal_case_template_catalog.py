"""Stable case-template catalogue derived from the existing legal document catalogue.

These entries identify drafting templates, not approved court forms.
Custom case types are not silently mapped to a system template.
"""
from app.services.legal_document_catalog import LEGAL_CATEGORIES, INDIA_JURISDICTION


def get_case_template_catalog() -> list[dict]:
    return [
        {
            "jurisdiction": INDIA_JURISDICTION,
            "legal_category": category["id"],
            "category_label": category["label"],
            "case_type": document["id"],
            "case_type_label": document["label"],
            "document_type": document["id"],
            "template_key": f'{category["id"]}:{document["id"]}:primary',
            "template_kind": "primary",
        }
        for category in LEGAL_CATEGORIES
        for document in category["document_types"]
    ]


def resolve_case_template(category_id: str, case_type: str) -> dict | None:
    """Accept stable IDs and existing exact labels within the selected category."""
    normalized = case_type.strip().casefold()
    return next(
        (
            entry for entry in get_case_template_catalog()
            if entry["legal_category"] == category_id
            and normalized in (
                entry["case_type"].casefold(),
                entry["case_type_label"].casefold(),
            )
        ),
        None,
    )
