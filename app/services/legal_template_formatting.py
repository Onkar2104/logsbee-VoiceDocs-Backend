"""Format reusable wording without creating documents or changing facts."""
from fastapi import HTTPException

from app.services.document_formatting_service import DocumentFormattingService
from app.services.legal_template_analysis_validation import parse_source


def source_text(html: str) -> str:
    parser = parse_source(html)
    parts = []
    for part in parser.parts:
        if isinstance(part, int):
            parts.append(parser.nodes[part])
        elif part.split(" ", 1)[0].rstrip(">") in {
            "<p", "</p", "<h1", "</h1", "<h2", "</h2", "<h3", "</h3",
            "<li", "</li", "<br", "<br/", "<blockquote", "</blockquote",
        }:
            parts.append("\n")
    return "".join(parts).strip()


def format_template_content(html: str, *, consent_check=None) -> str:
    try:
        source = source_text(html)
    except ValueError as exc:
        raise HTTPException(422, "Invalid reusable template content.") from exc
    if not source:
        raise HTTPException(422, "Enter template content before formatting.")
    _, formatted = DocumentFormattingService.format_transcript(
        source, document_mode="format", template_improvement=True,
        consent_check=consent_check,
    )
    try:
        if len(formatted) > 200000 or " ".join(source_text(formatted).split()) != " ".join(source.split()):
            raise ValueError("Template wording changed.")
    except ValueError as exc:
        raise HTTPException(502, "Formatting could not preserve the template wording. Please retry.") from exc
    return formatted
