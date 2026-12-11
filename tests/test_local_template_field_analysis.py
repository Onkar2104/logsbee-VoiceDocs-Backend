from app.services.local_template_field_analysis import suggest_local_fields


def test_local_multilingual_fields_preserve_source():
    result = suggest_local_fields(
        "<p>Marriage date: ____</p><p>प्रतिवादीचे नाव:</p><p>आवेदक का नाम:</p>"
    )
    assert [field["key"] for field in result["field_schema"]["fields"]] == [
        "details.marriage_date", "details.respondent_full_name", "details.applicant_full_name"
    ]
    assert "Marriage date: ____" in result["content_html"]
    assert "{{details.marriage_date}}" in result["content_html"]
    assert "{{details.respondent_full_name}}" in result["content_html"]


def test_local_does_not_guess_ambiguous_or_populated_fields():
    assert suggest_local_fields("<p>Name:</p><p>Marriage date: 2020</p>") is None


def test_local_reuses_repeated_field():
    result = suggest_local_fields("<p>Marriage date:</p><p>Date of marriage:</p>")
    assert len(result["field_schema"]["fields"]) == 1
    assert result["content_html"].count("{{details.marriage_date}}") == 2
