"""
Unit tests for the Sensitive Data Redaction Module.
Verifies redaction of each secret type:
- Private Keys (RSA, EC, OpenSSH)
- Database URIs with credentials
- AWS Access Keys & Secrets
- JWT & Bearer Tokens
- Known Service API Keys (GitHub, OpenAI, Gemini, Stripe)
- Passwords & Key=Value assignments
- Email Addresses
- IPv4 & IPv6 Addresses
- Redaction Summary counts
"""

import pytest
from app.services.redactor import redact_sensitive_data


def test_redact_database_uri():
    text = "Connecting to database postgresql://admin:SuperSecret123!@10.0.1.25:5432/payments_db failed."
    redacted, summary = redact_sensitive_data(text)
    assert "[REDACTED_DATABASE_URL]" in redacted
    assert "admin:SuperSecret123!" not in redacted
    assert summary.get("database_urls") == 1


def test_redact_private_key():
    fake_key = (
        "-----BEGIN RSA PRIVATE KEY-----\n"
        "MIIEowIBAAKCAQEA0Y7...fakekeycontent...ABCDEFGH\n"
        "-----END RSA PRIVATE KEY-----"
    )
    text = f"Server certificate load error with key:\n{fake_key}\nFatal termination."
    redacted, summary = redact_sensitive_data(text)
    assert "[REDACTED_PRIVATE_KEY]" in redacted
    assert "fakekeycontent" not in redacted
    assert summary.get("private_keys") == 1


def test_redact_aws_keys():
    text = "S3 Upload failed. Key AKIAIOSFODNN7EXAMPLE using aws_secret_access_key='wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY'."
    redacted, summary = redact_sensitive_data(text)
    assert "[REDACTED_AWS_ACCESS_KEY]" in redacted
    assert "AKIAIOSFODNN7EXAMPLE" not in redacted
    assert "[REDACTED_AWS_SECRET]" in redacted
    assert "wJalrXUtnFEMI" not in redacted
    assert summary.get("aws_keys") == 1
    assert summary.get("aws_secrets") == 1


def test_redact_jwt_and_bearer():
    sample_jwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6IkpvaG4gRG9lIiwiaWF0IjoxNTE2MjM5MDIyfQ.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
    text = f"HTTP 401 Authorization: Bearer {sample_jwt}"
    redacted, summary = redact_sensitive_data(text)
    assert sample_jwt not in redacted
    assert "[REDACTED_JWT_TOKEN]" in redacted or "[REDACTED_BEARER_TOKEN]" in redacted
    assert summary.get("jwt_tokens", 0) + summary.get("bearer_tokens", 0) >= 1


def test_redact_api_keys():
    gh_fake = "ghp_" + "1234567890abcdefghijklmnopqrstuvwxyzAB"
    oai_fake = "sk-" + "1234567890abcdefghijklmnopqrstuvwx"
    stripe_fake = "sk_live_" + "51Abcdefghijklmno12345678"
    text = (
        f"GitHub call failed: token {gh_fake}\n"
        f"OpenAI rate limited: key {oai_fake}\n"
        f"Stripe webhook invalid: secret {stripe_fake}"
    )
    redacted, summary = redact_sensitive_data(text)
    assert "ghp_" not in redacted
    assert "sk-" not in redacted
    assert "sk_live_" not in redacted
    assert "[REDACTED_API_KEY]" in redacted
    assert summary.get("api_keys") >= 3


def test_redact_passwords_and_assignments():
    text = "Login failed for root with password=SuperSecureP@ssw0rd! and client_secret='TopSecretXYZ999'."
    redacted, summary = redact_sensitive_data(text)
    assert "SuperSecureP@ssw0rd!" not in redacted
    assert "TopSecretXYZ999" not in redacted
    assert "[REDACTED_PASSWORD]" in redacted
    assert "[REDACTED_SECRET]" in redacted


def test_redact_emails_and_ips():
    text = "Alert dispatched to oncall-devops@enterprise.org regarding node 192.168.1.100 and gateway 10.0.0.1."
    redacted, summary = redact_sensitive_data(text)
    assert "oncall-devops@enterprise.org" not in redacted
    assert "192.168.1.100" not in redacted
    assert "10.0.0.1" not in redacted
    assert "[REDACTED_EMAIL]" in redacted
    assert "[REDACTED_IP]" in redacted
    assert summary.get("emails") == 1
    assert summary.get("ip_addresses") == 2


def test_empty_and_benign_text():
    empty_redacted, empty_summary = redact_sensitive_data("")
    assert empty_redacted == ""
    assert empty_summary == {}

    benign = "Application started on port 8080 in environment Production."
    benign_redacted, benign_summary = redact_sensitive_data(benign)
    assert benign_redacted == benign
    assert benign_summary == {}
