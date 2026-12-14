"""Preserve user review work together with the context it was based on."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json

from .storage import now


def legal_snapshot_hash(snapshot: dict | None) -> str:
    """Compare complete snapshot content, independent of JSON object key order."""
    encoded = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def archive_clause_audit(doc: dict, reason: str) -> None:
    """Keep prior TK evidence without resetting unrelated review decisions."""
    audit = doc.get("clause_audit")
    if audit and not audit.get("stale"):
        doc.setdefault("review_history", []).append({"at": now(), "reason": reason,
            "profile": doc.get("profile"), "party": doc.get("party"),
            "source_revision": doc.get("source_revision"), "findings": [], "suggestions": [],
            "clause_audit": deepcopy(audit)})
        audit["stale"] = True


def archive_review(doc: dict, reason: str, *, archive_messages: bool = False) -> None:
    """Archive reviewed items and optionally Q&A before invalidating their context.

    Call from the Store.update transaction that commits the context change.
    A bare context change with no user work does not add an empty history item.
    """
    findings = [deepcopy({key: finding.get(key) for key in
                         ("id", "rule_id", "title", "status", "note", "source_ids", "legal_refs")})
                for finding in doc.get("findings", [])
                if finding.get("note") or finding.get("status", "open") != "open"]
    edits = [deepcopy({key: edit.get(key) for key in
                      ("id", "finding_id", "status", "original", "proposed", "custom_text", "source_ids", "legal_refs")})
             for edit in doc.get("suggestions", [])
             if edit.get("status", "proposed") != "proposed" or edit.get("custom_text")]
    messages = deepcopy(doc.get("messages", [])) if archive_messages else []
    audit = doc.get("clause_audit") or {}
    current_audit = bool(audit and not audit.get("stale"))
    if findings or edits or messages or current_audit:
        history = {"at": now(), "reason": reason, "profile": doc.get("profile"), "party": doc.get("party"),
                   "source_revision": doc.get("source_revision"), "findings": findings, "suggestions": edits}
        run_id = doc.get("analysis", {}).get("run_id") or doc.get("run_id")
        if run_id:
            history["run_id"] = run_id
        if doc.get("legal_snapshot"):
            history["legal_snapshot"] = deepcopy(doc["legal_snapshot"])
            history["legal_snapshot_hash"] = legal_snapshot_hash(doc["legal_snapshot"])
        if current_audit:
            history["clause_audit"] = deepcopy(audit)
        if messages:
            history["messages"] = messages
        doc.setdefault("review_history", []).append(history)
    if audit:
        audit["stale"] = True
    for finding in doc.get("findings", []):
        finding["status"] = "open"
    for edit in doc.get("suggestions", []):
        edit["status"] = "proposed"
        edit.pop("custom_text", None)
    if archive_messages and doc.get("messages"):
        doc["messages"] = []
