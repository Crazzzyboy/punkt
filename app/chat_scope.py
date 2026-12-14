"""Capture the immutable file boundary before retrieval or model invocation."""
from __future__ import annotations


class SourceScopeError(ValueError):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def capture_source_scope(doc: dict, file_ids: list[str] | None, source_revision: int | None,
                         *, include_legal: bool = True) -> tuple[list[dict], dict]:
    explicit = file_ids is not None
    if (explicit or source_revision is not None) and source_revision != doc.get("source_revision"):
        raise SourceScopeError("Источники изменились. Обновите договор и выберите файлы заново.", 409)
    files = doc.get("files", [])
    by_id = {f["id"]: f for f in files}
    if explicit:
        if not file_ids or len(set(file_ids)) != len(file_ids) or any(fid not in by_id for fid in file_ids):
            raise SourceScopeError("Выберите непустой набор файлов текущего договора без повторов.")
        allowed = set(file_ids)
    else:
        allowed = set(by_id)
    selected = [f for f in files if f["id"] in allowed]
    # Historic internal fixtures may lack files; omitted scope keeps legacy behavior.
    spans = [s for s in doc.get("spans", []) if not explicit or s.get("file_id") in allowed]
    if explicit and (not spans or any(not any(s.get("file_id") == f["id"] for s in spans) for f in selected)):
        raise SourceScopeError("В выбранных файлах ещё нет распознанного текста. Дождитесь обработки или выберите другие файлы.", 409)
    scope = {"version": 1, "source_revision": doc.get("source_revision"),
             "file_ids": [f["id"] for f in selected],
             "files": [{k: f.get(k) for k in ("id", "name", "sha256")} for f in selected],
             "all_files": len(selected) == len(files), "total_files": len(files), "law": include_legal}
    return spans, scope


def validate_answer_scope(answer: dict, spans: list[dict]) -> None:
    allowed = {s["id"] for s in spans}
    if any(c.get("source_id") not in allowed for c in answer.get("citations", [])):
        raise SourceScopeError("Ответ содержит источник вне выбранных файлов и не был сохранён.", 502)
