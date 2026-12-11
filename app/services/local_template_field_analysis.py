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
