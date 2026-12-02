"""Match decrypted content without storing a searchable plaintext index."""
import re


def matches_content(content: str, pattern: str) -> bool:
    # Match SQL LIKE wildcard behavior, including escaped wildcard characters.
    parts = []
    escaped = False
    for char in pattern:
        if escaped:
            parts.append(re.escape(char))
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == "%":
            parts.append(".*")
        elif char == "_":
            parts.append(".")
        else:
            parts.append(re.escape(char))
    if escaped:
        parts.append(re.escape("\\"))
    return re.fullmatch("".join(parts), content, re.IGNORECASE | re.DOTALL) is not None
