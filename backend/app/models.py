from sqlalchemy import Column, Integer, String, Text, DateTime, Float
from datetime import datetime

from .database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)
    role = Column(String, default="user", nullable=False)
    auth_provider = Column(String, default="local", nullable=False) # 'local' or 'google'
    avatar_url = Column(String, nullable=True)
    company_id = Column(String, nullable=True, index=True) # Future-proofing for tenant isolation
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class Incident(Base):
    __tablename__ = "incidents"

    id = Column(Integer, primary_key=True, index=True)
    application = Column(String, index=True)
    error = Column(Text)
    severity = Column(String, index=True)
    description = Column(Text)
    status = Column(String, index=True)

    root_cause = Column(Text, nullable=True)
    investigation_severity = Column(String, nullable=True)
    explanation = Column(Text, nullable=True)
    suggested_solution = Column(Text, nullable=True)
    preventive_action = Column(Text, nullable=True)

    # DevOps & Infrastructure fields
    devops_tool = Column(String, index=True, nullable=True)          # e.g. Kubernetes, Docker, AWS, Terraform, CI/CD, NGINX
    environment = Column(String, index=True, nullable=True)          # Production, Staging, Development
    service_or_cluster = Column(String, nullable=True)               # e.g. k8s-prod-us-east-1 / payment-service
    ai_remediation_commands = Column(Text, nullable=True)            # Exact CLI commands (kubectl, terraform, docker, etc.)
    ai_runbook = Column(Text, nullable=True)                         # SRE post-mortem runbook & rollback checklist

    # Upload & provenance fields
    source = Column(String, default="manual", nullable=True)         # "manual", "file_upload", "api"
    uploaded_by = Column(String, nullable=True, index=True)          # Username/user who uploaded log
    original_filename = Column(String, nullable=True)                # Original name of uploaded log file
    redaction_summary = Column(Text, nullable=True)                  # JSON string of redaction statistics

    # Tenant future-proofing
    company_id = Column(String, nullable=True, index=True)

    # ML fields
    embedding = Column(Text, nullable=True)           # JSON-serialized vector
    ml_predicted_severity = Column(String, nullable=True)  # ML severity prediction
    incident_category = Column(String, nullable=True) # e.g. Database, Auth, Network
    similar_incident_ids = Column(Text, nullable=True) # JSON list [3, 7, 12]

    # Agentic & Generative AI fields
    agent_thought_trace = Column(Text, nullable=True) # JSON serialized multi-step ReAct thought steps
    architecture_diagram = Column(Text, nullable=True) # Mermaid topology diagram
    chat_history = Column(Text, nullable=True)         # JSON conversation history with SRE Copilot
    created_at = Column(DateTime, default=datetime.utcnow, nullable=True)


class IncidentHistory(Base):
    __tablename__ = "incident_history"

    id = Column(Integer, primary_key=True, index=True)
    incident_id = Column(Integer, index=True)

    action = Column(String, nullable=False)

    description = Column(Text, nullable=True)

    root_cause = Column(Text, nullable=True)
    investigation_severity = Column(String, nullable=True)
    explanation = Column(Text, nullable=True)
    suggested_solution = Column(Text, nullable=True)
    preventive_action = Column(Text, nullable=True)
    ai_remediation_commands = Column(Text, nullable=True)
    ai_runbook = Column(Text, nullable=True)
    agent_thought_trace = Column(Text, nullable=True)
    architecture_diagram = Column(Text, nullable=True)

    created_at = Column(
        DateTime,
        default=datetime.utcnow,
        nullable=False
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String, nullable=True, index=True)             # Username or user identifier
    action = Column(String, nullable=False, index=True)             # e.g., "file_uploaded", "file_rejected", "incident_created"
    entity_type = Column(String, nullable=True, index=True)         # e.g., "incident", "file", "auth"
    entity_id = Column(String, nullable=True, index=True)           # e.g., incident id or filename
    metadata_json = Column(Text, nullable=True)                     # Serialized JSON object with event context
    ip_address = Column(String, nullable=True)                      # Client IP address
    company_id = Column(String, nullable=True, index=True)          # Future-proofing for multi-tenancy
    timestamp = Column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
        index=True
    )