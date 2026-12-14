import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .storage import now


def make_logger(directory: Path) -> logging.Logger:
    logger = logging.getLogger("punkt." + str(directory))
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        handler = RotatingFileHandler(directory / "events.jsonl", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
        (directory / "events.jsonl").chmod(0o600)
    return logger


def event(logger, name: str, **data) -> None:
    # Whitelist structural metadata; never log filenames, source text, prompts, or responses.
    allowed = {"run_id", "document_id", "stage", "status", "duration_ms", "error_code", "model", "provider", "span_count", "file_count", "source_count", "method", "revision", "request_id", "http_status", "attempt", "prompt_version"}
    payload = {k: v for k, v in data.items() if k in allowed}
    if data.get("intent") == "clause_audit":
        payload["intent"] = "clause_audit"
    logger.info(json.dumps({"time": now(), "event": name, **payload}, ensure_ascii=False))

