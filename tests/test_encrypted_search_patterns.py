import pytest
from app.services.encrypted_document_search import matches_content


@pytest.mark.parametrize("content,pattern,expected", [
    ("Hello world", "%WORLD%", True),
    ("abc", "a_c", True),
    ("a\nb", "a_b", True),
    ("a%b", r"a\%b", True),
    ("a_b", r"a\_b", True),
    ("abc", "a%d", False),
    ("ab", "ab%b", False),
    ("abcabc", "a%bc", True),
    ("", "%%", True),
    ("a" * 10000, "%a" * 30 + "%z%", False),
])
def test_like_patterns(content, pattern, expected):
    assert matches_content(content, pattern) is expected


def test_search_term_boundary():
    from fastapi import HTTPException
    from app.services.encrypted_document_search import search_pattern
    assert search_pattern("x" * 256) == "%" + "x" * 256 + "%"
    with pytest.raises(HTTPException) as exc:
        search_pattern("x" * 257)
    assert exc.value.status_code == 422


def test_encrypted_search_row_budget():
    from fastapi import HTTPException
    from app.services.encrypted_document_search import bounded_candidates
    assert len(list(bounded_candidates((i, "a") for i in range(2000)))) == 2000
    with pytest.raises(HTTPException) as exc:
        list(bounded_candidates((i, "a") for i in range(2001)))
    assert exc.value.status_code == 422


def test_encrypted_search_byte_budget():
    from fastapi import HTTPException
    from app.services.encrypted_document_search import bounded_candidates
    envelope = "a" * (1024 * 1024)
    assert len(list(bounded_candidates((i, envelope) for i in range(32)))) == 32
    with pytest.raises(HTTPException) as exc:
        list(bounded_candidates((i, envelope) for i in range(33)))
    assert exc.value.status_code == 422
