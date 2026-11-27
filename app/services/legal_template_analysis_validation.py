"""Compile AI-proposed insertions without accepting AI-generated HTML."""
from html import escape
from html.parser import HTMLParser

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.schemas.legal_template_fields import TemplateFieldSchema
from app.services.legal_template_placeholders import extract_placeholders, validate_placeholders, safe_start_tag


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


def compile_analysis(html, raw_plan):
    source = parse_source(html)
    plan = AnalysisPlan.model_validate(raw_plan)
    fields = {f.key: f for f in plan.field_schema.fields}
    if any(f.sensitive for f in fields.values()):
        raise ValueError("Sensitive fields are not supported.")
    locations = set()
    edits = {}
    for item in plan.insertions:
        if item.key not in fields or item.node >= len(source.nodes):
            raise ValueError("Invalid insertion reference.")
        node = source.nodes[item.node]
        if item.offset > len(node):
            raise ValueError("Invalid insertion offset.")
        location = (item.node, item.offset)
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
            value = value[:item.offset] + " {{" + item.key + "}} " + value[item.offset:]
        rendered.append(escape(value, quote=False))
    compiled = "".join(rendered)
    schema = plan.field_schema.model_dump(mode="json")
    validate_placeholders(compiled, schema)
    return {"content_html": compiled, "field_schema": schema}
