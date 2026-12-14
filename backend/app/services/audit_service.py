"""
Audit Logging Service
Provides a standardized helper to record security and operational events
into the audit_logs table.
"""

import json
import logging
from typing import Optional, Dict, Any
from sqlalchemy.orm import Session
from fastapi import Request

from app.models import AuditLog

logger = logging.getLogger(__name__)


def log_audit_event(
    db: Session,
    action: str,
    user_id: Optional[str] = None,
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    ip_address: Optional[str] = None,
    company_id: Optional[str] = None,
) -> Optional[AuditLog]:
    """
    Creates an AuditLog record in the database.
    Catches and logs any database errors so audit logging never crashes
    primary business operations.
    """
    try:
        meta_str = json.dumps(metadata) if metadata else None
        audit = AuditLog(
            user_id=user_id,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            metadata_json=meta_str,
            ip_address=ip_address,
            company_id=company_id,
        )
        db.add(audit)
        db.commit()
        db.refresh(audit)
        return audit
    except Exception as e:
        logger.error("Failed to write audit log event '%s': %s", action, e)
        db.rollback()
        return None


def get_client_ip(request: Request) -> str:
    """Extracts client IP address supporting reverse proxy headers."""
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()
    return request.client.host if request.client else "unknown"
