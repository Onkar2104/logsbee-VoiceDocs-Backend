"""Extract declared placeholders from unfilled legal template HTML."""
import re
from html.parser import HTMLParser

from app.schemas.legal_template_fields import TemplateFieldSchema

TOKEN = re.compile(r"\{\{([a-z][a-z0-9_]*\.[a-z][a-z0-9_]*)\}\}")


class _PlaceholderParser(HTMLParser):
    allowed = {"h1", "h2", "h3", "p", "strong", "em", "ol", "ul", "li", "br"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.keys = []
        self.stack = []

    def handle_starttag(self, tag, attrs):
        if tag not in self.allowed or attrs:
            raise ValueError("Unsupported template HTML")
        if tag != "br":
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        if tag != "br" or attrs:
            raise ValueError("Unsupported self-closing template tag")

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1] != tag:
            raise ValueError("Unbalanced template HTML")
        self.stack.pop()

    def handle_data(self, data):
        self.keys.extend(TOKEN.findall(data))
        remaining = TOKEN.sub("", data)
        if "{" in remaining or "}" in remaining:
            raise ValueError("Malformed or unsupported placeholder")

    def handle_comment(self, data):
        raise ValueError("Template comments are not allowed")

    def handle_decl(self, decl):
        raise ValueError("Template declarations are not allowed")

    def handle_pi(self, data):
        raise ValueError("Template processing instructions are not allowed")

    def unknown_decl(self, data):
        raise ValueError("Unsupported template declaration")


def extract_placeholders(content_html: str) -> list[str]:
    """Return distinct keys in first-occurrence order; never evaluate expressions."""
    if not content_html.strip() or len(content_html) > 200_000:
        raise ValueError("Invalid template content length")
    parser = _PlaceholderParser()
    parser.feed(content_html)
    parser.close()
    if parser.stack:
        raise ValueError("Unbalanced template HTML")
    return list(dict.fromkeys(parser.keys))


def validate_placeholders(content_html: str, field_schema: dict) -> list[str]:
    schema = TemplateFieldSchema.model_validate(field_schema)
    keys = extract_placeholders(content_html)
    declared = {field.key for field in schema.fields}
    unknown = set(keys) - declared
    unused = declared - set(keys)
    if unknown:
        raise ValueError("Undeclared placeholders: " + ", ".join(sorted(unknown)))
    if unused:
        raise ValueError("Unused field definitions: " + ", ".join(sorted(unused)))
    return keys
