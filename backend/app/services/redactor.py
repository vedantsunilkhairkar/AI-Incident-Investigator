"""
Sensitive Data Redactor
Detects and redacts sensitive information (passwords, tokens, database URIs,
private keys, AWS keys, emails, IP addresses, secret key-value pairs)
strictly BEFORE log data is processed by the AI or saved in investigation contexts.
"""

import re
from typing import Tuple, Dict, Any

# Pre-compiled regex patterns for secret detection
PATTERNS = {
    # Private Keys (RSA, OpenSSH, EC, PGP, Generic)
    "private_key": re.compile(
        r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY(?: BLOCK)?-----[\s\S]*?-----END (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY(?: BLOCK)?-----",
        re.MULTILINE
    ),

    # Database URIs with credentials (e.g., postgresql://user:pass@host:5432/db)
    "database_uri": re.compile(
        r"(?:postgres|postgresql|mysql|mongodb(?:\+srv)?|redis|amqp|oracle|mssql|cassandra)://[^\s:@/]+:[^\s@/]+@[^\s/]+(?:/[^\s\"',]*)?",
        re.IGNORECASE
    ),

    # AWS Access Key ID (AKIA..., ASIA...)
    "aws_access_key": re.compile(
        r"\b(?:AKIA|ASIA|ABIA|ACCA)[0-9A-Z]{16}\b"
    ),

    # AWS Secret Key (standard 40 char base64-like in key=value or adjacent context)
    "aws_secret_key": re.compile(
        r"(?i)(?:aws_secret_access_key|aws_secret_key|secret_key|secretAccessKey)\s*[:=]\s*['\"]?([A-Za-z0-9/+=]{40})['\"]?"
    ),

    # JWT / Bearer Tokens (eyJ...)
    "jwt_token": re.compile(
        r"\beyJ[A-Za-z0-9-_=]+\.[A-Za-z0-9-_=]+\.[A-Za-z0-9-_.+/=]+\b"
    ),

    # Generic Bearer Header token
    "bearer_token": re.compile(
        r"(?i)\bBearer\s+([A-Za-z0-9\-_.~+/=]{16,})\b"
    ),

    # Known Service API Keys & Tokens (GitHub, OpenAI, Gemini/Google, Slack, Stripe)
    "api_key": re.compile(
        r"\b(?:gh[pousr]_[A-Za-z0-9_]{36,255}|sk-[A-Za-z0-9]{20,60}|AIzaSy[A-Za-z0-9-_]{33}|xox[baprs]-[A-Za-z0-9-]{10,72}|rk_live_[A-Za-z0-9]{24,34}|sk_live_[A-Za-z0-9]{24,34})\b"
    ),

    # Explicit password assignments (key=value, key: "value", json "password": "...")
    "password": re.compile(
        r"(?i)(?:password|passwd|pwd|passphrase|user_password|db_password)\s*[:=]\s*['\"]?([^\s'\",;\\]+)['\"]?"
    ),

    # Explicit secret/token key=value assignments
    "secret_assignment": re.compile(
        r"(?i)(?:secret|api_key|apikey|client_secret|access_token|auth_token|refresh_token|private_token)\s*[:=]\s*['\"]?([^\s'\",;\\]+)['\"]?"
    ),

    # Email Addresses
    "email": re.compile(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,7}\b"
    ),

    # IPv4 Addresses (excludes standard 0.0.0.0 and 127.0.0.1 if needed, but best to mask real IPs)
    "ipv4": re.compile(
        r"\b(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\b"
    ),

    # IPv6 Addresses
    "ipv6": re.compile(
        r"\b(?:[0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}\b"
    ),
}


def redact_sensitive_data(text: str) -> Tuple[str, Dict[str, int]]:
    """
    Scans input text for sensitive patterns and replaces them with labelled placeholders.
    Returns:
        - redacted_text: Sanitized text safe for AI processing and logging.
        - summary: Dictionary containing counts of each detected secret type (never the secret values).
    """
    if not text or not isinstance(text, str):
        return text or "", {}

    redacted = text
    summary: Dict[str, int] = {}

    def record_count(key: str, count: int):
        if count > 0:
            summary[key] = summary.get(key, 0) + count

    # 1. Redact Private Keys first (multi-line)
    matches = len(PATTERNS["private_key"].findall(redacted))
    if matches:
        redacted = PATTERNS["private_key"].sub("[REDACTED_PRIVATE_KEY]", redacted)
        record_count("private_keys", matches)

    # 2. Redact Database URIs with credentials
    db_matches = len(PATTERNS["database_uri"].findall(redacted))
    if db_matches:
        redacted = PATTERNS["database_uri"].sub("[REDACTED_DATABASE_URL]", redacted)
        record_count("database_urls", db_matches)

    # 3. Redact AWS Secret Keys (pattern with capture group)
    aws_secret_matches = len(PATTERNS["aws_secret_key"].findall(redacted))
    if aws_secret_matches:
        redacted = re.sub(
            r"(?i)(aws_secret_access_key|aws_secret_key|secret_key|secretAccessKey)(\s*[:=]\s*)['\"]?[A-Za-z0-9/+=]{40}['\"]?",
            r"\1\2[REDACTED_AWS_SECRET]",
            redacted
        )
        record_count("aws_secrets", aws_secret_matches)

    # 4. Redact AWS Access Key IDs
    aws_access_matches = len(PATTERNS["aws_access_key"].findall(redacted))
    if aws_access_matches:
        redacted = PATTERNS["aws_access_key"].sub("[REDACTED_AWS_ACCESS_KEY]", redacted)
        record_count("aws_keys", aws_access_matches)

    # 5. Redact JWT Tokens
    jwt_matches = len(PATTERNS["jwt_token"].findall(redacted))
    if jwt_matches:
        redacted = PATTERNS["jwt_token"].sub("[REDACTED_JWT_TOKEN]", redacted)
        record_count("jwt_tokens", jwt_matches)

    # 6. Redact Bearer Tokens
    def _sub_bearer(match):
        return "Bearer [REDACTED_BEARER_TOKEN]"
    bearer_matches = len(PATTERNS["bearer_token"].findall(redacted))
    if bearer_matches:
        redacted = PATTERNS["bearer_token"].sub(_sub_bearer, redacted)
        record_count("bearer_tokens", bearer_matches)

    # 7. Redact Known Service API Keys
    api_key_matches = len(PATTERNS["api_key"].findall(redacted))
    if api_key_matches:
        redacted = PATTERNS["api_key"].sub("[REDACTED_API_KEY]", redacted)
        record_count("api_keys", api_key_matches)

    # 8. Redact Passwords (key=value / key: value)
    pass_matches = len(PATTERNS["password"].findall(redacted))
    if pass_matches:
        redacted = re.sub(
            r"(?i)(password|passwd|pwd|passphrase|user_password|db_password)(\s*[:=]\s*)['\"]?[^\s'\",;\\]+['\"]?",
            r"\1\2[REDACTED_PASSWORD]",
            redacted
        )
        record_count("passwords", pass_matches)

    # 9. Redact Secret / Token assignments
    secret_matches = len(PATTERNS["secret_assignment"].findall(redacted))
    if secret_matches:
        redacted = re.sub(
            r"(?i)(secret|api_key|apikey|client_secret|access_token|auth_token|refresh_token|private_token)(\s*[:=]\s*)['\"]?[^\s'\",;\\]+['\"]?",
            r"\1\2[REDACTED_SECRET]",
            redacted
        )
        record_count("secrets", secret_matches)

    # 10. Redact Emails
    email_matches = len(PATTERNS["email"].findall(redacted))
    if email_matches:
        redacted = PATTERNS["email"].sub("[REDACTED_EMAIL]", redacted)
        record_count("emails", email_matches)

    # 11. Redact IPv4 Addresses
    # Only mask non-loopback / non-unspecified or all IPv4
    ipv4_matches = len(PATTERNS["ipv4"].findall(redacted))
    if ipv4_matches:
        redacted = PATTERNS["ipv4"].sub("[REDACTED_IP]", redacted)
        record_count("ip_addresses", ipv4_matches)

    # 12. Redact IPv6 Addresses
    ipv6_matches = len(PATTERNS["ipv6"].findall(redacted))
    if ipv6_matches:
        redacted = PATTERNS["ipv6"].sub("[REDACTED_IPV6]", redacted)
        record_count("ip_addresses", summary.get("ip_addresses", 0) + ipv6_matches)

    return redacted, summary
