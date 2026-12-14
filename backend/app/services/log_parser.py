"""
Log Parser Service
Parses plain text (.log, .txt), JSON / NDJSON, and CSV files into a structured object.
Designed to be modular and extensible so .xml, .ndjson, or .zip can be added seamlessly.
"""

import csv
import io
import json
import re
from typing import Dict, Any, List, Optional, Tuple


# Regex patterns for log line elements
TIMESTAMP_REGEX = re.compile(
    r"\b(\d{4}[-/]\d{2}[-/]\d{2}[T\s]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)\b"
)
LOG_LEVEL_REGEX = re.compile(
    r"\b(FATAL|CRITICAL|ERROR|SEVERE|WARN(?:ING)?|INFO|DEBUG|TRACE)\b",
    re.IGNORECASE
)
SERVICE_NAME_REGEX = re.compile(
    r"(?:\[([a-zA-Z0-9_\-\.]+)(?:-service|-api|-worker|-svc)?\]|"
    r"\b([a-zA-Z0-9_\-\.]+(?:-service|-api|-worker|-svc))\b|"
    r"service[_\-\s]*name\s*[:=]\s*['\"]?([a-zA-Z0-9_\-\.]+)['\"]?)",
    re.IGNORECASE
)

# Exception / Error line indicators
ERROR_HEADER_REGEX = re.compile(
    r"([a-zA-Z0-9_\.]+Exception|[a-zA-Z0-9_\.]+Error|FATAL|CRITICAL|PANIC|Unhandled promise rejection|Traceback \(most recent call last\)):?\s*(.*)",
    re.IGNORECASE
)


class BaseLogParser:
    """Base class for all format-specific log parsers."""
    def parse(self, content: str, filename: str = "") -> Dict[str, Any]:
        raise NotImplementedError("Subclasses must implement parse()")


class PlainTextLogParser(BaseLogParser):
    """Parses standard multi-line plain text and .log files."""
    def parse(self, content: str, filename: str = "") -> Dict[str, Any]:
        lines = content.splitlines()
        timestamps: List[str] = []
        errors_found: List[str] = []
        levels_found: List[str] = []
        services_found: List[str] = []
        key_lines: List[str] = []

        # Analyze line by line
        for idx, line in enumerate(lines):
            stripped = line.strip()
            if not stripped:
                continue

            # Check timestamp
            ts_match = TIMESTAMP_REGEX.search(stripped)
            if ts_match:
                timestamps.append(ts_match.group(1))

            # Check log level
            level_match = LOG_LEVEL_REGEX.search(stripped)
            if level_match:
                levels_found.append(level_match.group(1).upper())

            # Check service name
            svc_match = SERVICE_NAME_REGEX.search(stripped)
            if svc_match:
                for grp in svc_match.groups():
                    if grp and not LOG_LEVEL_REGEX.match(grp):
                        services_found.append(grp)
                        break

            # Check explicit Error/Exception headers
            err_match = ERROR_HEADER_REGEX.search(stripped)
            if err_match:
                errors_found.append(stripped)
                # Grab immediate context lines (e.g. stack trace)
                context_chunk = lines[idx: min(idx + 15, len(lines))]
                key_lines.append("\n".join(context_chunk))
            elif level_match and level_match.group(1).upper() in ("ERROR", "FATAL", "CRITICAL", "SEVERE"):
                errors_found.append(stripped)
                context_chunk = lines[idx: min(idx + 10, len(lines))]
                key_lines.append("\n".join(context_chunk))

        # Derive suggested severity
        severity = "Medium"
        if any(lvl in ("FATAL", "CRITICAL", "PANIC") for lvl in levels_found):
            severity = "Critical"
        elif any(lvl in ("ERROR", "SEVERE") for lvl in levels_found):
            severity = "High"
        elif any(lvl in ("WARN", "WARNING") for lvl in levels_found):
            severity = "Medium"
        elif levels_found:
            severity = "Low"

        # Determine application name
        application = None
        if services_found:
            application = max(set(services_found), key=services_found.count)
        elif filename:
            clean_name = filename.rsplit(".", 1)[0]
            clean_name = re.sub(r"[_\-]+(log|service|api|app|error).*", "", clean_name, flags=re.I)
            if clean_name:
                application = clean_name.lower()

        if not application:
            application = "system-service"

        # Detected error headline
        if errors_found:
            detected_error = errors_found[0][:300]
        else:
            # Fallback to last line or first line
            non_empty = [l.strip() for l in lines if l.strip()]
            detected_error = non_empty[-1][:300] if non_empty else "Log file uploaded with no explicit errors."

        # Key log excerpt (capped at ~3000 chars)
        if key_lines:
            log_excerpt = "\n---\n".join(key_lines[:3])
        else:
            log_excerpt = "\n".join(lines[:40])

        if len(log_excerpt) > 3000:
            log_excerpt = log_excerpt[:3000] + "\n... [truncated]"

        return {
            "application": application,
            "detected_error": detected_error,
            "severity": severity,
            "suggested_severity": severity,
            "timestamps": timestamps[:10],
            "first_timestamp": timestamps[0] if timestamps else None,
            "last_timestamp": timestamps[-1] if timestamps else None,
            "log_excerpt": log_excerpt,
            "affected_component": application,
            "total_lines": len(lines),
            "error_count": len(errors_found),
        }


class JsonLogParser(BaseLogParser):
    """Parses structured JSON and NDJSON log streams."""
    def parse(self, content: str, filename: str = "") -> Dict[str, Any]:
        records: List[Dict[str, Any]] = []

        # Try standard JSON array or single object
        try:
            parsed = json.loads(content)
            if isinstance(parsed, list):
                records = [r for r in parsed if isinstance(r, dict)]
            elif isinstance(parsed, dict):
                records = [parsed]
        except json.JSONDecodeError:
            # Try newline-delimited JSON (NDJSON)
            for line in content.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                    if isinstance(obj, dict):
                        records.append(obj)
                except Exception:
                    pass

        if not records:
            # Fall back to text parsing if JSON is malformed
            return PlainTextLogParser().parse(content, filename)

        timestamps: List[str] = []
        levels: List[str] = []
        services: List[str] = []
        errors: List[str] = []
        sample_messages: List[str] = []

        for rec in records:
            # Extract timestamp
            for ts_key in ("timestamp", "time", "@timestamp", "datetime", "created_at", "date"):
                if ts_key in rec and rec[ts_key]:
                    timestamps.append(str(rec[ts_key]))
                    break

            # Extract level
            for lvl_key in ("level", "severity", "log_level", "type", "status"):
                if lvl_key in rec and rec[lvl_key]:
                    levels.append(str(rec[lvl_key]).upper())
                    break

            # Extract service/app
            for svc_key in ("service", "service_name", "app", "application", "component", "container_name"):
                if svc_key in rec and rec[svc_key]:
                    services.append(str(rec[svc_key]))
                    break

            # Extract message
            msg = None
            for msg_key in ("message", "msg", "error", "error_message", "exception", "log", "detail"):
                if msg_key in rec and rec[msg_key]:
                    msg = str(rec[msg_key])
                    break

            if msg:
                sample_messages.append(msg)
                # Check if it looks like an error
                rec_lvl = str(rec.get("level", "")).upper()
                if rec_lvl in ("ERROR", "CRITICAL", "FATAL", "SEVERE") or "error" in msg.lower() or "exception" in msg.lower():
                    errors.append(msg)

        # Severity
        severity = "Medium"
        if any(lvl in ("FATAL", "CRITICAL", "PANIC") for lvl in levels):
            severity = "Critical"
        elif any(lvl in ("ERROR", "SEVERE") for lvl in levels):
            severity = "High"
        elif any(lvl in ("WARN", "WARNING") for lvl in levels):
            severity = "Medium"
        elif levels:
            severity = "Low"

        # Application
        application = None
        if services:
            application = max(set(services), key=services.count)
        elif filename:
            clean_name = filename.rsplit(".", 1)[0]
            application = clean_name.lower()
        if not application:
            application = "json-service"

        detected_error = errors[0][:300] if errors else (sample_messages[-1][:300] if sample_messages else "JSON logs parsed.")
        
        # Excerpt formatted nicely
        excerpt_items = []
        for r in records[:10]:
            try:
                excerpt_items.append(json.dumps(r, indent=2))
            except Exception:
                excerpt_items.append(str(r))
        log_excerpt = "\n---\n".join(excerpt_items)[:3000]

        return {
            "application": application,
            "detected_error": detected_error,
            "severity": severity,
            "suggested_severity": severity,
            "timestamps": timestamps[:10],
            "first_timestamp": timestamps[0] if timestamps else None,
            "last_timestamp": timestamps[-1] if timestamps else None,
            "log_excerpt": log_excerpt,
            "affected_component": application,
            "total_lines": len(records),
            "error_count": len(errors),
        }


class CsvLogParser(BaseLogParser):
    """Parses tabular CSV log exports."""
    def parse(self, content: str, filename: str = "") -> Dict[str, Any]:
        reader = csv.reader(io.StringIO(content))
        rows = list(reader)

        if not rows:
            return PlainTextLogParser().parse(content, filename)

        header = [h.strip().lower() for h in rows[0]]
        data_rows = rows[1:]

        # Map header columns
        col_map: Dict[str, int] = {}
        for idx, h in enumerate(header):
            if any(k in h for k in ("time", "date", "@timestamp")):
                col_map.setdefault("timestamp", idx)
            elif any(k in h for k in ("level", "severity", "status")):
                col_map.setdefault("level", idx)
            elif any(k in h for k in ("service", "app", "component")):
                col_map.setdefault("service", idx)
            elif any(k in h for k in ("message", "msg", "error", "log", "description")):
                col_map.setdefault("message", idx)

        timestamps: List[str] = []
        levels: List[str] = []
        services: List[str] = []
        errors: List[str] = []
        messages: List[str] = []

        for row in data_rows:
            if not row or all(not cell.strip() for cell in row):
                continue

            if "timestamp" in col_map and len(row) > col_map["timestamp"]:
                ts = row[col_map["timestamp"]].strip()
                if ts:
                    timestamps.append(ts)

            if "level" in col_map and len(row) > col_map["level"]:
                lvl = row[col_map["level"]].strip().upper()
                if lvl:
                    levels.append(lvl)

            if "service" in col_map and len(row) > col_map["service"]:
                svc = row[col_map["service"]].strip()
                if svc:
                    services.append(svc)

            if "message" in col_map and len(row) > col_map["message"]:
                msg = row[col_map["message"]].strip()
                if msg:
                    messages.append(msg)
                    if "error" in msg.lower() or "exception" in msg.lower() or (
                        levels and levels[-1] in ("ERROR", "CRITICAL", "FATAL")
                    ):
                        errors.append(msg)
            elif len(row) > 0:
                # Fallback to last column as message
                msg = row[-1].strip()
                if msg:
                    messages.append(msg)

        # Severity
        severity = "Medium"
        if any(lvl in ("FATAL", "CRITICAL", "PANIC") for lvl in levels):
            severity = "Critical"
        elif any(lvl in ("ERROR", "SEVERE") for lvl in levels):
            severity = "High"
        elif any(lvl in ("WARN", "WARNING") for lvl in levels):
            severity = "Medium"

        application = None
        if services:
            application = max(set(services), key=services.count)
        elif filename:
            clean_name = filename.rsplit(".", 1)[0]
            application = clean_name.lower()
        if not application:
            application = "csv-service"

        detected_error = errors[0][:300] if errors else (messages[0][:300] if messages else "CSV log rows parsed.")

        # Build readable excerpt
        excerpt_rows = [f"[{h}]" for h in rows[:15]]
        log_excerpt = "\n".join([", ".join(r) for r in rows[:15]])[:3000]

        return {
            "application": application,
            "detected_error": detected_error,
            "severity": severity,
            "suggested_severity": severity,
            "timestamps": timestamps[:10],
            "first_timestamp": timestamps[0] if timestamps else None,
            "last_timestamp": timestamps[-1] if timestamps else None,
            "log_excerpt": log_excerpt,
            "affected_component": application,
            "total_lines": len(data_rows),
            "error_count": len(errors),
        }


def parse_log_content(content: str, filename: str) -> Dict[str, Any]:
    """
    Main entry point for log parsing. Automatically routes to the appropriate parser
    based on filename extension and content structure.
    """
    ext = ""
    if "." in filename:
        ext = filename.rsplit(".", 1)[1].lower()

    if ext in ("json", "ndjson"):
        return JsonLogParser().parse(content, filename)
    elif ext == "csv":
        return CsvLogParser().parse(content, filename)
    else:
        # Check if content itself is JSON
        stripped = content.strip()
        if (stripped.startswith("{") and stripped.endswith("}")) or (stripped.startswith("[") and stripped.endswith("]")):
            try:
                return JsonLogParser().parse(content, filename)
            except Exception:
                pass
        return PlainTextLogParser().parse(content, filename)
