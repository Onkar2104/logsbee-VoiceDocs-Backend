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
