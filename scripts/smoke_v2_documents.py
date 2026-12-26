"""Прогон всех открытых договоров через разбор v2: где он ломается или теряет текст.

Через HTTP API сервера v2 (punkt_v2) по одному файлу: загрузка → ожидание
разбора → один вопрос. Свой сервер запускается без модели, сеть не нужна.

    python scripts/smoke_v2_documents.py --data-dir <каталог данных прогона>

Без --base-url скрипт сам запускает сервер v2 на --port с этим каталогом данных
и в конце останавливает. С --base-url работает с уже запущенным сервером;
--data-dir тогда нужен, чтобы прочитать трассы (logs/events.jsonl).

Что делает с форматами. PDF, DOCX и TXT v2 читает сам, .doc, .odt и .rtf через
LibreOffice (без него сервер отвечает 503), .zip отклоняет (415). Отказ записывается
как результат. Для .doc, .odt и .rtf загружается ещё и текстовый двойник из
data/goszakupki/interim/txt или data/labor/txt (строка «txt-двойник»): видно, что
потеряла конвертация. Из zip берутся только PDF (DOCX из архивов лежат отдельными
файлами). Сканы-картинки не грузятся.

Результат: reports/smoke_v2_documents.json (и таблица в .md, её собирает
render_markdown). Ручной разбор причин дописан в .md после прогона; повторный
запуск с --render-only пересоберёт только автоматическую часть.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree

import httpx

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
REPORTS = ROOT / "reports"
SUPPORTED = {".pdf", ".docx", ".txt"}
ACTIVE = {"queued", "parsing", "analyzing", "cancelling"}
Q_SERVICES = "Как и в какой срок оплачиваются услуги?"
Q_LABOR = "Какая зарплата и когда её выплачивают?"
NUMBERING_WARNING = "Автоматическая нумерация Word не восстановлена"
TOPIC = re.compile(r"оплат|заработн|зарплат|выплач|оклад", re.I)
NUMBER_LINE = re.compile(r"^\s*\d{1,3}(?:\.\d{1,3}){1,6}[.)]?\s", re.M)
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


# ---------- список файлов ----------

def collect_cases(tmp: Path) -> list[dict]:
    """Каждый случай: путь для загрузки, группа, что ожидается, откуда взят."""
    cases: list[dict] = []

    def add(path: Path, group: str, expect: str, kind: str = "file", origin: str | None = None, question: str = Q_SERVICES):
        cases.append({"path": path, "group": group, "expect": expect, "kind": kind,
                      "origin": origin or str(path.relative_to(ROOT)).replace("\\", "/"), "question": question})

    # samples: сканы-картинки пропускаем
    for path in sorted((DATA / "samples").iterdir()):
        if path.suffix.lower() in SUPPORTED and path.name != "employment_scan.pdf":
            labor = path.name.startswith("employment")
            add(path, "samples", "contract", question=Q_LABOR if labor else Q_SERVICES)
    # labor
    twin_dir = DATA / "labor" / "txt"
    for path in sorted((DATA / "labor").iterdir()):
        if not path.is_file() or path.suffix.lower() not in {".docx", ".rtf", ".pdf"}:
            continue
        expect = "ocr" if path.suffix.lower() == ".pdf" else "contract"
        add(path, "labor", expect, question=Q_LABOR)
        if path.suffix.lower() == ".rtf" and (twin_dir / (path.stem + ".txt")).exists():
            add(twin_dir / (path.stem + ".txt"), "labor", "contract", "txt_twin", question=Q_LABOR,
                origin=f"{path.name} → txt")
    # goszakupki
    raw = DATA / "goszakupki" / "raw" / "egov66"
    twin_dir = DATA / "goszakupki" / "interim" / "txt"
    for path in sorted(raw.iterdir()):
        suffix = path.suffix.lower()
        expect = "order" if path.name.startswith("prikaz") else "contract"
        if suffix in SUPPORTED:
            add(path, "goszakupki", expect)
        elif suffix == ".zip":
            with zipfile.ZipFile(path) as archive:
                for member in archive.namelist():
                    if member.lower().endswith(".pdf"):
                        target = tmp / "zip" / path.stem / Path(member).name
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(archive.read(member))
                        member_expect = "order" if "Приказ" in member else "contract"
                        add(target, "goszakupki", member_expect, "zip_member", origin=f"{path.name}::{member}")
            cases.append({"path": path, "group": "goszakupki", "expect": "contract", "kind": "file",
                          "origin": str(path.relative_to(ROOT)).replace("\\", "/"), "question": Q_SERVICES})
        else:  # .doc, .odt, .rtf: через LibreOffice, рядом txt-двойник для сравнения
            add(path, "goszakupki", expect)
            twin = twin_dir / (path.stem + ".txt")
            if twin.exists():
                add(twin, "goszakupki", expect, "txt_twin", origin=f"{path.name} → txt")
    return cases


# ---------- эталонный текст ----------

def norm_len(text: str) -> int:
    return len(re.sub(r"\s+", "", text))


def reference_info(path: Path) -> dict:
    """Независимое чтение исходника: сколько знаков текста в нём есть на самом деле."""
    suffix = path.suffix.lower()
    info: dict = {}
    try:
        if suffix == ".txt":
            info["ref_chars"] = norm_len(path.read_text(encoding="utf-8", errors="replace"))
        elif suffix == ".docx":
            with zipfile.ZipFile(path) as archive:
                body = ElementTree.fromstring(archive.read("word/document.xml"))
                info["ref_chars"] = norm_len("".join(t.text or "" for t in body.iter(W + "t")))
                info["tracked_changes"] = sum(1 for _ in body.iter(W + "ins")) + sum(1 for _ in body.iter(W + "del"))
                extra = {}
                for name in archive.namelist():
                    if re.match(r"word/(header\d+|footer\d+|footnotes|endnotes)\.xml$", name):
                        root = ElementTree.fromstring(archive.read(name))
                        extra[name.split("/")[-1]] = norm_len("".join(t.text or "" for t in root.iter(W + "t")))
                info["excluded_parts_chars"] = extra
        elif suffix == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(str(path))
            info["pdf_pages"] = len(reader.pages)
            info["ref_chars"] = sum(norm_len(page.extract_text() or "") for page in reader.pages)
    except Exception as exc:  # noqa: BLE001. Эталон необязателен, прогон идёт дальше
        info["ref_error"] = f"{type(exc).__name__}: {exc}"[:200]
    return info


# ---------- прогон одного файла ----------

def run_case(client: httpx.Client, case: dict, timeout: float) -> dict:
    path: Path = case["path"]
    row = {"name": path.name, "group": case["group"], "kind": case["kind"], "expect": case["expect"],
           "origin": case["origin"], "format": path.suffix.lower().lstrip("."), "size_kb": round(path.stat().st_size / 1024)}
    row.update(reference_info(path))
    began = time.monotonic()
    response = client.post("/api/documents", files=[("files", (path.name, path.read_bytes()))],
                           data={"profile": "auto", "party": "neutral"})
    row["upload_http"] = response.status_code
    if response.status_code != 202:
        body = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
        detail = body.get("detail", response.text)
        row.update(status="rejected", error_code=f"http_{response.status_code}",
                   error_message=detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False))
        return row
    doc_id = response.json()["id"]
    row["document_id"] = doc_id
    doc = {}
    while time.monotonic() - began < timeout:
        doc = client.get(f"/api/documents/{doc_id}").json()
        if doc["status"] not in ACTIVE:
            break
        time.sleep(0.25)
    else:
        client.post(f"/api/documents/{doc_id}/cancel")
        row.update(status="timeout", error_code="timeout", wall_s=round(time.monotonic() - began, 1))
        return row
    row["wall_s"] = round(time.monotonic() - began, 1)
    file = doc["files"][0] if doc.get("files") else {}
    analysis, coverage = doc.get("analysis", {}), doc.get("coverage", {})
    spans = doc.get("spans", [])
    with_clause = [s for s in spans if s.get("clause")]
    inner = [s for s in spans if not s.get("clause") and NUMBER_LINE.search(s.get("text", ""))]
    span_chars = sum(norm_len(s.get("text", "")) for s in spans)
    # Фрагменты без номера, перед которыми в этом же файле уже был номер: их мог бы унаследовать номер пункта.
    seen, inheritable = False, 0
    for s in spans:
        if s.get("clause"):
            seen = True
        elif seen:
            inheritable += 1
    generic = ("Выполнены детерминированные", "Нет проверенного применимого", "Модель в v2 пока не подключена",
               "Условия и замечания найдены правилами")
    file_warnings = list(file.get("warnings", []))
    row.update(
        status=doc["status"], error_code=doc.get("error_code"), error_message=doc.get("stage") if doc["status"] == "error" else None,
        profile=doc.get("profile"), pages=file.get("pages"), spans=len(spans), spans_with_clause=len(with_clause),
        spans_no_clause=len(spans) - len(with_clause), spans_inner_number=len(inner), spans_inheritable=inheritable,
        excluded_chars=sum((row.get("excluded_parts_chars") or {}).values()),
        clause_share=round(len(with_clause) / len(spans), 3) if spans else None, span_chars=span_chars,
        source_complete=file.get("source_complete"), limitations=file.get("source_limitations", []),
        file_warnings=file_warnings, numbering_lost=any(NUMBERING_WARNING in w for w in file_warnings),
        analysis_warnings=[w for w in analysis.get("warnings", []) if not w.startswith(generic) and not any(
            w.endswith(fw) for fw in file_warnings)],
        fields_found=coverage.get("fields_found"), fields_total=coverage.get("fields_total"),
        findings=len(doc.get("findings", [])), suggestions=len(doc.get("suggestions", [])),
    )
    if row.get("ref_chars"):
        row["text_ratio"] = round(span_chars / row["ref_chars"], 3)
    if doc["status"] in ("error", "cancelled") or not spans:
        return row
    row["question"] = case["question"]
    answer = client.post(f"/api/documents/{doc_id}/ask", json={"question": case["question"]})
    row["ask_http"] = answer.status_code
    if answer.status_code == 200:
        body = answer.json()
        cites = body.get("citations", [])
        row.update(top_citation_on_topic=bool(cites and TOPIC.search(cites[0].get("text", ""))),
                   any_citation_on_topic=any(TOPIC.search(c.get("text", "")) for c in cites),
                   citations=len(cites), citations_with_clause=sum(1 for c in cites if c.get("clause")),
                   answer_has_clause_citation=any(c.get("clause") for c in cites),
                   first_citation={"clause": cites[0].get("clause"), "page": cites[0].get("page")} if cites else None,
                   cited_clauses=[c.get("clause") or "" for c in cites], trace_id=body.get("trace_id"))
    else:
        row["answer_has_clause_citation"] = False
        row["ask_error"] = answer.text[:200]
    return row


# ---------- трассы ----------

def read_traces(data_dir: Path) -> dict[str, dict]:
    """jobs.run, jobs.read, jobs.analyze, jobs.write по document_id (последний прогон)."""
    result: dict[str, dict] = {}
    log = data_dir / "logs" / "events.jsonl"
    if not log.exists():
        return result
    for line in log.read_text(encoding="utf-8").splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if item.get("event") == "span" and str(item.get("name", "")).startswith("jobs.") and item.get("document_id"):
            result.setdefault(item["document_id"], {})[item["name"]] = item["duration_ms"]
    return result


# ---------- сервер ----------

def wait_health(client: httpx.Client, deadline: float = 40) -> dict:
    end = time.monotonic() + deadline
    while time.monotonic() < end:
        try:
            return client.get("/api/health").json()
        except httpx.HTTPError:
            time.sleep(0.5)
    raise SystemExit("Сервер v2 не ответил на /api/health")


# ---------- сводка и отчёт ----------

def classify(row: dict) -> list[str]:
    """Причины проблем строки (одна строка может попасть в несколько групп)."""
    reasons = []
    if row["status"] == "rejected":
        reasons.append("формат не принимает v2 (415)" if row["upload_http"] == 415 else f"загрузка отклонена ({row['upload_http']})")
        return reasons
    if row["status"] == "timeout":
        return ["разбор не уложился во время"]
    if row["status"] == "error":
        if row.get("error_code") in ("ocr_unavailable", "no_text", "empty_text") and row["format"] == "pdf":
            return ["нужен OCR (PDF без текстового слоя)"]
        return [f"ошибка разбора: {row.get('error_code')}"]
    for code in row.get("limitations") or []:
        reasons.append(f"часть исходника не прочитана: {code}")
    if row.get("numbering_lost"):
        reasons.append("автонумерация Word не восстановлена")
    if row.get("spans") and row["clause_share"] is not None and row["clause_share"] < 0.5:
        reasons.append("меньше половины фрагментов с номером пункта")
    if row.get("spans_inner_number", 0) >= 3:
        reasons.append("номер пункта внутри фрагмента, но не в поле clause")
    if row.get("text_ratio") is not None and row["text_ratio"] < 0.9:
        reasons.append("в фрагментах меньше 90% текста исходника")
    if row.get("text_ratio") is not None and row["text_ratio"] > 1.1:
        reasons.append("в фрагментах больше 110% текста исходника (дубли)")
    if row.get("ask_http") == 200 and not row.get("top_citation_on_topic") and row.get("expect") == "contract":
        reasons.append("первая цитата ответа не про оплату или зарплату (поиск без модели)")
    if "answer_has_clause_citation" in row and not row["answer_has_clause_citation"] and row.get("expect") == "contract":
        reasons.append("в ответе нет цитаты с номером пункта")
    return reasons


def summarize(rows: list[dict]) -> dict:
    parsed = [r for r in rows if r["status"] in ("partial", "ready")]
    contracts = [r for r in parsed if r["expect"] == "contract"]
    spans = sum(r["spans"] for r in parsed)
    no_clause = sum(r["spans_no_clause"] for r in parsed)
    c_spans = sum(r["spans"] for r in contracts)
    c_no = sum(r["spans_no_clause"] for r in contracts)
    reasons: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        for reason in classify(r):
            reasons[reason].append(r["name"] if r["kind"] != "txt_twin" else r["name"] + " (txt)")
    times = sorted(r["read_ms"] / 1000 for r in parsed if r.get("read_ms"))
    inheritable = sum(r.get("spans_inheritable", 0) for r in contracts)
    ratios = [r["text_ratio"] for r in contracts if r.get("text_ratio") is not None]
    return {
        "files_total": len(rows), "rejected": sum(r["status"] == "rejected" for r in rows),
        "rejected_415": sum(r.get("upload_http") == 415 for r in rows),
        "error": sum(r["status"] == "error" for r in rows), "timeout": sum(r["status"] == "timeout" for r in rows),
        "parsed": len(parsed), "parsed_contracts": len(contracts),
        "parsed_with_incomplete_warning": sum(1 for r in parsed if r.get("source_complete") is False),
        "parsed_with_numbering_warning": sum(1 for r in parsed if r.get("numbering_lost")),
        "spans_total": spans, "spans_no_clause": no_clause, "no_clause_share": round(no_clause / spans, 3) if spans else None,
        "contracts_spans_total": c_spans, "contracts_spans_no_clause": c_no,
        "contracts_no_clause_share": round(c_no / c_spans, 3) if c_spans else None,
        "asked": sum("answer_has_clause_citation" in r for r in rows),
        "answers_with_clause_citation": sum(bool(r.get("answer_has_clause_citation")) for r in rows),
        "text_ratio_min": min(ratios) if ratios else None, "text_ratio_median": sorted(ratios)[len(ratios) // 2] if ratios else None,
        "read_ms_total": sum(r.get("read_ms") or 0 for r in rows),
        "read_s_median": round(times[len(times) // 2], 1) if times else None, "read_s_max": round(times[-1], 1) if times else None,
        "contracts_no_clause_inheritable": inheritable,
        "contracts_no_clause_left_after_inheritance": c_no - inheritable,
        "excluded_chars_total": sum(r.get("excluded_chars") or 0 for r in parsed),
        "docs_with_excluded_chars": sum(1 for r in parsed if r.get("excluded_chars")),
        "answers_top_on_topic": sum(bool(r.get("top_citation_on_topic")) for r in rows),
        "answers_any_on_topic": sum(bool(r.get("any_citation_on_topic")) for r in rows),
        "problem_groups": {k: v for k, v in sorted(reasons.items(), key=lambda kv: -len(kv[1]))},
    }


def cell(value) -> str:
    if value is None:
        return "–"
    if isinstance(value, bool):
        return "да" if value else "нет"
    return str(value).replace("|", "/")


def render_markdown(payload: dict) -> str:
    rows, summary, meta = payload["rows"], payload["summary"], payload["meta"]
    lines = ["# Прогон открытых договоров через разбор v2 (Windows, без модели)", "",
             f"Дата: {meta['date']}. Сервер: {meta['engine']} {meta['version']}, режим {meta['mode']}, "
             f"Python {meta['python']}. Скрипт: `scripts/smoke_v2_documents.py`, данные прогона вне репозитория. "
             f"Время прогона: {meta['elapsed_min']} мин.", "",
             "## Итог", ""]
    s = summary
    lines += [
        f"- Всего случаев: {s['files_total']} (файлы, PDF из zip и txt-двойники). Отклонено при загрузке: {s['rejected']} "
        f"(из них 415 «формат не поддерживается»: {s['rejected_415']}). Ошибка разбора: {s['error']}. Не уложились во время: {s['timeout']}.",
        f"- Разобралось (статус partial, фрагменты есть): {s['parsed']}, из них договоров: {s['parsed_contracts']}.",
        f"- С предупреждением «часть исходника не прочитана»: {s['parsed_with_incomplete_warning']} из {s['parsed']}; "
        f"с предупреждением о потере автонумерации Word: {s['parsed_with_numbering_warning']}.",
        f"- Фрагментов всего {s['spans_total']}, без номера пункта {s['spans_no_clause']} ({round(100 * (s['no_clause_share'] or 0))}%); "
        f"только по договорам: {s['contracts_spans_no_clause']} из {s['contracts_spans_total']} ({round(100 * (s['contracts_no_clause_share'] or 0))}%).",
        f"- Вопрос задан по {s['asked']} документам; в ответе цитата с номером пункта у {s['answers_with_clause_citation']}.",
        f"- Доля текста исходника в фрагментах (по знакам без пробелов), договоры: минимум {s['text_ratio_min']}, медиана {s['text_ratio_median']}.",
        f"- Время чтения (`jobs.read`): медиана {s['read_s_median']} с, максимум {s['read_s_max']} с, всего {round(s['read_ms_total'] / 1000)} с; "
        f"прогон всего {meta['elapsed_min']} мин.",
        f"- Фрагменты договоров без номера, перед которыми в файле уже был пронумерованный: {s['contracts_no_clause_inheritable']} из "
        f"{s['contracts_spans_no_clause']}; без номера остались бы {s['contracts_no_clause_left_after_inheritance']} (начало документа).",
        f"- Текст сносок и колонтитулов, не вошедший в фрагменты: {s['excluded_chars_total']} знаков в {s['docs_with_excluded_chars']} DOCX.",
        f"- Первая цитата ответа говорит об оплате или зарплате у {s['answers_top_on_topic']} из {s['asked']}, хотя бы одна цитата у {s['answers_any_on_topic']}.",
        "", "## Группы проблем по причине", "", "| Причина | Случаев | Файлы |", "|---|---|---|"]
    for reason, names in s["problem_groups"].items():
        shown = ", ".join(names[:6]) + (f" и ещё {len(names) - 6}" if len(names) > 6 else "")
        lines.append(f"| {reason} | {len(names)} | {shown} |")
    lines += ["", "## Таблица по файлам", "",
              "Столбцы: формат; статус (rej = отклонён при загрузке, err = ошибка разбора); чтение и весь прогон по трассам "
              "`jobs.read` и `jobs.run`; фрагменты всего / с номером пункта; «внутр.» = фрагменты, где номер пункта стоит внутри текста, "
              "а в поле пункта пусто; доля текста исходника в фрагментах; «неполно» = коды `source_limitations`; тип договора, "
              "найденный разбором; условия найдено/всего; замечания; цитата с номером пункта в ответе на вопрос.", "",
              "| Файл | Фмт | Статус | Чтение, с | Прогон, с | Фрагм. | С № | Внутр. | Текст | Неполно | Тип | Условия | Замеч. | Цитата с № |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        name = r["name"] + (" (txt-двойник)" if r["kind"] == "txt_twin" else "")
        status = {"rejected": f"rej {r.get('upload_http')}", "error": f"err {r.get('error_code')}"}.get(r["status"], r["status"])
        fields = f"{r.get('fields_found')}/{r.get('fields_total')}" if r.get("fields_total") is not None else None
        lines.append("| " + " | ".join(cell(x) for x in (
            name, r["format"], status, r.get("read_s"), r.get("run_s"), r.get("spans"), r.get("spans_with_clause"),
            r.get("spans_inner_number"), r.get("text_ratio"), ", ".join(r.get("limitations") or []) or None,
            r.get("profile"), fields, r.get("findings"), r.get("answer_has_clause_citation"))) + " |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", type=Path, required=True, help="каталог данных прогона (вне репозитория)")
    parser.add_argument("--base-url", help="уже запущенный сервер; без него скрипт запускает свой")
    parser.add_argument("--port", type=int, default=8791)
    parser.add_argument("--timeout", type=float, default=300, help="секунд на один файл")
    parser.add_argument("--only", help="подстрока в имени файла (для проверки на малом числе)")
    parser.add_argument("--out", type=Path, default=REPORTS / "smoke_v2_documents")
    parser.add_argument("--render-only", action="store_true", help="пересобрать .md из готового .json")
    args = parser.parse_args()
    json_path, md_path = args.out.with_suffix(".json"), args.out.with_suffix(".md")
    if args.render_only:
        md_path.write_text(render_markdown(json.loads(json_path.read_text(encoding="utf-8"))), encoding="utf-8", newline="\n")
        return 0

    args.data_dir.mkdir(parents=True, exist_ok=True)
    server, base = None, args.base_url
    if not base:
        # Без модели: шаги условий и рисков выключены, по адресу Ollama никто не отвечает (вопрос идёт извлечением).
        env = {**os.environ, "PUNKT_V2_DATA_DIR": str(args.data_dir), "PUNKT_V2_PORT": str(args.port), "PYTHONIOENCODING": "utf-8",
               "PUNKT_V2_PROVIDER": "ollama", "PUNKT_V2_OLLAMA_URL": "http://127.0.0.1:9",
               "PUNKT_V2_FIELDS_MODEL": "0", "PUNKT_V2_RISKS_MODEL": "0"}
        server = subprocess.Popen([sys.executable, "-m", "punkt_v2"], cwd=ROOT, env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = f"http://127.0.0.1:{args.port}"
    started = time.monotonic()
    rows: list[dict] = []
    try:
        with httpx.Client(base_url=base, timeout=60) as client:
            health = wait_health(client)
            client.headers["X-CSRF-Token"] = health["csrf_token"]
            with tempfile.TemporaryDirectory() as tmp:
                cases = collect_cases(Path(tmp))
                if args.only:
                    cases = [c for c in cases if args.only in c["path"].name]
                for number, case in enumerate(cases, 1):
                    row = run_case(client, case, args.timeout)
                    rows.append(row)
                    print(f"[{number}/{len(cases)}] {row['name']} ({row['kind']}): {row['status']} "
                          f"{row.get('wall_s', '')} с, фрагментов {row.get('spans', '-')}", flush=True)
    finally:
        if server:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
    traces = read_traces(args.data_dir)
    for row in rows:
        trace = traces.get(row.get("document_id", ""), {})
        row["read_ms"], row["run_ms"], row["analyze_ms"] = trace.get("jobs.read"), trace.get("jobs.run"), trace.get("jobs.analyze")
        row["read_s"] = round(trace["jobs.read"] / 1000, 1) if "jobs.read" in trace else None
        row["run_s"] = round(trace["jobs.run"] / 1000, 1) if "jobs.run" in trace else None
        row["problems"] = classify(row)
    payload = {"meta": {"date": time.strftime("%Y-%m-%d"), "engine": health.get("engine"), "version": health.get("version"),
                        "mode": "без модели" if server else health.get("mode"), "python": sys.version.split()[0],
                        "elapsed_min": round((time.monotonic() - started) / 60, 1)},
               "summary": summarize(rows), "rows": rows}
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    md_path.write_text(render_markdown(payload), encoding="utf-8", newline="\n")
    print(f"Готово: {json_path}, {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
