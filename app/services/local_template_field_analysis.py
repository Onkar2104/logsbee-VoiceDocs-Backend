"""Conservative local suggestions for explicitly blank reusable template labels."""
import hashlib
import re

from app.services.legal_template_analysis_validation import parse_source, compile_analysis

# Party-specific details deliberately never map to the selected client.
LABELS = {
    "marriage date": ("details.marriage_date", "date"),
    "date of marriage": ("details.marriage_date", "date"),
    "विवाहाची तारीख": ("details.marriage_date", "date"),
    "विवाह की तारीख": ("details.marriage_date", "date"),
    "respondent name": ("details.respondent_full_name", "text"),
    "respondent full name": ("details.respondent_full_name", "text"),
    "प्रतिवादीचे नाव": ("details.respondent_full_name", "text"),
    "प्रतिवादी का नाम": ("details.respondent_full_name", "text"),
    "respondent address": ("details.respondent_address", "address"),
    "प्रतिवादीचा पत्ता": ("details.respondent_address", "address"),
    "प्रतिवादी का पता": ("details.respondent_address", "address"),
    "applicant name": ("details.applicant_full_name", "text"),
    "अर्जदाराचे नाव": ("details.applicant_full_name", "text"),
    "आवेदक का नाम": ("details.applicant_full_name", "text"),
    "divorce grounds": ("details.divorce_grounds", "textarea"),
    "grounds for divorce": ("details.divorce_grounds", "textarea"),
    "घटस्फोटाची कारणे": ("details.divorce_grounds", "textarea"),
    "तलाक के आधार": ("details.divorce_grounds", "textarea"),
    "plaintiff name": ("details.plaintiff_full_name", "text"),
    "वादीचे नाव": ("details.plaintiff_full_name", "text"),
    "वादी का नाम": ("details.plaintiff_full_name", "text"),
    "defendant name": ("details.defendant_full_name", "text"),
    "प्रतिवादी पक्षाचे नाव": ("details.defendant_full_name", "text"),
    "प्रतिवादी पक्ष का नाम": ("details.defendant_full_name", "text"),
    "accused name": ("details.accused_full_name", "text"),
    "आरोपीचे नाव": ("details.accused_full_name", "text"),
    "अभियुक्त का नाम": ("details.accused_full_name", "text"),
    "complainant name": ("details.complainant_full_name", "text"),
    "तक्रारदाराचे नाव": ("details.complainant_full_name", "text"),
    "शिकायतकर्ता का नाम": ("details.complainant_full_name", "text"),
    "witness name": ("details.witness_full_name", "text"),
    "साक्षीदाराचे नाव": ("details.witness_full_name", "text"),
    "गवाह का नाम": ("details.witness_full_name", "text"),
    "deponent name": ("details.deponent_full_name", "text"),
    "प्रतिज्ञाकर्त्याचे नाव": ("details.deponent_full_name", "text"),
    "शपथकर्ता का नाम": ("details.deponent_full_name", "text"),
    "property address": ("details.property_address", "address"),
    "मालमत्तेचा पत्ता": ("details.property_address", "address"),
    "संपत्ति का पता": ("details.property_address", "address"),
    "property description": ("details.property_description", "textarea"),
    "मालमत्तेचे वर्णन": ("details.property_description", "textarea"),
    "संपत्ति का विवरण": ("details.property_description", "textarea"),
    "agreement date": ("details.agreement_date", "date"),
    "कराराची तारीख": ("details.agreement_date", "date"),
    "समझौते की तारीख": ("details.agreement_date", "date"),
    "notice date": ("details.notice_date", "date"),
    "नोटीसची तारीख": ("details.notice_date", "date"),
    "नोटिस की तारीख": ("details.notice_date", "date"),
    "sender name": ("details.sender_full_name", "text"),
    "प्रेषकाचे नाव": ("details.sender_full_name", "text"),
    "प्रेषक का नाम": ("details.sender_full_name", "text"),
    "recipient name": ("details.recipient_full_name", "text"),
    "प्राप्तकर्त्याचे नाव": ("details.recipient_full_name", "text"),
    "प्राप्तकर्ता का नाम": ("details.recipient_full_name", "text"),
    "consideration amount": ("details.consideration_amount", "decimal"),
    "मोबदल्याची रक्कम": ("details.consideration_amount", "decimal"),
    "प्रतिफल राशि": ("details.consideration_amount", "decimal"),
}
BLANK_LABEL = re.compile(r"^\s*([^:：\n]+?)\s*[:：]\s*(?:_{2,}|\.{3,})?\s*$")


def suggest_local_fields(html: str):
    """Return validated suggestions, not a completed field definition.

    Unknown labels and ambiguous slots are intentionally not inferred.
    The caller must obtain review before persisting a completed analysis.
    """
    source = parse_source(html)
    fields = {}
    insertions = []
    for index, node in enumerate(source.nodes):
        match = BLANK_LABEL.fullmatch(node)
        if not match:
            continue
        label = match.group(1).strip()
        normalized = " ".join(label.casefold().split())
        definition = LABELS.get(normalized)
        if definition is None:
            continue
        key, field_type = definition
        fields.setdefault(key, {
            "key": key, "label": label, "field_type": field_type,
            "required": False, "sensitive": False,
        })
        insertions.append({"node": index, "offset": len(node.rstrip()), "key": key})
    if not insertions:
        return None
    result = compile_analysis(html, {
        "field_schema": {"schema_version": 1, "fields": list(fields.values())},
        "insertions": insertions,
    })
    return {**result, "analysis_content_hash": hashlib.sha256(html.encode("utf-8")).hexdigest()}
