"""Lossless content transport; callers retain fallback until metadata is committed."""
import hashlib
import json
import secrets

from fastapi import HTTPException

from app.services.google_drive_service import GoogleDriveService, DRIVE_API, UPLOAD_API


class DriveContentStorage:
    @staticmethod
    def upload(db, owner_id, resource_id, payload, *, folder_id=None):
        connection = GoogleDriveService.connection(db, str(owner_id))
        if connection is None:
            raise HTTPException(409, "Connect Google Drive before backing up content.")
        token = GoogleDriveService._access_token(db, connection)
        folder_id = folder_id or GoogleDriveService._documents_folder(db, connection, token)
        data = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        boundary = "voicedocs_" + secrets.token_hex(16)
        marker = boundary.encode("ascii")
        metadata = json.dumps({
            "name": f"{resource_id}.json",
            "parents": [folder_id],
            "mimeType": "application/json",
        }).encode("utf-8")
        body = (
            b"--" + marker + b"\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
            + metadata + b"\r\n--" + marker
            + b"\r\nContent-Type: application/json\r\n\r\n"
            + data + b"\r\n--" + marker + b"--\r\n"
        )
        remote = GoogleDriveService._drive_request(
            "POST", f"{UPLOAD_API}/files", token,
            params={"uploadType": "multipart", "fields": "id,size,md5Checksum"},
            headers={"Content-Type": f"multipart/related; boundary={boundary}"},
            content=body,
        ).json()
        if (not remote.get("id") or str(remote.get("size")) != str(len(data))
                or remote.get("md5Checksum") != hashlib.md5(data).hexdigest()):
            raise HTTPException(502, "Google Drive content upload could not be verified.")
        return {"file_id": remote["id"], "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}

    @staticmethod
    def download(db, owner_id, file_id, expected_sha256):
        connection = GoogleDriveService.connection(db, str(owner_id))
        if connection is None:
            raise HTTPException(409, "Reconnect the content owner's Google Drive.")
        token = GoogleDriveService._access_token(db, connection)
        data = GoogleDriveService._drive_request(
            "GET", f"{DRIVE_API}/files/{file_id}", token, params={"alt": "media"}
        ).content
        if hashlib.sha256(data).hexdigest() != expected_sha256:
            raise HTTPException(502, "Google Drive content integrity check failed.")
        try:
            return json.loads(data.decode("utf-8"))
        except (UnicodeError, ValueError) as exc:
            raise HTTPException(502, "Google Drive content is invalid.") from exc
