"""Export authorization is separate from view and edit permission."""
import logging
import json
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from app.repositories.document_repository import DocumentRepository
from app.services.document_service import DocumentService

logger = logging.getLogger("docsbee.security.export")


def audit_export(operation, outcome, document_id, user, target=None):
    def identifier(value):
        try:
            return str(UUID(str(value)))
        except (ValueError, TypeError, AttributeError):
            return None
    event = {
        "event": "document_export", "timestamp": datetime.now(timezone.utc).isoformat(),
        "operation": operation, "outcome": outcome,
        "document_id": identifier(document_id), "actor_id": identifier(user.id),
        "account_id": identifier(user.account_id), "target_id": identifier(target),
    }
    logger.info("%s", json.dumps(event))
    from app.services.workspace_security_events import persist_event
    persist_event(event)


def can_export(db, document, user):
    account = DocumentService._require_account(user)
    if document.account_id != account:
        return False
    if DocumentService._can_manage(document, user):
        return True
    share = DocumentRepository.get_share(db, document.id, UUID(user.id))
    return share is not None and share.can_export is True


def require_export(db, document_id, user, operation):
    try:
        document = DocumentService._get_visible_document(db, document_id, user)
        if not can_export(db, document, user):
            raise HTTPException(403, "Document export has not been authorized.")
    except HTTPException:
        audit_export(operation, "denied", document_id, user)
        raise
    audit_export(operation, "authorized", document_id, user)
    return document


def set_export_permission(db, document_id, target_id, enabled, user):
    try:
        document = DocumentService._get_visible_document(db, document_id, user)
        if not DocumentService._can_manage(document, user):
            raise HTTPException(403, "Only the owner or Account Admin can manage export permissions.")
        share = DocumentRepository.get_share(db, document.id, target_id)
        if share is None:
            raise HTTPException(404, "Document share not found.")
        share.can_export = enabled
        db.commit()
        db.refresh(share)
    except Exception:
        db.rollback()
        audit_export("permission_update", "failed", document_id, user, target_id)
        raise
    audit_export("permission_update", "granted" if enabled else "revoked", document_id, user, target_id)
    return share
