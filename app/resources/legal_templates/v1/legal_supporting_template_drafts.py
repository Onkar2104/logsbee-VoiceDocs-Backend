"""Unreviewed supporting document scaffolds for predefined case types."""
from html import escape

from app.schemas.legal_template_fields import TemplateFieldSchema
from app.resources.legal_templates.v1.legal_case_template_catalog import get_case_template_catalog

SUPPORTING_TYPES = {
    "affidavit": ("Affidavit", [("deponent_facts", "Facts to be affirmed")]),
    "legal-notice": ("Legal Notice", [("notice_recipient", "Recipient particulars"), ("notice_demand", "Demand and response period")]),
    "written-statement": ("Written Statement", [("response_facts", "Response to allegations"), ("response_relief", "Relief requested")]),
    "evidence-list": ("Evidence List", [("supporting_records", "Available evidence and document references")]),
    "supporting-application": ("Supporting Application", [("application_purpose", "Purpose of application"), ("application_relief", "Requested action")]),
}


def build_supporting_draft(entry: dict, document_type: str) -> dict:
    label, specific_fields = SUPPORTING_TYPES[document_type]
    fields = []
    blocks = [f"<h1>{escape(label)}</h1>"]

    def add(key, title, kind="textarea", required=False):
        fields.append({"key": key, "label": title, "field_type": kind, "required": required})
        blocks.append(f"<h2>{escape(title)}</h2><p>{{{{{key}}}}}</p>")

    add("client.full_name", "Client name", "text", True)
    add("client.address", "Client address", "address")
    add("case.case_title", "Case title", "text")
    add("case.case_number", "Case reference", "text")
    add("details.addressee", "Court, authority or recipient", "text")
    for key, title in specific_fields:
        add("details." + key, title, required=True)
    add("details.signing_place", "Place", "text")
    add("details.signing_date", "Date", "date")
    blocks.append("<p>Signature: __________________</p>")
    if document_type == "affidavit":
        blocks.append("<p>[Verification and attestation to be completed after legal review]</p>")
    return {
        **entry,
        "template_key": f'{entry["legal_category"]}:{entry["case_type"]}:supporting:{document_type}',
        "template_kind": "supporting",
        "document_type": document_type,
        "name": label,
        "template_scope": "system",
        "status": "draft",
        "language_code": "en",
        "version_number": 1,
        "review_status": "draft",
        "content_html": "".join(blocks),
        "field_schema": TemplateFieldSchema(fields=fields).model_dump(mode="json"),
    }


def get_supporting_drafts() -> list[dict]:
    # Candidates only: legal reviewers must confirm applicability to each case type.
    return [
        build_supporting_draft(entry, document_type)
        for entry in get_case_template_catalog()
        for document_type in SUPPORTING_TYPES
        if document_type != entry["document_type"]
    ]
