"""Match decrypted content without a searchable plaintext index or regex backtracking."""

import re


def matches_content(content: str, pattern: str) -> bool:
    # Split LIKE into fixed-width chunks separated by unescaped percent signs.
    # Each chunk uses only literals and single-character wildcards.
    chunks = [""]
    escaped = False
    for char in pattern:
        if escaped:
            chunks[-1] += re.escape(char)
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == "%":
            chunks.append("")
        elif char == "_":
            chunks[-1] += "."
        else:
            chunks[-1] += re.escape(char)
    if escaped:
        chunks[-1] += re.escape("\\")
    flags = re.IGNORECASE | re.DOTALL
    if len(chunks) == 1:
        return re.fullmatch(chunks[0], content, flags) is not None
    prefix = re.match(chunks[0], content, flags)
    if prefix is None:
        return False
    start = prefix.end()
    # Fixed-width suffix: match only at the final possible position.
    suffix = chunks[-1]
    width = len(re.sub(r"\\.", "x", suffix))
    end = len(content) - width
    if end < start or re.fullmatch(suffix, content[end:], flags) is None:
        return False
    for chunk in chunks[1:-1]:
        if chunk:
            match = re.compile(chunk, flags).search(content, start, end)
            if match is None:
                return False
            start = match.end()
    return True
