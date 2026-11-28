"""Best-effort backup of a committed case document."""
import logging

from app.services.document_service import DocumentService

logger = logging.getLogger(__name__)


def backup_committed_case_document(db, user, document_id):
    if document_id is None:
        return
    try:
        document = DocumentService._get_visible_document(db, document_id, user)
        if DocumentService._automatic_backup_enabled(db, document.owner_user_id):
            DocumentService.backup(db, document_id, user)
    except Exception:
        db.rollback()
        # Never log document content, credentials or provider response bodies.
        logger.warning("Post-commit case document backup unsuccessful")


def backup_committed_case_version(db, user, document_id, version_id):
    if version_id is None:
        return
    try:
        document = DocumentService._get_visible_document(db, document_id, user)
        if DocumentService._automatic_backup_enabled(db, document.owner_user_id):
            from app.api.routes.documents import backup_document_version
            backup_document_version(document_id, version_id, db, user)
    except Exception:
        db.rollback()
        logger.warning("Post-commit preserved version backup unsuccessful")
