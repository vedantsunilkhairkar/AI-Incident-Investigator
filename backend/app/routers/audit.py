"""
Audit Logs API Router
Provides GET /audit-logs and GET /api/audit-logs with pagination and filters.
"""

import json
from datetime import datetime
from typing import Optional, List, Any
from fastapi import APIRouter, Depends, Query, HTTPException
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app import models
from app.database import SessionLocal
from app.auth import verify_token

router = APIRouter()

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_user(token: str = Depends(oauth2_scheme)):
    username = verify_token(token)
    if username is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired token"
        )
    return username


class AuditLogResponse(BaseModel):
    id: int
    user_id: Optional[str] = None
    action: str
    entity_type: Optional[str] = None
    entity_id: Optional[str] = None
    metadata: Optional[Any] = None
    ip_address: Optional[str] = None
    company_id: Optional[str] = None
    timestamp: Optional[datetime] = None

    class Config:
        from_attributes = True


class PaginatedAuditLogs(BaseModel):
    total: int
    page: int
    limit: int
    items: List[AuditLogResponse]


@router.get("/audit-logs", response_model=PaginatedAuditLogs)
@router.get("/api/audit-logs", response_model=PaginatedAuditLogs)
def get_audit_logs(
    page: int = Query(1, ge=1, description="Page number"),
    limit: int = Query(20, ge=1, le=100, description="Items per page"),
    action: Optional[str] = Query(None, description="Filter by action name"),
    user_id: Optional[str] = Query(None, description="Filter by user"),
    entity_type: Optional[str] = Query(None, description="Filter by entity type"),
    start_date: Optional[str] = Query(None, description="Start date ISO string"),
    end_date: Optional[str] = Query(None, description="End date ISO string"),
    db: Session = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    query = db.query(models.AuditLog)

    if action:
        query = query.filter(models.AuditLog.action == action)
    if user_id:
        query = query.filter(models.AuditLog.user_id.ilike(f"%{user_id}%"))
    if entity_type:
        query = query.filter(models.AuditLog.entity_type == entity_type)
    if start_date:
        try:
            start_dt = datetime.fromisoformat(start_date.replace("Z", "+00:00"))
            query = query.filter(models.AuditLog.timestamp >= start_dt)
        except Exception:
            pass
    if end_date:
        try:
            end_dt = datetime.fromisoformat(end_date.replace("Z", "+00:00"))
            query = query.filter(models.AuditLog.timestamp <= end_dt)
        except Exception:
            pass

    total = query.count()
    offset = (page - 1) * limit
    logs = (
        query.order_by(desc(models.AuditLog.id))
        .offset(offset)
        .limit(limit)
        .all()
    )

    items = []
    for l in logs:
        meta = None
        if l.metadata_json:
            try:
                meta = json.loads(l.metadata_json)
            except Exception:
                meta = {"raw": l.metadata_json}
        items.append(
            AuditLogResponse(
                id=l.id,
                user_id=l.user_id,
                action=l.action,
                entity_type=l.entity_type,
                entity_id=l.entity_id,
                metadata=meta,
                ip_address=l.ip_address,
                company_id=l.company_id,
                timestamp=l.timestamp,
            )
        )

    return PaginatedAuditLogs(
        total=total,
        page=page,
        limit=limit,
        items=items,
    )
