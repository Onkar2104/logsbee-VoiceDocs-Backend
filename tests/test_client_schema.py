import pytest
from pydantic import ValidationError

from app.schemas.client import ClientCreate, ClientUpdate, normalize_phone


@pytest.mark.parametrize("raw", ["9876543210", "09876543210", "+91 98765-43210", "919876543210", "00919876543210"])
def test_indian_phone_normalization(raw):
    assert normalize_phone(raw) == "+919876543210"


@pytest.mark.parametrize("raw", ["123", "+91 1234567890", "abc", "+0123456789"])
def test_invalid_phone(raw):
    with pytest.raises(ValueError):
        normalize_phone(raw)


def test_optional_email_and_partial_update():
    assert ClientCreate(first_name="A", last_name="B", phone_number="9876543210").email is None
    assert ClientUpdate(email=None).model_dump(exclude_unset=True) == {"email": None}


@pytest.mark.parametrize("field", ["first_name", "last_name", "phone_number"])
def test_required_fields_cannot_be_cleared(field):
    with pytest.raises(ValidationError):
        ClientUpdate(**{field: None})


def test_reject_account_override():
    with pytest.raises(ValidationError):
        ClientCreate(first_name="A", last_name="B", phone_number="9876543210", account_id="other")
