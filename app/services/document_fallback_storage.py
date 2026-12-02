"""Document fallback payload operations; authorization belongs to callers."""
from app.services.fallback_payload_codec import read_field
from app.services.fallback_row_storage import write_payload

TABLE = "documents"
FIELDS = ("content", "template_values_snapshot")


def read_document_payload(settings, document):
    result = {"schema_version": 1}
    for field in FIELDS:
        envelope = getattr(document, field + "_encrypted", None)
        if envelope is None:
            result[field] = getattr(document, field)
        else:
            result[field] = read_field(settings, TABLE, document.id, field,
                                       plaintext=None, envelope=envelope)
    return result


def write_document_payload(settings, document, *, content, template_values_snapshot):
    write_payload(settings, document, TABLE, {
        "content": content, "template_values_snapshot": template_values_snapshot,
    })
