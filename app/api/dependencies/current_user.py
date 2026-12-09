from app.core.performance import measure
from fastapi import Depends, HTTPException, Request, status
from app.core.config import settings
from app.integrations.logsbee.inflight import InFlightIdentityReads
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.integrations.logsbee.client import logsbee_client
from app.schemas.logsbee import LogsbeeUserContext

bearer_scheme = HTTPBearer(auto_error=False)


def get_access_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> str:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer access token is required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return credentials.credentials


_identity_reads = InFlightIdentityReads()
# Only explicitly reviewed list/summary reads, never mutations or exports.
_ELIGIBLE_ROUTES = {
    "list_documents", "list_clients", "all_cases", "get_sharing_summary",
    "organization_summary",
}


@measure("auth")
def get_current_user(
    access_token: str = Depends(get_access_token),
    request: Request = None,
) -> LogsbeeUserContext:
    route = request.scope.get("route") if request is not None else None
    if (
        settings.logsbee_identity_read_coalescing_enabled
        and request is not None
        and request.method == "GET"
        and getattr(route, "name", None) in _ELIGIBLE_ROUTES
    ):
        return _identity_reads.read(access_token, logsbee_client.get_current_user)
    return logsbee_client.get_current_user(access_token)
