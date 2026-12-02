from uuid import UUID
import httpx
from fastapi import HTTPException, status

from app.core.config import settings
from app.schemas.logsbee import LogsbeeUserContext


class LogsbeeClient:
    """Small HTTP client for the Logsbee User Management API."""

    def __init__(self) -> None:
        self.base_url = settings.logsbee_user_api_base_url.rstrip("/")
        self.timeout = settings.logsbee_user_api_timeout_seconds

    def get_current_user(self, access_token: str) -> LogsbeeUserContext:
        try:
            with httpx.Client(base_url=self.base_url, timeout=self.timeout) as client:
                response = client.get(
                    "/api/users/me",
                    headers={"Authorization": f"Bearer {access_token}"},
                )

            if response.status_code in (401, 403):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid or expired Logsbee access token",
                    headers={"WWW-Authenticate": "Bearer"},
                )

            if response.is_error:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Logsbee User Management API returned an error",
                )

            try:
                return LogsbeeUserContext.model_validate(response.json())
            except (ValueError, TypeError):
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Logsbee returned an invalid user context",
                )

        except httpx.TimeoutException:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Logsbee User Management API timed out",
            )
        except httpx.RequestError:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Logsbee User Management API is unavailable",
            )

    def get_member_summary(self, access_token: str, user_id) -> dict:
        """Fetch a same-account member identity from Logsbee."""
        try:
            with httpx.Client(base_url=self.base_url, timeout=self.timeout) as client:
                response = client.get(
                    f"/api/users/membership/{user_id}",
                    headers={"Authorization": f"Bearer {access_token}"},
                )
            if response.status_code in (401, 403):
                raise HTTPException(status_code=403, detail="Unable to verify target user access.")
            if response.status_code == 404:
                return {}
            if response.is_error:
                raise HTTPException(status_code=502, detail="Logsbee could not retrieve member details.")
            return response.json()
        except httpx.TimeoutException:
            raise HTTPException(status_code=503, detail="Logsbee User Management API timed out.")
        except httpx.RequestError:
            raise HTTPException(status_code=503, detail="Logsbee User Management API is unavailable.")

    def verify_same_account_member(self, access_token: str, user_id) -> None:
        """Ask Logsbee to verify that a target user belongs to the caller's account."""
        try:
            with httpx.Client(base_url=self.base_url, timeout=self.timeout) as client:
                response = client.get(
                    f"/api/users/membership/{user_id}",
                    headers={"Authorization": f"Bearer {access_token}"},
                )
            if response.status_code in (401, 403):
                raise HTTPException(status_code=403, detail="Unable to verify target user's account membership.")
            if response.status_code == 404:
                raise HTTPException(status_code=404, detail="Target user is not in your account.")
            if response.is_error:
                raise HTTPException(status_code=502, detail="Logsbee could not verify target user membership.")
        except httpx.TimeoutException:
            raise HTTPException(status_code=503, detail="Logsbee User Management API timed out.")
        except httpx.RequestError:
            raise HTTPException(status_code=503, detail="Logsbee User Management API is unavailable.")

    def get_reminder_admins(self, account_id=None):
        secret = settings.voicedocs_reminder_service_token
        if len(secret) < 32:
            raise RuntimeError("Reminder service token is not configured.")
        try:
            with httpx.Client(base_url=self.base_url, timeout=self.timeout) as client:
                response = client.get(
                    "/api/internal/voicedocs/reminder-admins",
                    params={"account_id": str(account_id)} if account_id else {},
                    headers={"Authorization": "Bearer " + secret},
                )
                response.raise_for_status()
                rows = response.json()["items"]
                result = [(UUID(row["account_id"]), UUID(row["user_id"]), row["organization"]) for row in rows]
                if any(not isinstance(n, str) or not n.strip() or (account_id is not None and a != account_id) for a, _, n in result):
                    raise ValueError("Invalid reminder identity")
                return result
        except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
            raise RuntimeError("Reminder identity verification failed.") from None

    def get_security_admins(self, account_id):
        from email_validator import validate_email, EmailNotValidError
        secret = settings.voicedocs_reminder_service_token
        if len(secret) < 32:
            raise RuntimeError("Security identity service is not configured.")
        try:
            account = UUID(str(account_id))
            with httpx.Client(base_url=self.base_url, timeout=self.timeout) as client:
                response = client.get("/api/internal/voicedocs/security-admins",
                    params={"account_id": str(account)},
                    headers={"Authorization": "Bearer " + secret})
                response.raise_for_status()
                rows = response.json()["items"]
            result = {}
            for row in rows:
                if UUID(row["account_id"]) != account:
                    raise ValueError("Invalid organization")
                uid = UUID(row["user_id"])
                if uid in result:
                    raise ValueError("Duplicate recipient")
                result[uid] = validate_email(row["email"], check_deliverability=False).normalized
            return list(result.items())
        except (httpx.HTTPError, ValueError, TypeError, KeyError, EmailNotValidError):
            raise RuntimeError("Security recipient verification failed.") from None


logsbee_client = LogsbeeClient()
