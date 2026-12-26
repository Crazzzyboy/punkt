"""Путь интерфейса на v2: загрузка → разбор → вопрос → выгрузка, и защиты хранилища.

Модель не вызывается: граф вопроса работает без модели и отвечает извлечением.
Файлы читает настоящий app/parsing.py (процесс spawn), данные в tmp_path.
"""
from __future__ import annotations

import ast
import io
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from docx import Document
from fastapi.testclient import TestClient
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.pdfgen import canvas

import punkt_v2.jobs as jobs_module
from app.parsing import ParseCancelled
from app.storage import Store
from punkt_v2.api import create_app
from punkt_v2.locking import DataDirectoryLock
from punkt_v2.settings import Settings, ensure_reading_font

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "samples" / "employment.txt"
ACTIVE = {"queued", "parsing", "analyzing", "cancelling"}


@pytest.fixture
def server(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path, retriever="legacy")), base_url="http://127.0.0.1") as client:
        client.headers["X-CSRF-Token"] = client.get("/api/health").json()["csrf_token"]
        yield client


def upload(client, path=SAMPLE, data=None, **form):
    content = path.read_bytes() if data is None else data
    response = client.post("/api/documents", files=[("files", (path.name, content, "text/plain"))],
                           data={"profile": "employment", "party": "employee", **form})
    assert response.status_code == 202, response.text
    return response.json()


def wait(client, identifier, timeout=60):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        doc = client.get(f"/api/documents/{identifier}").json()
        if doc["status"] not in ACTIVE:
            return doc
        time.sleep(0.1)
    raise AssertionError("разбор не закончился")


def ask(client, identifier, question, **extra):
    return client.post(f"/api/documents/{identifier}/ask", json={"question": question, **extra})


def docx_text(content: bytes) -> str:
    return "\n".join(p.text for p in Document(io.BytesIO(content)).paragraphs)


def test_simple_ui_is_home_and_classic_is_off(server):
    """Главная: простой интерфейс punkt_v2/static. Расширенный режим удалён: ссылки нет, /classic ведёт на главную."""
    home = server.get("/")
    assert home.status_code == 200 and "text/html" in home.headers["content-type"]
    assert "/ui/simple.js" in home.text and "Расширенный режим" not in home.text and "/classic" not in home.text
    assert server.get("/ui/simple.js").status_code == 200
    assert server.get("/ui/simple.css").status_code == 200
    classic = server.get("/classic", follow_redirects=False)
    assert classic.status_code == 307 and classic.headers["location"] == "/"
    assert server.get("/static/favicon.svg").status_code == 200


def test_ui_start_does_not_break(server):
    """То, что интерфейс зовёт при запуске: всё отвечает, недоступные экраны дают 501 с текстом."""
    assert "text/html" in server.get("/").headers["content-type"]
    assert server.get("/api/documents").json() == {"documents": []}
    assert server.get("/api/legal").json()["review_status"] == "unavailable"
    assert server.get("/api/settings").json()["mode"] == "rules"
    for method, path in (("GET", "/api/documents/" + "a" * 32 + "/clause-audit/resume-eligibility"),
                         ("GET", "/api/legal/norms"), ("POST", "/api/documents/" + "a" * 32 + "/sol-ask")):
        response = server.request(method, path, json={})
        assert response.status_code == 501 and response.json()["detail"]["code"] == "not_in_v2"


def test_upload_parse_ask_export(server):
    doc = upload(server, operation_id="op-first-upload")
    assert doc["status"] == "queued" and doc["sol_report"] is None
    doc = wait(server, doc["id"])
    assert doc["status"] == "partial" and doc["spans"] and doc["fields"]
    assert server.get("/api/documents").json()["documents"][0]["id"] == doc["id"]

    answer = ask(server, doc["id"], "Какой испытательный срок?", client_request_id="question-1").json()
    assert answer["mode"] == "extractive" and answer["citations"]
    by_id = {s["id"]: s for s in doc["spans"]}
    for citation in answer["citations"]:
        # Цитата, пункт и страница из хранилища, а не сочинены.
        span = by_id[citation["source_id"]]
        assert (citation["text"], citation["clause"], citation["page"]) == (span["text"], span["clause"], span["page"])
    assert any(c["clause"] == "2.2" and "6 месяцев" in c["text"] for c in answer["citations"])

    # Ответ сохранён в документе; повтор того же запроса не создаёт второй ответ.
    again = ask(server, doc["id"], "Какой испытательный срок?", client_request_id="question-1").json()
    assert again["id"] == answer["id"]
    assert len(server.get(f"/api/documents/{doc['id']}").json()["messages"]) == 1
    conflict = ask(server, doc["id"], "Другой вопрос", client_request_id="question-1")
    assert conflict.status_code == 409 and conflict.json()["detail"]["code"] == "question_request_conflict"

    full = server.get(f"/api/documents/{doc['id']}/export?format=docx")
    assert full.status_code == 200 and 'filename="punkt-report-v1.docx"' in full.headers["content-disposition"]
    text = docx_text(full.content)
    assert "п. 2.2" in text and "6 месяцев" in text and "Какой испытательный срок?" in text
    brief = server.get(f"/api/documents/{doc['id']}/export?view=brief&format=docx")
    assert brief.status_code == 200 and "п. " in docx_text(brief.content)


def test_upload_answer_is_queued_even_if_worker_is_fast(server, monkeypatch):
    """Порядок из нестабильного падения: рабочий поток берёт документ раньше, чем API читает его для ответа.

    Чтение документа в потоке запроса ждёт, пока рабочий поток начнёт читать файл.
    Если ответ читается после submit, он видит «parsing»; если внутри submit под
    замком очереди, рабочий поток туда не пройдёт, и ответ остаётся «queued».
    """
    started = threading.Event()

    def slow_parse(path, file_id, document_id, output_dir, progress=None, cancelled=None, **_):
        started.set()
        while not cancelled():
            time.sleep(0.05)
        raise ParseCancelled()
    monkeypatch.setattr(jobs_module, "parse_file", slow_parse)
    store = server.app.state.runtime.store
    real_get, armed = store.get, [True]

    def get_after_worker(identifier):
        doc = real_get(identifier)
        if armed[0] and doc and doc["status"] == "queued" and threading.current_thread().name != "punkt-v2-parse":
            armed[0] = False
            started.wait(1)  # в исправленном коде рабочий поток ждёт замок, и ожидание кончается по таймауту
            doc = real_get(identifier)
        return doc
    monkeypatch.setattr(store, "get", get_after_worker)

    doc = upload(server)
    assert doc["status"] == "queued"
    assert started.wait(10)
    assert server.post(f"/api/documents/{doc['id']}/cancel").json()["status"] == "cancelling"
    assert wait(server, doc["id"])["status"] == "cancelled"


def test_page_image_and_original(server):
    doc = wait(server, upload(server)["id"])
    file = doc["files"][0]
    assert server.get(f"/api/documents/{doc['id']}/files/{file['id']}/original").content == SAMPLE.read_bytes()
    page = server.get(f"/api/documents/{doc['id']}/files/{file['id']}/pages/1.png")
    assert page.status_code == 200 and page.content.startswith(b"\x89PNG")


def test_etag_gives_304(server):
    doc = wait(server, upload(server)["id"])
    first = server.get(f"/api/documents/{doc['id']}")
    assert server.get(f"/api/documents/{doc['id']}", headers={"If-None-Match": first.headers["etag"]}).status_code == 304


def test_same_operation_replays_without_new_files(server, tmp_path):
    first = upload(server, operation_id="op-replay-1")
    second = upload(server, operation_id="op-replay-1")
    assert first["id"] == second["id"]
    assert len(server.get("/api/documents").json()["documents"]) == 1
    assert len(list((tmp_path / "documents" / first["id"]).iterdir())) == 1
    other = server.post("/api/documents", files=[("files", ("x.txt", "Другой текст договора.".encode(), "text/plain"))],
                        data={"operation_id": "op-replay-1"})
    assert other.status_code == 409 and other.json()["detail"]["code"] == "upload_operation_conflict"
    wait(server, first["id"])


def test_same_file_twice_gives_independent_documents(server):
    first, second = upload(server), upload(server)
    assert first["id"] != second["id"]
    first, second = wait(server, first["id"]), wait(server, second["id"])
    assert first["status"] == second["status"] == "partial"
    assert [s["text"] for s in first["spans"]] == [s["text"] for s in second["spans"]]
    # Каждый документ ссылается на свой файл; удаление одного не трогает другой.
    assert server.delete(f"/api/documents/{first['id']}").json() == {"deleted": True}
    assert ask(server, second["id"], "Какой испытательный срок?").status_code == 200


def test_edit_token_and_source_revision(server):
    doc = wait(server, upload(server)["id"])
    token = doc["edit_tokens"]["chat_draft"]
    draft = {"question": "Сколько дней отпуска?", "selection": None, "source_revision": 1}
    saved = server.patch(f"/api/documents/{doc['id']}", json={"chat_draft": draft, "expected": {"chat_draft": token}})
    assert saved.status_code == 200 and saved.json()["chat_draft"]["question"] == "Сколько дней отпуска?"
    # Второе окно со старым токеном не перезаписывает черновик молча.
    stale = server.patch(f"/api/documents/{doc['id']}", json={"chat_draft": {**draft, "question": "x"},
                                                              "expected": {"chat_draft": token}})
    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "edit_conflict"
    # Вопрос по устаревшей версии источников: 409 от узла scope графа.
    assert ask(server, doc["id"], "Сколько дней отпуска?", source_revision=7).status_code == 409


def test_rename_keeps_file_name(server):
    doc = wait(server, upload(server)["id"])
    path = f"/api/documents/{doc['id']}"
    token = doc["edit_tokens"]["title"]
    title = '  Договор <b>с Петровым</b>\n "2026"  '
    saved = server.patch(path, json={"title": title, "expected": {"title": token}})
    assert saved.status_code == 200, saved.text
    body = server.get(path).json()
    assert body["title"] == 'Договор <b>с Петровым</b> "2026"'  # одна строка, разметка остаётся простым текстом
    assert body["files"][0]["name"] == SAMPLE.name
    assert body["spans"] == doc["spans"] and body["status"] == doc["status"]  # разбор заново не запускался
    assert server.get("/api/documents").json()["documents"][0]["title"] == body["title"]
    assert server.get(f"{path}/files/{body['files'][0]['id']}/original").headers["content-disposition"].endswith(f'"{SAMPLE.name}"')
    # Пустое, невидимое, слишком длинное имя и старый токен: название остаётся прежним.
    for bad in ("", "   ", "\u200b", "x" * 181):
        assert server.patch(path, json={"title": bad}).status_code == 422
    assert server.patch(path, json={"title": "Другое", "expected": {"title": token}}).status_code == 409
    assert server.get(path).json()["title"] == body["title"]
    # Новый разбор название не сбрасывает.
    assert server.post(f"{path}/analyse").status_code == 202
    assert wait(server, doc["id"])["title"] == body["title"]


def test_protections_on_new_endpoints(server, tmp_path):
    no_csrf = server.post("/api/documents", headers={"X-CSRF-Token": ""},
                          files=[("files", ("a.txt", b"x", "text/plain"))])
    assert no_csrf.status_code == 403 and no_csrf.json()["code"] == "csrf"
    cross = server.post("/api/samples/employment", headers={"Origin": "http://evil.example"})
    assert cross.status_code == 403 and cross.json()["code"] == "origin"
    foreign = TestClient(server.app, base_url="http://evil.example").get("/api/documents")
    assert foreign.status_code == 403
    assert server.post("/api/documents", files=[("files", ("a.exe", b"MZ", "application/octet-stream"))]).status_code == 415
    assert server.get("/api/documents/../../etc").status_code == 404
    assert server.get("/api/documents/" + "b" * 32).status_code == 404


def test_parallel_questions_lose_nothing(server):
    """Восемь вопросов одновременно: каждый ответ сохранён, ни один не затёрт соседним."""
    doc = wait(server, upload(server)["id"])
    questions = [f"Какой испытательный срок? вариант {n}" for n in range(8)]
    results = []
    threads = [threading.Thread(target=lambda q=q: results.append(ask(server, doc["id"], q).status_code))
               for q in questions]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == [200] * 8
    saved = server.get(f"/api/documents/{doc['id']}").json()["messages"]
    assert sorted(m["question"] for m in saved) == sorted(questions)


def test_store_parallel_updates(tmp_path):
    """Хранилище app/storage.py на Windows: 4 потока по 25 записей, ни одна не потеряна."""
    store = Store(tmp_path)
    store.put({"id": "d", "updated_at": "x", "items": []})
    def worker(n):
        for index in range(25):
            store.update("d", lambda d: d["items"].append(f"{n}-{index}"))
    threads = [threading.Thread(target=worker, args=(n,)) for n in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(store.get("d")["items"]) == 100


def test_cancel_stops_parsing_and_server_stays_responsive(server, monkeypatch):
    started = threading.Event()

    def slow_parse(path, file_id, document_id, output_dir, progress=None, cancelled=None, **_):
        started.set()
        while not cancelled():
            time.sleep(0.05)
        raise ParseCancelled()
    monkeypatch.setattr(jobs_module, "parse_file", slow_parse)
    doc = upload(server)
    assert started.wait(10)
    # Пока файл «читается», сервер отвечает: разбор идёт в своём потоке.
    assert server.get("/api/health").status_code == 200
    assert server.get(f"/api/documents/{doc['id']}").json()["status"] == "parsing"
    assert ask(server, doc["id"], "Какой срок?").status_code == 409
    assert server.post(f"/api/documents/{doc['id']}/cancel").json()["status"] == "cancelling"
    assert wait(server, doc["id"])["status"] == "cancelled"


def test_delete_removes_files_of_this_contract_only(server, tmp_path):
    gone, kept = (wait(server, upload(server)["id"])["id"] for _ in range(2))
    assert server.delete(f"/api/documents/{gone}").status_code == 200
    assert [folder.name for folder in (tmp_path / "documents").iterdir()] == [kept]
    assert list((tmp_path / "documents" / kept).rglob("original.txt"))


def test_deleted_text_is_nowhere_in_data(server, tmp_path):
    """Метка из договора, вопроса и заметки: ни в базе и её журнале, ни в журнале событий, ни в файлах."""
    mark = "ZHURAVL-7316"

    def holders():
        return [path.name for path in tmp_path.rglob("*")
                if path.is_file() and path.name != ".runtime.lock" and mark.encode() in path.read_bytes()]
    text = SAMPLE.read_text(encoding="utf-8") + f"\n9.9. Паспорт работника {mark}.\n"
    identifier = wait(server, upload(server, data=text.encode())["id"])["id"]
    assert ask(server, identifier, f"Чей паспорт {mark}?").status_code == 200
    assert server.patch(f"/api/documents/{identifier}", json={"notes": mark, "party": "employer"}).status_code == 200
    wait(server, identifier)
    assert {"punkt.sqlite3", "original.txt"} <= set(holders())
    assert server.delete(f"/api/documents/{identifier}").status_code == 200
    assert holders() == []


# --- Файл не читается: человеку сказано, что случилось и что сделать --------------------

def test_every_reading_error_has_a_phrase():
    tree = ast.parse((ROOT / "app" / "parsing.py").read_text(encoding="utf-8"))
    codes = {"parse_error"}  # код ParseError по умолчанию
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "ParseError" and len(node.args) > 1:
            codes |= {node.args[1].value} if isinstance(node.args[1], ast.Constant) else set()
        elif isinstance(node, ast.Dict):  # {"kind": "error", "code": …} от процесса чтения
            codes |= {value.value for key, value in zip(node.keys, node.values)
                      if getattr(key, "value", None) == "code" and isinstance(value, ast.Constant)}
    assert len(codes) > 15 and codes - set(jobs_module.ERROR_MESSAGES) == set()


def test_pdf_with_password_says_so(server):
    content = io.BytesIO()
    page = canvas.Canvas(content, encrypt=StandardEncryption("secret"))
    page.drawString(72, 700, "1. Predmet dogovora.")
    page.save()
    doc = wait(server, upload(server, path=Path("договор.pdf"), data=content.getvalue())["id"])
    assert (doc["status"], doc["error_code"]) == ("error", "invalid_or_encrypted_pdf")
    assert "паролем" in doc["stage"] and "без пароля" in doc["stage"]


def test_data_directory_lock(tmp_path):
    with DataDirectoryLock(tmp_path):
        with pytest.raises(RuntimeError):
            DataDirectoryLock(tmp_path)
        # Другой процесс тоже получает отказ сразу.
        code = ("import sys; from pathlib import Path; from punkt_v2.locking import DataDirectoryLock\n"
                "try:\n    DataDirectoryLock(Path(sys.argv[1]))\nexcept RuntimeError:\n    sys.exit(3)")
        assert subprocess.run([sys.executable, "-c", code, str(tmp_path)], cwd=ROOT).returncode == 3
    DataDirectoryLock(tmp_path).close()  # после освобождения замок снова берётся


def test_second_server_on_same_directory_refuses(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path, retriever="legacy")), base_url="http://127.0.0.1"):
        with pytest.raises(RuntimeError):
            with TestClient(create_app(Settings(data_dir=tmp_path, retriever="legacy")), base_url="http://127.0.0.1"):
                pass


def test_reading_font_found_without_setup(tmp_path):
    (tmp_path / "Fonts").mkdir()
    (tmp_path / "Fonts" / "arial.ttf").write_bytes(b"font")
    env = {"WINDIR": str(tmp_path)}
    assert ensure_reading_font(env, "win32") == str(tmp_path / "Fonts" / "arial.ttf") == env["PUNKT_READING_FONT"]
    assert ensure_reading_font({"WINDIR": str(tmp_path / "none")}, "win32") is None
