"""Document fallback payload operations; authorization belongs to callers."""
from app.services.fallback_row_storage import read_payload, write_payload

TABLE = "documents"
FIELDS = ("content", "template_values_snapshot")


def read_document_payload(settings, document):
    # Legacy test doubles may not expose the new nullable columns.
    from app.services.fallback_payload_codec import read_field
    return {"schema_version": 1, **{
        field: read_field(settings, TABLE, document.id, field,
                          plaintext=getattr(document, field),
                          envelope=getattr(document, field + "_encrypted", None))
        for field in FIELDS
    }}


def write_document_payload(settings, document, *, content, template_values_snapshot):
    write_payload(settings, document, TABLE, {
        "content": content, "template_values_snapshot": template_values_snapshot,
    })
