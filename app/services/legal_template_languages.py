"""Language selection and structural checks for unfilled template translations."""
import re
from collections import Counter
from html.parser import HTMLParser

from app.schemas.legal_template_fields import TemplateFieldSchema

LANGUAGE = re.compile(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*")
PLACEHOLDER = re.compile(r"\{\{([a-z][a-z0-9_.]*)\}\}")


def normalize_language(code: str) -> str:
    code = code.strip()
    if len(code) > 35 or not LANGUAGE.fullmatch(code):
        raise ValueError("Invalid language code")
    return code.lower()


def select_approved_version(versions, language_code: str):
    """Caller must restrict versions to an authorized, published template."""
    language = normalize_language(language_code)
    eligible = [
        version for version in versions
        if normalize_language(version.language_code) == language
        and version.review_status == "approved"
        and version.reviewed_by is not None
        and version.reviewed_at is not None
    ]
    return max(eligible, key=lambda version: version.version_number, default=None)


class _Structure(HTMLParser):
    allowed = {"h1", "h2", "h3", "p", "strong", "em", "ol", "ul", "li", "br"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.events = []
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag not in self.allowed or attrs:
            raise ValueError("Unsupported translated HTML")
        self.events.append(("start", tag))

    def handle_endtag(self, tag):
        if tag not in self.allowed:
            raise ValueError("Unsupported translated HTML")
        self.events.append(("end", tag))

    def handle_data(self, data):
        self.text.append(data)

    def handle_comment(self, data):
        raise ValueError("HTML comments are not allowed")

    def handle_decl(self, decl):
        raise ValueError("HTML declarations are not allowed")

    def handle_pi(self, data):
        raise ValueError("HTML processing instructions are not allowed")


def _inspect(html):
    if not html.strip() or len(html) > 200_000:
        raise ValueError("Invalid template content length")
    parser = _Structure()
    parser.feed(html)
    parser.close()
    text = "".join(parser.text)
    remainder = PLACEHOLDER.sub("", text)
    if "{{" in remainder or "}}" in remainder:
        raise ValueError("Malformed template placeholder")
    return parser.events, Counter(PLACEHOLDER.findall(text))


def validate_translation(source_html, translated_html, source_schema, translated_schema):
    source_structure, source_keys = _inspect(source_html)
    target_structure, target_keys = _inspect(translated_html)
    if source_structure != target_structure or source_keys != target_keys:
        raise ValueError("Translation must preserve HTML structure and placeholders")
    source = TemplateFieldSchema.model_validate(source_schema)
    target = TemplateFieldSchema.model_validate(translated_schema)
    def structural_fields(schema):
        return [
            (f.key, f.field_type, f.required, f.sensitive, [o.value for o in f.options])
            for f in schema.fields
        ]
    if structural_fields(source) != structural_fields(target):
        raise ValueError("Translation must preserve field definitions")
    if set(source_keys) != {f.key for f in source.fields}:
        raise ValueError("Template placeholders must match the field schema")
    return target.model_dump(mode="json")


def build_translation_draft(source, language_code, translated_html, translated_schema):
    """Build an unapproved payload; persistence and provider calls belong to later services."""
    language = normalize_language(language_code)
    if language == normalize_language(source.language_code):
        raise ValueError("Translation must use a different language")
    schema = validate_translation(source.content_html, translated_html, source.field_schema, translated_schema)
    return {
        "template_id": source.template_id,
        "language_code": language,
        "content_html": translated_html,
        "field_schema": schema,
        "review_status": "draft",
        "reviewed_by": None,
        "reviewed_at": None,
    }
