"""Compile AI-proposed insertions without accepting AI-generated HTML."""
from html import escape
from html.parser import HTMLParser
import unicodedata

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.schemas.legal_template_fields import TemplateFieldSchema
from app.services.legal_template_placeholders import extract_placeholders, validate_placeholders, safe_start_tag


# Narrow aliases for unambiguous facts observed in multilingual testing.
FIELD_ALIASES = {
    "details.date_of_marriage": "details.marriage_date",
    "details.grounds_for_divorce": "details.divorce_grounds",
    "details.divorce_reasons": "details.divorce_grounds",
    "details.case_number": "case.case_number",
    "details.court_name": "case.court_name",
    "details.filing_date": "case.filing_date",
}


class Insertion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    node: StrictInt = Field(ge=0)
    offset: StrictInt = Field(ge=0)
    key: str = Field(max_length=150)


class AnalysisPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field_schema: TemplateFieldSchema
    insertions: list[Insertion] = Field(max_length=1000)


class SourceParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.nodes = []

    def handle_starttag(self, tag, attrs):
        self.parts.append(safe_start_tag(tag, attrs))

    def handle_startendtag(self, tag, attrs):
        self.parts.append(safe_start_tag(tag, attrs))

    def handle_endtag(self, tag):
        self.parts.append("</" + tag + ">")

    def handle_data(self, data):
        self.parts.append(len(self.nodes))
        self.nodes.append(data)


def parse_source(html):
    if extract_placeholders(html):
        raise ValueError("Analyze reusable text without internal placeholders.")
    parser = SourceParser()
    parser.feed(html)
    parser.close()
    return parser


def _is_word_character(character):
    return character == "_" or unicodedata.category(character)[0] in {"L", "M", "N"}


def _safe_insertion_offset(text, offset):
    """Move ambiguous AI offsets out of words and to the end of their text node."""
    if 0 < offset < len(text) and _is_word_character(text[offset - 1]) and _is_word_character(text[offset]):
        # An interior word offset has no reliable semantic boundary. Keep the
        # entire label together by placing the field at the end of this HTML
        # text node instead of guessing which later word the model intended.
        offset = len(text.rstrip())
    if text[offset:].lstrip().startswith((":", "：")):
        colon = offset + (len(text[offset:]) - len(text[offset:].lstrip()))
        offset = colon + 1
    return offset


def compile_analysis(html, raw_plan, *, include_insertions=False):
    source = parse_source(html)
    plan = AnalysisPlan.model_validate(raw_plan)
    normalized = {}
    for field in plan.field_schema.fields:
        key = FIELD_ALIASES.get(field.key, field.key)
        if key in normalized:
            raise ValueError("Ambiguous canonical field collision.")
        normalized[key] = field.model_copy(update={"key": key})
    plan.field_schema = TemplateFieldSchema.model_validate({
        "schema_version": 1,
        "fields": [field.model_dump() for field in normalized.values()],
    })
    fields = normalized
    if any(f.sensitive for f in fields.values()):
        raise ValueError("Sensitive fields are not supported.")
    locations = set()
    edits = {}
    resolved_insertions = []
    for item in plan.insertions:
        item = item.model_copy(update={"key": FIELD_ALIASES.get(item.key, item.key)})
        if item.key not in fields or item.node >= len(source.nodes):
            raise ValueError("Invalid insertion reference.")
        node = source.nodes[item.node]
        if item.offset > len(node):
            raise ValueError("Invalid insertion offset.")
        offset = _safe_insertion_offset(node, item.offset)
        item = item.model_copy(update={"offset": offset})
        resolved_insertions.append(item.model_dump(mode="json"))
        location = (item.node, offset)
        if location in locations:
            raise ValueError("Overlapping insertion locations.")
        locations.add(location)
        edits.setdefault(item.node, []).append(item)
    rendered = []
    for part in source.parts:
        if isinstance(part, str):
            rendered.append(part)
            continue
        value = source.nodes[part]
        for item in sorted(edits.get(part, []), key=lambda x: x.offset, reverse=True):
            left = "" if item.offset == 0 or value[item.offset - 1].isspace() else " "
            right = "" if item.offset == len(value) or value[item.offset].isspace() else " "
            value = value[:item.offset] + left + "{{" + item.key + "}}" + right + value[item.offset:]
        rendered.append(escape(value, quote=False))
    compiled = "".join(rendered)
    schema = plan.field_schema.model_dump(mode="json")
    validate_placeholders(compiled, schema)
    result = {"content_html": compiled, "field_schema": schema}
    if include_insertions:
        result["insertions"] = resolved_insertions
    return result
