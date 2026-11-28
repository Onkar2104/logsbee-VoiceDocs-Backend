"""Validate template values without coercing arbitrary objects or evaluating code."""
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from collections.abc import Mapping

from app.schemas.legal_template_fields import TemplateFieldSchema


def normalize_value(field, value):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    kind = field.field_type
    if kind in {"text", "textarea", "address", "select"}:
        if not isinstance(value, str):
            raise ValueError("Expected text")
        value = value.strip()
        limit = 20000 if kind == "textarea" else 2000
        if len(value) > limit:
            raise ValueError("Text exceeds maximum length")
        if kind == "select" and value not in {o.value for o in field.options}:
            raise ValueError("Invalid option")
        return value
    if kind == "boolean":
        if type(value) is not bool:
            raise ValueError("Expected boolean")
        return value
    if kind == "date":
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError("Expected ISO date")
        return date.fromisoformat(value).isoformat()
    if kind == "integer":
        if type(value) is int:
            number = value
        elif isinstance(value, str) and re.fullmatch(r"-?[0-9]{1,18}", value.strip()):
            number = int(value)
        else:
            raise ValueError("Expected integer")
        if abs(number) > 10**18 - 1:
            raise ValueError("Integer exceeds supported range")
        return number
    if kind == "decimal":
        if type(value) not in (str, int, float, Decimal):
            raise ValueError("Expected decimal")
        raw = str(value).strip()
        if len(raw) > 64 or not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", raw):
            raise ValueError("Invalid decimal")
        try:
            number = Decimal(raw)
        except InvalidOperation:
            raise ValueError("Invalid decimal") from None
        if not number.is_finite() or abs(number) >= Decimal("1e18") or number.as_tuple().exponent < -6:
            raise ValueError("Decimal exceeds supported precision")
        return format(number, "f")
    raise ValueError("Unsupported field type")


def validate_values(field_schema: dict, values: Mapping, *, finalize=False,
                    required_when=()) -> dict:
    """Rules are trusted declarations: target, source, equals. No expressions."""
    schema = TemplateFieldSchema.model_validate(field_schema)
    fields = {f.key: f for f in schema.fields}
    normalized = {}
    errors = {}
    if set(values) - set(fields):
        raise ValueError("Undeclared input fields")
    for key, field in fields.items():
        try:
            if field.sensitive and values.get(key) is not None:
                raise ValueError("Protected field resolver required")
            normalized[key] = normalize_value(field, values.get(key))
        except ValueError as exc:
            errors[key] = str(exc)
    required = {f.key for f in schema.fields if f.required}
    for rule in required_when:
        if set(rule) != {"target", "source", "equals"}:
            raise ValueError("Invalid conditional rule")
        target, source = rule["target"], rule["source"]
        if target not in fields or source not in fields or target == source:
            raise ValueError("Invalid conditional field reference")
        if fields[source].field_type not in {"boolean", "select"} or fields[source].sensitive:
            raise ValueError("Condition source must be a non-sensitive boolean or select")
        expected = normalize_value(fields[source], rule["equals"])
        if expected is None:
            raise ValueError("Condition requires a nonempty comparison value")
        if source not in errors and normalized.get(source) == expected:
            required.add(target)
    missing = sorted(key for key in required if key not in errors and normalized.get(key) is None)
    if finalize:
        for key in missing:
            errors[key] = "Required field is missing"
    return {"values": normalized, "errors": errors, "missing_required": missing,
            "valid": not errors, "ready_to_finalize": not errors and not missing}
