"""Deterministic, non-mutating field suggestions for reusable legal templates.

The detector deliberately returns locations for review. It never rewrites legal
source text and never assigns an ambiguous party to the selected client.
"""
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import unicodedata

from app.services.legal_template_analysis_validation import parse_source
from app.services.legal_template_languages import normalize_language


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(value.split())


# Canonical facts are shared across categories. Aliases are matching hints only;
# a field is emitted only when the source contains an explicit blank or label.
FIELD_REGISTRY = {
    "details.full_name": ("text", ("full name", "name", "नाव", "पूर्ण नाव", "नाम", "पूरा नाम", "नावाचे पूर्ण स्वरूप")),
    "details.father_name": ("text", ("father name", "father's name", "वडिलांचे नाव", "पित्याचे नाम", "पिता का नाम")),
    "details.mother_name": ("text", ("mother name", "mother's name", "आईचे नाव", "माता का नाम")),
    "details.spouse_name": ("text", ("spouse name", "husband name", "wife name", "पतीचे नाव", "पत्नीचे नाव", "पति का नाम", "पत्नी का नाम")),
    "details.respondent_full_name": ("text", ("defendant name", "प्रतिवादीचे नाव", "प्रतिवादी का नाम")),
    "details.applicant_full_name": ("text", ("applicant name", "petitioner name", "plaintiff name", "अर्जदाराचे नाव", "याचिकाकर्त्याचे नाव", "आवेदक का नाम", "याचिकाकर्ता का नाम")),
    "details.witness_name": ("text", ("witness name", "साक्षीदाराचे नाव", "गवाह का नाम")),
    "details.address": ("address", ("address", "पत्ता", "पता")),
    "details.respondent_address": ("address", ("respondent address", "प्रतिवादीचा पत्ता", "प्रतिवादी का पता")),
    "details.applicant_address": ("address", ("applicant address", "petitioner address", "अर्जदाराचा पत्ता", "आवेदक का पता")),
    "details.date": ("date", ("date", "दिनांक", "तारीख")),
    "details.marriage_date": ("date", ("date of marriage", "marriage date", "विवाहाची तारीख", "लग्नाची तारीख", "विवाह की तारीख", "शादी की तारीख")),
    "details.separation_date": ("date", ("date of separation", "separation date", "विभक्त होण्याची तारीख", "अलगाव की तारीख")),
    "details.birth_date": ("date", ("date of birth", "birth date", "जन्मतारीख", "जन्म तारीख")),
    "case.filing_date": ("date", ("filing date", "दाखल तारीख", "दायर करने की तारीख")),
    "case.case_number": ("text", ("case number", "suit number", "प्रकरण क्रमांक", "खटला क्रमांक", "वाद क्रमांक", "मामला संख्या")),
    "case.court_name": ("text", ("court name", "name of court", "न्यायालयाचे नाव", "न्यायालय का नाम")),
    "details.property_description": ("textarea", ("property description", "वर्णन मिळकतीचे", "मालमत्तेचे वर्णन", "संपत्ति का विवरण")),
    "details.property_address": ("address", ("property address", "मिळकतीचा पत्ता", "मालमत्तेचा पत्ता", "संपत्ति का पता")),
    "details.amount": ("decimal", ("amount", "sum of", "रक्कम", "रुपये", "राशि", "रकम")),
    "details.agreement_date": ("date", ("agreement date", "कराराची तारीख", "समझौते की तारीख")),
    "details.notice_date": ("date", ("notice date", "नोटीसची तारीख", "नोटिस की तारीख")),
    "details.marriage_place": ("text", ("place of marriage", "विवाहाचे ठिकाण", "विवाह का स्थान")),
    "details.divorce_grounds": ("textarea", ("grounds for divorce", "grounds of divorce", "घटस्फोटाची कारणे", "तलाक के आधार")),
}

# Generated from the actual system template field schemas. A catalog test
# verifies that every current schema key and case type appears in this resource.
_CATALOG_PATH = Path(__file__).parents[1] / "resources" / "legal_templates" / "v1" / "canonical_fields.json"
_CATALOG = json.loads(_CATALOG_PATH.read_text(encoding="utf-8"))
CATALOG_FIELD_KEYS = {key: set(value) for key, value in _CATALOG["case_types"].items()}
for _field in _CATALOG["fields"]:
    _key, _field_type = _field["key"], _field["field_type"]
    _existing = FIELD_REGISTRY.get(_key)
    if _existing is None:
        FIELD_REGISTRY[_key] = (_field_type, tuple(_field["aliases"]))
    elif _existing[0] == _field_type:
        FIELD_REGISTRY[_key] = (_field_type, tuple(dict.fromkeys((*_existing[1], *_field["aliases"]))))

_ALIAS_INDEX = {}
for _key, (_type, _aliases) in FIELD_REGISTRY.items():
    for _alias in _aliases:
        _values = _ALIAS_INDEX.setdefault(_normalize(_alias), [])
        if (_key, _type) not in _values:
            _values.append((_key, _type))

_alias_expression = "|".join(
    re.escape(alias).replace(r"\ ", r"\s+")
    for alias in sorted(_ALIAS_INDEX, key=len, reverse=True)
)
_KNOWN_BLANK = re.compile(
    rf"(?<![\w])(?P<label>{_alias_expression})(?![\w])(?P<colon>\s*[:\uFF1A])\s*(?P<blank>_{{3,}}|\.{{4,}}|\u2026{{2,}})",
    re.IGNORECASE,
)
_BRACKETED_HINT = re.compile(
    rf"(?<![\w])(?:\[|\()\s*(?P<label>{_alias_expression})\s*(?P<close>\]|\))",
    re.IGNORECASE,
)
_ANY_BLANK = re.compile(r"_{3,}|\.{4,}|\u2026{2,}")
_SIGNATURE_LABEL = re.compile(
    r"\b(signature|sign here|witness signature|\u0938\u094d\u0935\u093e\u0915\u094d\u0937\u0930\u0940|\u0939\u0938\u094d\u0924\u093e\u0915\u094d\u0937\u0930)\b",
    re.IGNORECASE,
)


def _label_match(text: str):
    """Match a whole explicit label immediately before a colon and blank."""
    cleaned = text.strip()
    if not cleaned or len(cleaned) > 180:
        return None
    # Only recognize a line ending in a colon, with an empty value after it.
    match = re.fullmatch(
        r"\s*(?:\d+[.)]\s*)?(.{1,120}?)\s*[:：]\s*(?P<blank>_{3,}|\.{4,}|…{2,})?\s*",
        cleaned)
    if not match:
        return None
    label = match.group(1).strip(" \t.\u0964\u0965")
    normalized = _normalize(label)
    found = _ALIAS_INDEX.get(normalized, [])
    if len(found) == 1:
        key, field_type = found[0]
        blank_match = re.search(r"_{3,}|\.{4,}|…{2,}", text)
        insertion_offset = len(text) if not re.search(r"[:：]\s*(?:_{3,}|\.{4,}|…{2,})\s*$", cleaned) else max(text.rfind(":"), text.rfind("：")) + 1
        return {"field_key": key, "field_type": field_type, "label": label,
                "confidence": "high", "reason": "recognized_empty_label",
                "insertion_offset": insertion_offset,
                "remove_start": insertion_offset if blank_match else None,
                "remove_end": blank_match.end() if blank_match else None}
    # An explicit blank remains visible even when its legal meaning is unknown.
    insertion_offset = len(text) if not re.search(r"[:：]\s*(?:_{3,}|\.{4,}|…{2,})\s*$", cleaned) else max(text.rfind(":"), text.rfind("：")) + 1
    blank_match = re.search(r"_{3,}|\.{4,}|…{2,}", text)
    return {"field_key": None, "field_type": "text", "label": label,
            "confidence": "unidentified", "reason": "unmapped_empty_label",
            "insertion_offset": insertion_offset,
            "remove_start": insertion_offset if blank_match else None,
            "remove_end": blank_match.end() if blank_match else None}


def _inline_label_candidates(text: str):
    """Find multiple explicitly labeled blank markers in one text node."""
    candidates, covered = [], []
    for match in _KNOWN_BLANK.finditer(text):
        prefix = text[:match.start()].strip()
        if prefix and not re.search(r"(?:\d+[.)]|[,;，；])$", prefix):
            continue
        found = _ALIAS_INDEX.get(_normalize(match.group("label")), [])
        if len(found) != 1:
            continue
        key, field_type = found[0]
        candidates.append({
            "field_key": key, "field_type": field_type,
            "label": match.group("label").strip(), "confidence": "high",
            "reason": "recognized_labeled_blank", "insertion_offset": match.end("colon"),
            "remove_start": match.end("colon"), "remove_end": match.end("blank"),
            "_order": match.start("blank"),
        })
        covered.append((match.start("blank"), match.end("blank")))
    for match in _BRACKETED_HINT.finditer(text):
        found = _ALIAS_INDEX.get(_normalize(match.group("label")), [])
        if len(found) > 1:
            continue
        key, field_type = found[0] if found else (None, "text")
        blank = re.match(r"\s*(?P<blank>_{3,}|\.{4,}|…{2,})", text[match.end():])
        start = match.end() if blank else None
        end = match.end() + blank.end("blank") if blank else None
        if start is not None:
            covered.append((start, end))
        candidates.append({
            "field_key": key, "field_type": field_type, "label": match.group("label").strip(),
            "confidence": "high" if key else "unidentified", "reason": "bracketed_field_hint",
            "insertion_offset": match.end(), "remove_start": start, "remove_end": end,
            "_order": match.start(),
        })
    for blank in _ANY_BLANK.finditer(text):
        if any(start <= blank.start() < end for start, end in covered):
            continue
        prefix = text[:blank.start()]
        colon = max(prefix.rfind(":"), prefix.rfind("\uFF1A"))
        boundary = max(prefix.rfind(","), prefix.rfind(";"),
                       prefix.rfind("\uFF0C"), prefix.rfind("\uFF1B"))
        if colon <= boundary:
            continue
        label = prefix[boundary + 1:colon].strip(" \t.")
        if not label or len(label) > 120 or ":" in label or "\uFF1A" in label:
            continue
        candidates.append({
            "field_key": None, "field_type": "text", "label": label,
            "confidence": "unidentified", "reason": "unmapped_labeled_blank",
            "insertion_offset": colon + 1, "remove_start": colon + 1,
            "remove_end": blank.end(), "_order": blank.start(),
        })
    candidates.sort(key=lambda item: item["_order"])
    for candidate in candidates:
        candidate.pop("_order")
    return candidates


def detect_template_fields(content_html: str, language: str = "en",
                           legal_category: str | None = None,
                           case_type: str | None = None) -> dict:
    """Return review candidates and unresolved blanks without changing source."""
    language = normalize_language(language)
    source = parse_source(content_html)
    findings, unresolved = [], []
    for node_index, text in enumerate(source.nodes):
        # Existing declared placeholders are already handled by their schema.
        if "{{" in text or "}}" in text:
            continue
        if _SIGNATURE_LABEL.search(text):
            continue
        inline = _inline_label_candidates(text)
        if inline:
            for candidate in inline:
                insertion_offset = candidate.pop("insertion_offset")
                item = {**candidate, "node": node_index, "start": 0,
                        "end": insertion_offset, "source_text": text}
                (findings if candidate["field_key"] else unresolved).append(item)
            continue
        candidate = _label_match(text)
        if candidate:
            insertion_offset = candidate.pop("insertion_offset", len(text))
            item = {**candidate, "node": node_index, "start": 0, "end": insertion_offset,
                    "source_text": text}
            (findings if candidate["field_key"] else unresolved).append(item)
            continue
        # Surface clear fill-in blanks, never signature separators, dates already
        # populated, numbered headings, or arbitrary punctuation.
        if re.search(r"_{3,}|(?:\.{4,}|…{2,})", text):
            if re.fullmatch(r"\s*(?:_{3,}|(?:\.{4,}|…{2,}))\s*", text):
                continue
            unresolved.append({"field_key": None, "field_type": "text", "label": "",
                               "confidence": "unidentified", "reason": "unlabeled_blank",
                               "node": node_index, "start": 0, "end": len(text),
                               "source_text": text})
    return {"source_hash": sha256(content_html.encode("utf-8")).hexdigest(),
            "language": language, "findings": findings, "unresolved": unresolved,
            "catalog_field_keys": sorted(CATALOG_FIELD_KEYS.get(
                f"{legal_category}:{case_type}", set())),
            "source_nodes": [{"node": i, "text": text[:500], "length": len(text)}
                             for i, text in enumerate(source.nodes[:300])],
            # Even an empty result needs an explicit user decision.
            "requires_review": True, "source_unchanged": True}
