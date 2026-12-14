"""Область вопроса (app/chat_scope.py): её проверяет узел scope графа вопросов punkt_v2/qa_graph.py
до поиска и до модели, а ответ модели сверяет validate_answer_scope."""
import json

import pytest

from app.chat_scope import SourceScopeError, capture_source_scope, validate_answer_scope


def _document():
    return {"id": "a" * 32, "source_revision": 4,
            "files": [{"id": "a", "name": "allowed.txt", "sha256": "aaa", "pages": 1},
                      {"id": "b", "name": "excluded.txt", "sha256": "bbb", "pages": 1}],
            "spans": [{"id": "sa", "file_id": "a", "page": 1, "text": "Стоимость 100 рублей. ALLOWED_ONLY"},
                      {"id": "sb", "file_id": "b", "page": 1, "text": "Стоимость 999999 рублей. EXCLUDED_SENTINEL"}]}


@pytest.mark.parametrize("selected,allowed,excluded", [(["a"], "sa", "EXCLUDED_SENTINEL"), (["b"], "sb", "ALLOWED_ONLY")])
def test_explicit_scope_keeps_only_selected_files(selected, allowed, excluded):
    spans, scope = capture_source_scope(_document(), selected, 4, include_legal=False)
    assert [s["id"] for s in spans] == [allowed]
    assert excluded not in json.dumps(spans, ensure_ascii=False)
    assert scope["file_ids"] == selected and scope["source_revision"] == 4
    assert scope["all_files"] is False and scope["total_files"] == 2 and scope["law"] is False
    assert scope["files"] == [{"id": selected[0], "name": "allowed.txt" if selected == ["a"] else "excluded.txt",
                               "sha256": "aaa" if selected == ["a"] else "bbb"}]


def test_omitted_scope_keeps_all_files():
    spans, scope = capture_source_scope(_document(), None, None)
    assert [s["id"] for s in spans] == ["sa", "sb"]
    assert scope["all_files"] is True and scope["file_ids"] == ["a", "b"] and scope["law"] is True


@pytest.mark.parametrize("file_ids,revision,status", [
    ([], 4, 422), (["a", "a"], 4, 422), (["foreign"], 4, 422),
    (["a"], 3, 409), (["a"], None, 409), (None, 3, 409)])
def test_invalid_scope_is_rejected(file_ids, revision, status):
    with pytest.raises(SourceScopeError) as error:
        capture_source_scope(_document(), file_ids, revision)
    assert error.value.status == status


def test_selected_file_without_text_is_rejected():
    document = _document()
    document["spans"] = [span for span in document["spans"] if span["file_id"] == "a"]
    with pytest.raises(SourceScopeError) as error:
        capture_source_scope(document, ["a", "b"], 4)
    assert error.value.status == 409


def test_answer_citing_outside_scope_is_rejected():
    spans, _ = capture_source_scope(_document(), ["a"], 4)
    validate_answer_scope({"citations": [{"source_id": "sa"}]}, spans)
    with pytest.raises(SourceScopeError) as error:
        validate_answer_scope({"citations": [{"source_id": "sa"}, {"source_id": "sb"}]}, spans)
    assert error.value.status == 502
