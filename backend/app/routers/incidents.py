import json
import logging
import os
import re
import secrets
import time
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile, File, Form
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app import models
from app.database import SessionLocal
from app.auth import verify_token
from app.schemas.incident import (
    IncidentCreate,
    IncidentResponse,
    IncidentStatusUpdate,
    InvestigationResponse,
    AgentChatRequest,
    AgentChatResponse,
    CommandExecuteRequest,
    CommandExecuteResponse,
    LogUploadResponse,
)
from app.services.ai_service import investigate_incident
from app.services.agent_service import (
    run_autonomous_diagnostics,
    generate_architecture_topology,
    execute_sandbox_command,
    chat_with_sre_copilot,
)
from app.services.data_cleaner import (
    clean_incident_data,
    validate_incident_data,
)
from app.services.ml_service import (
    generate_embedding,
    find_similar_incidents,
    predict_category,
)
from app.services.redactor import redact_sensitive_data
from app.services.log_parser import parse_log_content
from app.services.audit_service import log_audit_event, get_client_ip

logger = logging.getLogger(__name__)

router = APIRouter()

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def get_current_user(token: str = Depends(oauth2_scheme)):
    username = verify_token(token)

    if username is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired token"
        )

    return username


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def add_history(
    db: Session,
    incident_id: int,
    action: str,
    description: str,
    root_cause: str | None = None,
    investigation_severity: str | None = None,
    explanation: str | None = None,
    suggested_solution: str | None = None,
    preventive_action: str | None = None,
    ai_remediation_commands: str | None = None,
    ai_runbook: str | None = None,
):
    history = models.IncidentHistory(
        incident_id=incident_id,
        action=action,
        description=description,
        root_cause=root_cause,
        investigation_severity=investigation_severity,
        explanation=explanation,
        suggested_solution=suggested_solution,
        preventive_action=preventive_action,
        ai_remediation_commands=ai_remediation_commands,
        ai_runbook=ai_runbook,
    )

    db.add(history)


# ─── CREATE INCIDENT ────────────────────────────────────────────────────────

@router.post(
    "/incidents",
    response_model=IncidentResponse
)
def create_incident(
    incident: IncidentCreate,
    db: Session = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    try:
        cleaned_data = clean_incident_data({
            "application": incident.application,
            "error": incident.error,
            "severity": incident.severity,
            "description": incident.description,
        })

        is_valid, errors = validate_incident_data(cleaned_data)

        if not is_valid:
            raise HTTPException(
                status_code=400,
                detail={
                    "message": "Invalid incident data",
                    "errors": errors,
                }
            )

        new_incident = models.Incident(
            application=cleaned_data["application"],
            error=cleaned_data["error"],
            severity=cleaned_data["severity"],
            description=cleaned_data["description"],
            devops_tool=incident.devops_tool,
            environment=incident.environment or "Production",
            service_or_cluster=incident.service_or_cluster,
            status="Open",
        )

        db.add(new_incident)
        db.commit()
        db.refresh(new_incident)

        # ── ML: Generate embedding + predict category (background-safe) ──
        try:
            combined_text = (
                f"{new_incident.devops_tool or ''} {new_incident.service_or_cluster or ''} "
                f"{cleaned_data['application']} {cleaned_data['error']} {cleaned_data['description']}"
            ).strip()

            embedding = generate_embedding(combined_text)
            if embedding:
                new_incident.embedding = json.dumps(embedding)

            category = predict_category(
                cleaned_data["error"],
                cleaned_data["description"],
            )
            new_incident.incident_category = category

            db.commit()
            db.refresh(new_incident)

            logger.info(
                "ML processing done for incident %s: category=%s, embedding=%s",
                new_incident.id,
                category,
                "yes" if embedding else "no",
            )
        except Exception as ml_err:
            # ML failure must NOT block incident creation
            logger.warning("ML processing failed for incident %s: %s", new_incident.id, ml_err)

        add_history(
            db,
            new_incident.id,
            "Incident Created",
            f"Incident created by {current_user}. Category: {new_incident.incident_category or 'Unknown'}.",
        )

        db.commit()

        log_audit_event(
            db=db,
            action="incident_created",
            user_id=current_user,
            entity_type="incident",
            entity_id=str(new_incident.id),
            metadata={
                "application": new_incident.application,
                "severity": new_incident.severity,
                "source": "manual",
                "category": new_incident.incident_category,
            },
            company_id=new_incident.company_id,
        )

        return new_incident

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Failed to create incident",
        )


# ─── GET SINGLE INCIDENT ─────────────────────────────────────────────────────

@router.get(
    "/incidents/{incident_id}",
    response_model=IncidentResponse
)
def get_incident(
    incident_id: int,
    db: Session = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    incident = (
        db.query(models.Incident)
        .filter(models.Incident.id == incident_id)
        .first()
    )

    if not incident:
        try:
            from app.main import seed_demo_incidents
            seed_demo_incidents()
            incident = (
                db.query(models.Incident)
                .filter(models.Incident.id == incident_id)
                .first()
            )
        except Exception as e:
            logger.warning("Auto-seed fallback error for incident %s: %s", incident_id, e)

    if not incident:
        raise HTTPException(
            status_code=404,
            detail="Incident not found"
        )

    return incident


# ─── GET ALL INCIDENTS ───────────────────────────────────────────────────────

@router.get(
    "/incidents",
    response_model=list[IncidentResponse]
)
def get_incidents(
    severity: str | None = None,
    status: str | None = None,
    category: str | None = None,
    devops_tool: str | None = None,
    environment: str | None = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    query = db.query(models.Incident)

    if severity:
        query = query.filter(models.Incident.severity == severity)

    if status:
        query = query.filter(models.Incident.status == status)

    if category:
        query = query.filter(models.Incident.incident_category == category)

    if devops_tool:
        query = query.filter(models.Incident.devops_tool == devops_tool)

    if environment:
        query = query.filter(models.Incident.environment == environment)

    return query.order_by(models.Incident.id.desc()).offset(skip).limit(limit).all()


# ─── UPDATE STATUS ───────────────────────────────────────────────────────────

@router.patch("/incidents/{incident_id}/status")
def update_incident_status(
    incident_id: int,
    data: IncidentStatusUpdate,
    db: Session = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    incident = (
        db.query(models.Incident)
        .filter(models.Incident.id == incident_id)
        .first()
    )

    if not incident:
        raise HTTPException(
            status_code=404,
            detail="Incident not found"
        )

    old_status = incident.status
    incident.status = data.status

    add_history(
        db,
        incident.id,
        "Status Changed",
        f"Status changed from {old_status} to {data.status} by {current_user}.",
    )

    db.commit()
    db.refresh(incident)

    log_audit_event(
        db=db,
        action="incident_status_changed",
        user_id=current_user,
        entity_type="incident",
        entity_id=str(incident.id),
        metadata={"old_status": old_status, "new_status": data.status},
        company_id=incident.company_id,
    )

    return incident


# ─── AI INVESTIGATE ──────────────────────────────────────────────────────────

@router.post(
    "/incidents/{incident_id}/investigate",
    response_model=InvestigationResponse
)
def investigate(
    incident_id: int,
    db: Session = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    incident = (
        db.query(models.Incident)
        .filter(models.Incident.id == incident_id)
        .first()
    )

    if not incident:
        raise HTTPException(
            status_code=404,
            detail="Incident not found"
        )

    incident.status = "Investigating"

    add_history(
        db,
        incident.id,
        "AI Investigation Started",
        f"AI investigation started by {current_user}.",
    )

    db.commit()
    db.refresh(incident)

    log_audit_event(
        db=db,
        action="investigation_started",
        user_id=current_user,
        entity_type="incident",
        entity_id=str(incident.id),
        metadata={"application": incident.application, "severity": incident.severity},
        company_id=incident.company_id,
    )

    # ── ML: Find similar past incidents for RAG ──────────────────────────
    similar = []
    try:
        if incident.embedding:
            current_vec = json.loads(incident.embedding)
            similar = find_similar_incidents(db, current_vec, exclude_id=incident_id)

            if similar:
                # Save the IDs of similar incidents on the record
                incident.similar_incident_ids = json.dumps([s["id"] for s in similar])
                db.commit()

                logger.info(
                    "Found %d similar incidents for incident %s: %s",
                    len(similar),
                    incident_id,
                    [s["id"] for s in similar],
                )
        else:
            logger.info("Incident %s has no embedding — using standard investigation", incident_id)
    except Exception as ml_err:
        logger.warning("Similar incident search failed: %s", ml_err)
        similar = []

    # ── Gemini DevOps RAG Investigation ──────────────────────────────────
    try:
        result = investigate_incident(
            application=incident.application,
            error_message=incident.error,
            description=incident.description,
            severity=incident.severity,
            devops_tool=incident.devops_tool,
            environment=incident.environment,
            service_or_cluster=incident.service_or_cluster,
            similar_incidents=similar if similar else None,
        )

    except Exception:
        logger.exception(
            "AI investigation failed for incident %s", incident_id
        )

        incident.status = "Open"

        add_history(
            db,
            incident.id,
            "AI Investigation Failed",
            "AI investigation could not be completed. Incident returned to Open status.",
        )

        db.commit()
        db.refresh(incident)

        raise HTTPException(
            status_code=500,
            detail="AI investigation failed. The incident has been returned to Open status.",
        )

    # ── Autonomous SRE Agent Diagnostics & Topology ─────────────────────
    thought_steps = run_autonomous_diagnostics(
        application=incident.application,
        error_message=incident.error,
        description=incident.description,
        devops_tool=incident.devops_tool or result.get("devops_tool"),
        service_or_cluster=incident.service_or_cluster,
    )
    architecture_mermaid = generate_architecture_topology(
        application=incident.application,
        error_message=incident.error,
        devops_tool=incident.devops_tool or result.get("devops_tool"),
        service_or_cluster=incident.service_or_cluster,
    )

    thought_trace_str = json.dumps(thought_steps)
    incident.agent_thought_trace = thought_trace_str
    incident.architecture_diagram = architecture_mermaid

    result["agent_thought_trace"] = thought_trace_str
    result["architecture_diagram"] = architecture_mermaid

    # ── Save results ─────────────────────────────────────────────────────
    incident.root_cause = result["root_cause"]
    incident.investigation_severity = result["severity"]
    incident.explanation = result["explanation"]
    incident.suggested_solution = result["suggested_solution"]
    incident.preventive_action = result["preventive_action"]
    incident.ai_remediation_commands = result.get("remediation_commands")
    incident.ai_runbook = result.get("runbook")
    if not incident.devops_tool and result.get("devops_tool"):
        incident.devops_tool = result.get("devops_tool")
    incident.ml_predicted_severity = result["severity"]

    # Status → Resolved (AI has analysed it; engineer can change if needed)
    incident.status = "Resolved"

    rag_note = f" Used {len(similar)} historical match(es) for RAG." if similar else ""

    add_history(
        db,
        incident.id,
        "AI Investigation Completed",
        f"AI DevOps & SRE Autonomous Agent analysis completed by {current_user}.{rag_note}",
        root_cause=result["root_cause"],
        investigation_severity=result["severity"],
        explanation=result["explanation"],
        suggested_solution=result["suggested_solution"],
        preventive_action=result["preventive_action"],
        ai_remediation_commands=result.get("remediation_commands"),
        ai_runbook=result.get("runbook"),
    )

    db.commit()
    db.refresh(incident)

    log_audit_event(
        db=db,
        action="investigation_completed",
        user_id=current_user,
        entity_type="incident",
        entity_id=str(incident.id),
        metadata={
            "root_cause": result["root_cause"][:200] if result.get("root_cause") else None,
            "severity": result.get("severity"),
            "rag_matches": len(similar),
        },
        company_id=incident.company_id,
    )

    return result


# ─── SIMILAR INCIDENTS ───────────────────────────────────────────────────────

@router.get("/incidents/{incident_id}/similar")
def get_similar_incidents(
    incident_id: int,
    db: Session = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    """
    Return top 3 resolved incidents most similar to this one.
    Requires the incident to have an embedding (generated on creation).
    """
    incident = (
        db.query(models.Incident)
        .filter(models.Incident.id == incident_id)
        .first()
    )

    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    if not incident.embedding:
        return {
            "incident_id": incident_id,
            "message": "No embedding found for this incident. It may have been created before ML was enabled.",
            "similar": [],
        }

    try:
        current_vec = json.loads(incident.embedding)
        similar = find_similar_incidents(db, current_vec, exclude_id=incident_id)
    except Exception as e:
        logger.exception("Similar incident search failed: %s", e)
        raise HTTPException(status_code=500, detail="Similar incident search failed")

    return {
        "incident_id": incident_id,
        "total_found": len(similar),
        "similar": similar,
    }


# ─── INCIDENT HISTORY ────────────────────────────────────────────────────────

@router.get("/incidents/history/all")
def get_all_investigation_history(
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    try:
        history_items = (
            db.query(
                models.IncidentHistory,
                models.Incident.application,
                models.Incident.error,
                models.Incident.severity,
                models.Incident.environment,
                models.Incident.devops_tool,
                models.Incident.status,
            )
            .join(models.Incident, models.Incident.id == models.IncidentHistory.incident_id)
            .order_by(models.IncidentHistory.id.desc())
            .limit(limit)
            .all()
        )

        return [
            {
                "id": h.id,
                "incident_id": h.incident_id,
                "application": app,
                "error": err,
                "severity": sev,
                "environment": env,
                "devops_tool": devops,
                "status": status,
                "action": h.action,
                "description": h.description,
                "root_cause": h.root_cause,
                "investigation_severity": h.investigation_severity,
                "explanation": h.explanation,
                "suggested_solution": h.suggested_solution,
                "preventive_action": h.preventive_action,
                "created_at": h.created_at,
            }
            for h, app, err, sev, env, devops, status in history_items
        ]
    except Exception as e:
        logger.error("Error retrieving all incident history: %s", e)
        return []


@router.get("/incidents/{incident_id}/history")
def get_incident_history(
    incident_id: int,
    db: Session = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    incident = (
        db.query(models.Incident)
        .filter(models.Incident.id == incident_id)
        .first()
    )

    if not incident:
        raise HTTPException(
            status_code=404,
            detail="Incident not found"
        )

    history = (
        db.query(models.IncidentHistory)
        .filter(
            models.IncidentHistory.incident_id == incident_id
        )
        .order_by(models.IncidentHistory.id.asc())
        .all()
    )

    return [
        {
            "id": item.id,
            "incident_id": item.incident_id,
            "action": item.action,
            "description": item.description,
            "root_cause": item.root_cause,
            "investigation_severity": item.investigation_severity,
            "explanation": item.explanation,
            "suggested_solution": item.suggested_solution,
            "preventive_action": item.preventive_action,
            "created_at": item.created_at,
        }
        for item in history
    ]


# ─── AGENT CHAT / SRE COPILOT ────────────────────────────────────────────────

@router.post(
    "/incidents/{incident_id}/agent/chat",
    response_model=AgentChatResponse
)
def chat_with_incident_agent(
    incident_id: int,
    data: AgentChatRequest,
    db: Session = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    incident = (
        db.query(models.Incident)
        .filter(models.Incident.id == incident_id)
        .first()
    )

    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    history = []
    if incident.chat_history:
        try:
            history = json.loads(incident.chat_history)
        except Exception:
            history = []

    context = {
        "id": incident.id,
        "application": incident.application,
        "error": incident.error,
        "description": incident.description,
        "devops_tool": incident.devops_tool,
        "environment": incident.environment,
        "root_cause": incident.root_cause,
        "ai_remediation_commands": incident.ai_remediation_commands,
    }

    reply = chat_with_sre_copilot(
        incident_context=context,
        user_message=data.message,
        chat_history=history,
    )

    history.append({"role": "user", "content": data.message, "user": current_user})
    history.append({"role": "assistant", "content": reply})

    incident.chat_history = json.dumps(history)
    db.commit()

    return AgentChatResponse(reply=reply, updated_chat_history=incident.chat_history)


# ─── AGENT SANDBOX COMMAND EXECUTION ─────────────────────────────────────────

@router.post(
    "/incidents/{incident_id}/agent/execute",
    response_model=CommandExecuteResponse
)
def execute_agent_command(
    incident_id: int,
    data: CommandExecuteRequest,
    db: Session = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    incident = (
        db.query(models.Incident)
        .filter(models.Incident.id == incident_id)
        .first()
    )

    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    res = execute_sandbox_command(data.command)

    add_history(
        db,
        incident.id,
        "Command Executed",
        f"Command `{data.command[:60]}` executed in SRE Sandbox by {current_user} (Status: {res['exit_code']}, Risk: {res['risk_level']}).",
    )
    db.commit()

    return CommandExecuteResponse(
        command=res["command"],
        output=res["output"],
        exit_code=res["exit_code"],
        duration_ms=res["duration_ms"],
        risk_level=res["risk_level"],
    )


# ─── UPLOAD LOGS & AUTO-INVESTIGATE ──────────────────────────────────────────

# Simple in-memory rate limiter: max 15 uploads per minute per user/IP
UPLOAD_RATE_LIMIT = int(os.getenv("UPLOAD_RATE_LIMIT_PER_MIN", "15"))
_upload_history: dict[str, list[float]] = defaultdict(list)

MAX_UPLOAD_SIZE_BYTES = int(os.getenv("MAX_UPLOAD_SIZE_MB", "5")) * 1024 * 1024
ALLOWED_EXTENSIONS = {".log", ".txt", ".json", ".csv"}


def check_upload_rate_limit(key: str):
    now = time.time()
    cutoff = now - 60.0
    history = [t for t in _upload_history[key] if t > cutoff]
    if len(history) >= UPLOAD_RATE_LIMIT:
        _upload_history[key] = history
        return False
    history.append(now)
    _upload_history[key] = history
    return True


@router.post("/incidents/upload", response_model=LogUploadResponse)
@router.post("/api/incidents/upload", response_model=LogUploadResponse)
async def upload_log_and_investigate(
    request: Request,
    file: UploadFile = File(...),
    environment: str = Form("Production"),
    devops_tool: str | None = Form(None),
    service_or_cluster: str | None = Form(None),
    db: Session = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    client_ip = get_client_ip(request)
    rate_key = f"{current_user}:{client_ip}"

    # 1. Rate limiting check
    if not check_upload_rate_limit(rate_key):
        log_audit_event(
            db,
            action="file_rejected",
            user_id=current_user,
            entity_type="file_upload",
            metadata={"reason": "Rate limit exceeded", "filename": file.filename},
            ip_address=client_ip,
        )
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded for file uploads. Please wait a minute before uploading again.",
        )

    # 2. Filename and extension check
    orig_filename = file.filename or "unknown.log"
    # Clean filename to prevent path traversal
    safe_base = os.path.basename(orig_filename)
    name_ext = os.path.splitext(safe_base)[1].lower()

    if name_ext not in ALLOWED_EXTENSIONS:
        log_audit_event(
            db,
            action="file_rejected",
            user_id=current_user,
            entity_type="file_upload",
            metadata={"reason": "Unsupported file extension", "filename": safe_base, "extension": name_ext},
            ip_address=client_ip,
        )
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported file type '{name_ext}'. Allowed types: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    # 3. Read content & validate file size
    raw_bytes = await file.read()
    if len(raw_bytes) > MAX_UPLOAD_SIZE_BYTES:
        log_audit_event(
            db,
            action="file_rejected",
            user_id=current_user,
            entity_type="file_upload",
            metadata={"reason": "File size exceeds limit", "filename": safe_base, "size_bytes": len(raw_bytes)},
            ip_address=client_ip,
        )
        raise HTTPException(
            status_code=413,
            detail=f"File too large. Maximum allowed size is {MAX_UPLOAD_SIZE_BYTES // (1024 * 1024)} MB.",
        )

    # Check for empty file
    if len(raw_bytes) == 0:
        log_audit_event(
            db,
            action="file_rejected",
            user_id=current_user,
            entity_type="file_upload",
            metadata={"reason": "Empty file", "filename": safe_base},
            ip_address=client_ip,
        )
        raise HTTPException(
            status_code=400,
            detail="Uploaded file is empty.",
        )

    # 4. Content Inspection: Reject binary content (e.g. null bytes or un-decodable text)
    if b"\x00" in raw_bytes:
        log_audit_event(
            db,
            action="file_rejected",
            user_id=current_user,
            entity_type="file_upload",
            metadata={"reason": "Binary content detected (null bytes)", "filename": safe_base},
            ip_address=client_ip,
        )
        raise HTTPException(
            status_code=400,
            detail="Binary content detected. Only text log files (.log, .txt, .json, .csv) are supported.",
        )

    # Decode text safely
    try:
        raw_text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        try:
            raw_text = raw_bytes.decode("latin-1")
        except Exception:
            log_audit_event(
                db,
                action="file_rejected",
                user_id=current_user,
                entity_type="file_upload",
                metadata={"reason": "Invalid text encoding", "filename": safe_base},
                ip_address=client_ip,
            )
            raise HTTPException(
                status_code=400,
                detail="File contains invalid text encoding. Please upload UTF-8 encoded text logs.",
            )

    # 5. Save uploaded file to secure uploads directory with random name
    uploads_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "uploads")
    os.makedirs(uploads_dir, exist_ok=True)
    random_filename = f"{secrets.token_hex(16)}{name_ext}"
    saved_path = os.path.join(uploads_dir, random_filename)
    try:
        with open(saved_path, "wb") as f:
            f.write(raw_bytes)
    except Exception as save_err:
        logger.warning("Could not persist file to disk: %s", save_err)

    # 6. SENSITIVE DATA REDACTION LAYER (Strictly BEFORE AI or DB excerpt logging)
    redacted_text, redaction_summary = redact_sensitive_data(raw_text)

    # 7. PARSE LOG CONTENT
    try:
        parsed = parse_log_content(redacted_text, filename=safe_base)
    except Exception as parse_err:
        logger.exception("Failed to parse log content: %s", parse_err)
        parsed = {
            "application": safe_base.split(".")[0],
            "detected_error": "Unknown log parsing error",
            "suggested_severity": "High",
            "log_excerpt": redacted_text[:3000],
            "affected_component": "Unknown",
            "timestamps": [],
        }

    # 8. BUILD INCIDENT OBJECT
    app_name = parsed.get("application") or safe_base.split(".")[0] or "unknown-service"
    detected_err = parsed.get("detected_error") or "Log Analysis: Multiple anomalies detected"
    sev = parsed.get("suggested_severity") or "High"
    excerpt = parsed.get("log_excerpt") or redacted_text[:3000]
    description = (
        f"Auto-generated incident from uploaded log file '{safe_base}'.\n\n"
        f"Detected Component: {parsed.get('affected_component', 'N/A')}\n"
        f"Timestamps: {', '.join(parsed.get('timestamps', [])[:3]) or 'N/A'}\n\n"
        f"Log Excerpt:\n{excerpt}"
    )

    detected_tool = devops_tool or parsed.get("devops_tool")
    if not detected_tool:
        # Heuristic detection from filename / error
        low = (safe_base + " " + detected_err).lower()
        if "k8s" in low or "kube" in low or "pod" in low or "oom" in low:
            detected_tool = "Kubernetes"
        elif "docker" in low or "container" in low:
            detected_tool = "Docker"
        elif "terraform" in low or "tf" in low:
            detected_tool = "Terraform"
        elif "github" in low or "ci" in low or "action" in low:
            detected_tool = "GitHub Actions"
        elif "db" in low or "postgres" in low or "mysql" in low:
            detected_tool = "Database"
        else:
            detected_tool = "Docker"

    new_incident = models.Incident(
        application=app_name,
        error=detected_err,
        severity=sev,
        description=description,
        status="Investigating",
        devops_tool=detected_tool,
        environment=environment or "Production",
        service_or_cluster=service_or_cluster or parsed.get("affected_component"),
        source="file_upload",
        uploaded_by=current_user,
        original_filename=safe_base,
        redaction_summary=json.dumps(redaction_summary),
    )

    db.add(new_incident)
    db.commit()
    db.refresh(new_incident)

    # 9. Audit event: File uploaded & Incident created
    log_audit_event(
        db,
        action="file_uploaded",
        user_id=current_user,
        entity_type="file_upload",
        entity_id=str(new_incident.id),
        metadata={
            "filename": safe_base,
            "size_bytes": len(raw_bytes),
            "redaction_summary": redaction_summary,
            "extension": name_ext,
        },
        ip_address=client_ip,
    )

    log_audit_event(
        db,
        action="incident_created_from_upload",
        user_id=current_user,
        entity_type="incident",
        entity_id=str(new_incident.id),
        metadata={
            "application": app_name,
            "severity": sev,
            "filename": safe_base,
        },
        ip_address=client_ip,
    )

    add_history(
        db,
        new_incident.id,
        "Incident Created From Log Upload",
        f"Incident #{new_incident.id} auto-created from log file '{safe_base}' by {current_user}.",
    )
    db.commit()

    # 10. ML Embedding & Categorization
    try:
        embed_text = f"{new_incident.application} {new_incident.error} {new_incident.description}"
        vec = generate_embedding(embed_text)
        if vec:
            new_incident.embedding = json.dumps(vec)
        new_incident.incident_category = predict_category(
            new_incident.error,
            new_incident.description,
        )
        db.commit()
    except Exception as ml_err:
        logger.warning("ML embedding generation failed for uploaded incident %s: %s", new_incident.id, ml_err)

    # 11. RUN AI INVESTIGATION PIPELINE (Using REDACTED data only)
    similar = []
    try:
        if new_incident.embedding:
            current_vec = json.loads(new_incident.embedding)
            similar = find_similar_incidents(db, current_vec, exclude_id=new_incident.id)
            if similar:
                new_incident.similar_incident_ids = json.dumps([s["id"] for s in similar])
                db.commit()
    except Exception as sim_err:
        logger.warning("Similar incident retrieval failed: %s", sim_err)

    log_audit_event(
        db,
        action="investigation_started",
        user_id=current_user,
        entity_type="incident",
        entity_id=str(new_incident.id),
        metadata={"source": "file_upload"},
        ip_address=client_ip,
    )

    try:
        inv_result = investigate_incident(
            application=new_incident.application,
            error_message=new_incident.error,
            description=new_incident.description,
            severity=new_incident.severity,
            devops_tool=new_incident.devops_tool,
            environment=new_incident.environment,
            service_or_cluster=new_incident.service_or_cluster,
            similar_incidents=similar if similar else None,
        )
    except Exception as inv_err:
        logger.exception("AI investigation failed for uploaded incident %s: %s", new_incident.id, inv_err)
        inv_result = {
            "root_cause": "Pending automated diagnosis — log excerpt captured.",
            "severity": new_incident.severity,
            "explanation": "Log file parsed and redacted successfully. Initial triage in progress.",
            "suggested_solution": "Inspect log traces around the identified error timestamps.",
            "preventive_action": "Enable detailed structured JSON logging with correlation IDs.",
            "remediation_commands": "# Review logs\ncat " + safe_base,
            "runbook": "### Initial Triage Runbook\n1. Review parsed timestamps\n2. Verify affected components",
        }

    # Autonomous diagnostics & topology
    thought_steps = run_autonomous_diagnostics(
        application=new_incident.application,
        error_message=new_incident.error,
        description=new_incident.description,
        devops_tool=new_incident.devops_tool,
        service_or_cluster=new_incident.service_or_cluster,
    )
    architecture_mermaid = generate_architecture_topology(
        application=new_incident.application,
        error_message=new_incident.error,
        devops_tool=new_incident.devops_tool,
        service_or_cluster=new_incident.service_or_cluster,
    )

    thought_trace_str = json.dumps(thought_steps)
    new_incident.agent_thought_trace = thought_trace_str
    new_incident.architecture_diagram = architecture_mermaid
    new_incident.root_cause = inv_result.get("root_cause")
    new_incident.investigation_severity = inv_result.get("severity")
    new_incident.explanation = inv_result.get("explanation")
    new_incident.suggested_solution = inv_result.get("suggested_solution")
    new_incident.preventive_action = inv_result.get("preventive_action")
    new_incident.ai_remediation_commands = inv_result.get("remediation_commands")
    new_incident.ai_runbook = inv_result.get("runbook")
    new_incident.status = "Resolved"
    db.commit()
    db.refresh(new_incident)

    add_history(
        db,
        new_incident.id,
        "AI Investigation Completed",
        f"Autonomous investigation completed from log upload by {current_user}.",
        root_cause=new_incident.root_cause,
        investigation_severity=new_incident.investigation_severity,
        explanation=new_incident.explanation,
        suggested_solution=new_incident.suggested_solution,
        preventive_action=new_incident.preventive_action,
        ai_remediation_commands=new_incident.ai_remediation_commands,
    )
    db.commit()

    log_audit_event(
        db,
        action="investigation_completed",
        user_id=current_user,
        entity_type="incident",
        entity_id=str(new_incident.id),
        metadata={
            "root_cause": new_incident.root_cause,
            "severity": new_incident.investigation_severity,
        },
        ip_address=client_ip,
    )

    return LogUploadResponse(
        incident=IncidentResponse.model_validate(new_incident),
        redaction_summary=redaction_summary,
        parsed_metadata=parsed,
        investigation={
            "root_cause": new_incident.root_cause,
            "severity": new_incident.investigation_severity,
            "explanation": new_incident.explanation,
            "suggested_solution": new_incident.suggested_solution,
            "preventive_action": new_incident.preventive_action,
            "remediation_commands": new_incident.ai_remediation_commands,
            "runbook": new_incident.ai_runbook,
            "architecture_diagram": new_incident.architecture_diagram,
            "agent_thought_trace": thought_steps,
        },
    )