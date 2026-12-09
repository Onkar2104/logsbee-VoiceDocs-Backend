from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi import HTTPException

from app.integrations.logsbee import client as identity


def test_pool_reuse_and_shutdown():
    service = identity.LogsbeeClient()
    with ThreadPoolExecutor(max_workers=8) as executor:
        clients = list(executor.map(lambda _: service._get_client(), range(20)))
    assert all(client is clients[0] for client in clients)
    service.close()
    assert clients[0].is_closed
    try:
        assert service._get_client() is not clients[0]
    finally:
        service.close()


def test_live_authorization_and_cookie_isolation(monkeypatch):
    requests = []
    original = httpx.Client

    def handler(request):
        requests.append(request)
        token = request.headers["Authorization"]
        return httpx.Response(
            403 if token == "Bearer revoked" else 200,
            json={"member": token},
            headers={"Set-Cookie": "session=private; Path=/"},
        )

    def factory(**kwargs):
        return original(**kwargs, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(identity.httpx, "Client", factory)
    service = identity.LogsbeeClient()
    try:
        assert service.get_member_summary("first", "member") == {"member": "Bearer first"}
        assert service.get_member_summary("second", "member") == {"member": "Bearer second"}
        with pytest.raises(HTTPException) as exc:
            service.get_member_summary("revoked", "member")
        assert exc.value.status_code == 403
        assert len(requests) == 3
        assert all("cookie" not in request.headers for request in requests)
        assert not service._get_client().cookies
    finally:
        service.close()


@pytest.mark.parametrize("enabled,expected", [
    (False, "/api/users/me"),
    (True, "/api/users/authorization-context"),
])
def test_authorization_context_selection_and_revocation(monkeypatch, enabled, expected):
    monkeypatch.setattr(identity.settings, "logsbee_authorization_context_enabled", enabled)
    service = identity.LogsbeeClient()
    requests = []
    def handler(request):
        requests.append(request)
        assert request.url.path == expected
        if len(requests) > 1:
            return httpx.Response(401)
        return httpx.Response(200, json={
            "id": "user", "first_name": "Test", "last_name": "User",
            "email": "test@example.com", "is_email_verified": True,
            "is_contact_verified": False, "is_two_factor_authenticated": True,
        })
    service._client = httpx.Client(base_url="http://identity.test", transport=httpx.MockTransport(handler))
    try:
        assert service.get_current_user("token").is_two_factor_authenticated
        with pytest.raises(HTTPException) as exc:
            service.get_current_user("token")
        assert exc.value.status_code == 401
        assert len(requests) == 2
    finally:
        service.close()
