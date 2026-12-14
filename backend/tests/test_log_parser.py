"""
Unit tests for the Log Parser Module.
Verifies parsing of:
- Plain text / .log files (timestamps, log levels, service extraction, stack traces)
- JSON and NDJSON structured logs
- CSV tabular logs
- Malformed and edge-case inputs
"""

import pytest
from app.services.log_parser import (
    parse_log_content,
    PlainTextLogParser,
    JsonLogParser,
    CsvLogParser,
)


def test_plain_text_parser():
    sample_log = """
2026-10-14 14:22:01.102 [payment-gateway-service] INFO Starting transaction handler
2026-10-14 14:22:05.894 [payment-gateway-service] ERROR ConnectionTimeoutError: Database pool exhausted
Traceback (most recent call last):
  File "/app/db.py", line 42, in get_connection
    raise ConnectionTimeoutError("Database pool exhausted after 30s")
ConnectionTimeoutError: Database pool exhausted
2026-10-14 14:22:06.001 [payment-gateway-service] FATAL Terminating worker pod
"""
    parser = PlainTextLogParser()
    result = parser.parse(sample_log, filename="payment-gateway.log")

    assert result["application"] == "payment-gateway-service"
    assert "Database pool exhausted" in result["detected_error"]
    assert result["suggested_severity"] in ("Critical", "High")
    assert len(result["timestamps"]) >= 2
    assert "Traceback" in result["log_excerpt"]


def test_json_parser_single_object():
    json_log = """
{
    "timestamp": "2026-10-14T10:15:30Z",
    "level": "error",
    "service": "auth-service",
    "message": "RedisClusterDown: MOVED 12182 10.0.4.12:6379",
    "stack": "Error: Redis cluster node unresponsive\\n    at Redis.sendCommand"
}
"""
    parser = JsonLogParser()
    result = parser.parse(json_log, filename="auth.json")

    assert result["application"] == "auth-service"
    assert "RedisClusterDown" in result["detected_error"]
    assert result["suggested_severity"] == "High"
    assert "2026-10-14T10:15:30Z" in result["timestamps"]


def test_ndjson_parser():
    ndjson_log = """
{"time": "2026-10-14T11:00:00Z", "level": "info", "app": "order-api", "msg": "Order placed #109"}
{"time": "2026-10-14T11:00:05Z", "level": "fatal", "app": "order-api", "msg": "Out of memory: Killed process 412 (order-api)"}
"""
    result = parse_log_content(ndjson_log, filename="orders.ndjson")
    assert result["application"] == "order-api"
    assert "Out of memory" in result["detected_error"]
    assert result["suggested_severity"] == "Critical"


def test_csv_parser():
    csv_log = """timestamp,level,service,message
2026-10-14 09:00:01,INFO,ingress-nginx,GET /api/v1/health 200
2026-10-14 09:00:15,ERROR,ingress-nginx,502 Bad Gateway: Upstream SSL handshake failed
2026-10-14 09:00:18,WARN,ingress-nginx,Upstream pool degraded
"""
    parser = CsvLogParser()
    result = parser.parse(csv_log, filename="nginx_access.csv")

    assert result["application"] == "ingress-nginx"
    assert "502 Bad Gateway" in result["detected_error"]
    assert result["suggested_severity"] == "High"
    assert len(result["timestamps"]) >= 2


def test_malformed_json_fallback():
    malformed_json = '{"level": "ERROR", "msg": "Broken JSON without end brace'
    # Should gracefully parse or fallback without throwing uncaught exceptions
    result = parse_log_content(malformed_json, filename="broken.json")
    assert result is not None
    assert "log_excerpt" in result
    assert result["suggested_severity"] in ("Low", "Medium", "High", "Critical")


def test_empty_content():
    result = parse_log_content("", filename="empty.log")
    assert result is not None
    assert result["log_excerpt"] == ""
