from __future__ import annotations

import html
import io
import json
import re
from urllib.parse import urlsplit

from .brief import FIELD_STATUS, build_brief
from .analysis import describe_edit_changes
from .text_safety import export_sections
from .source_coverage import review_warnings, present_source_coverage


# Подписи к кодам ограничений сохранённой проверки по ТК РФ (раздел отчёта
# «Каждый пункт · ТК РФ», см. _clause_audit_sections).
AUDIT_MESSAGES = {
    "official_source_transport_is_unencrypted": "Официальный источник получен по HTTP: подлинность передачи не подтверждена защищённым соединением.",
    "automated_comparison_is_not_legal_attestation": "Автоматическое сравнение с другим издателем не удостоверяет юридическую актуальность редакции.",
    "edition_not_yet_effective": "Сохранённая редакция ещё не действует на дату оценки.",
    "edition_expired": "На дату оценки нужна более новая редакция ТК РФ.",
    "snapshot_refresh_required": "Снимок ТК РФ старше 7 дней. Нужны обновление источника и повторный анализ.",
    "snapshot_date_in_future": "Дата получения снимка позже даты оценки; применимость источника требует проверки.",
    "invalid_edition_metadata": "Не удалось подтвердить даты сохранённой редакции.",
    "incomplete_corpus": "Сохранённый текст ТК РФ неполон; проверка по нему не выполнена.",
    "official_snapshot_not_reported_complete": "Официальный источник не подтвердил полноту этой редакции.",
    "corpus_unavailable": "Снимок ТК РФ недоступен или неприменим на дату оценки. Проверьте источник и его свежесть.",
    "model_unavailable": "Локальная модель не подключена; проверка пунктов по нормам не выполнена.",
    "no_citable_evidence": "Для этой части не найдены статьи, пригодные для цитирования; нужен ручной поиск норм.",
    "evidence_scope_exceeds_budget": "Полные тексты найденных статей не поместились в запрос; эта часть не проверена.",
    "invalid_or_missing_assessment": "Модель не вернула проверяемую оценку этой части. Можно повторить анализ.",
    "model_batch_failed": "Ответ модели для этого пакета не получен или не прошёл проверку. Можно повторить анализ.",
    "repair_transport_failed": "Дополнительный ответ модели не получен; предыдущие проверенные результаты сохранены.",
    "repair_exceeds_budget": "Исправление ответа не помещается вместе с полным контекстом. Текст и нормы не обрезались.",
    "invalid_evidence_pass": "Предварительный отбор по полным статьям не прошёл проверку; итоговая оценка не выполнена.",
    "incomplete_evidence_pass": "Не все полные статьи получили проверяемый предварительный отбор.",
    "negative_reconsideration_no_selection": "Повторный отбор по полным статьям не выбрал правил или исключений; итоговая оценка не выполнена.",
    "required_article_outside_scope": "Для оценки нужна статья вне найденного набора; требуется дополнительный поиск норм.",
    "evidence_pass_failed": "Ответ на предварительный отбор по статьям не получен или не прошёл проверку.",
    "synthesis_exceeds_budget": "Совместная оценка всех выбранных правил и исключений не поместилась в запрос; итог не получен.",
    "invalid_synthesis": "Не получена проверяемая совместная оценка правил и исключений.",
    "foreign_assessment_id": "Ответ модели содержал неизвестный фрагмент. Полнота проверки не подтверждена.",
    "required_article_limit_exceeded": "Набор дополнительно необходимых статей превышает допустимый предел. Нужен отдельный поиск норм.",
    "required_article_unavailable": "Дополнительно необходимая статья отсутствует либо непригодна для цитирования в этом снимке.",
    "scope_expansion_limit": "Достигнут предел расширения набора статей. Оценка остаётся неполной.",
}


def audit_message(code):
    return AUDIT_MESSAGES.get(code, "Ограничение источника требует проверки." if re.fullmatch(r"[a-z_]+", str(code)) else str(code))


def evidence_scope_message(scope):
    selected = "Выбранные статьи: " + ", ".join(map(str, scope.get("selected_articles", []))) + ". "
    if scope.get("method") == "full_article_passes_then_selected_paragraph_synthesis":
        passes = f'Полные статьи: проходов {scope.get("passes_completed", 0)} из {scope.get("passes_planned", 0)}. '
        final = "Совместная оценка использует выбранные фрагменты правил и исключений." if scope.get("state") == "completed" else "Совместная оценка не завершена."
        return selected + passes + final
    return selected + ("Полные статьи переданы в совместный запрос; ответ проверен." if scope.get("state") == "completed" else "Совместный запрос по полным статьям запланирован; проверяемый итог не получен.")


def public(value):
    if isinstance(value, dict):
        return {key: public(item) for key, item in value.items() if not key.startswith("_")}
    if isinstance(value, list):
        return [public(item) for item in value]
    return value


def citation_text(document, source_ids):
    spans = {s["id"]: s for s in document.get("spans", [])}
    values = []
    for identifier in source_ids:
        s = spans.get(identifier)
        if s:
            values.append(f'{s.get("file_name", "Документ")}, стр. {s["page"]}, {"п. " + s["clause"] if s.get("clause") else "без номера пункта"}: «{s["text"]}»')
    return values


def _used_norms(items):
    return {ref if isinstance(ref, str) else ref.get("id", "")
            for item in items for ref in item.get("legal_refs", []) if isinstance(ref, (str, dict))}


def _legal_sections(pack, used):
    pack = pack or {}
    sections = [("text", f'{pack.get("title", "Пакет не сохранён")}. Версия: {pack.get("version", "—")}. Статус: {pack.get("review_status", "unavailable")}. Получено: {pack.get("retrieved_at", "—")}.')]
    if pack.get("review_notes"):
        sections.append(("text", pack["review_notes"]))
    for norm in pack.get("norms", []):
        if norm.get("id") not in used:
            continue
        sections.append(("subheading", str(norm.get("article", norm.get("id", "Норма")))))
        sections.append(("text", f'Идентификатор: {norm.get("id", "—")}. Статус: {norm.get("status", "unavailable")}; действует с: {norm.get("valid_from") or "не подтверждено"}; проверено: {norm.get("verified_at") or "не подтверждено"}.'))
        if norm.get("text"):
            sections.append(("quote", norm["text"]))
        sections.append(("text", str(norm.get("source_url", ""))))
        if norm.get("summary"):
            sections.append(("text", norm["summary"]))
    missing = used - {norm.get("id") for norm in pack.get("norms", [])}
    for identifier in sorted(missing):
        sections.append(("text", f"Правовой источник {identifier}: текст в сохранённом пакете отсутствует."))
    return sections


def _message_sections(messages):
    sections = []
    for message in messages:
        sections.extend([("subheading", message.get("question", "")), ("text", message.get("answer", ""))])
        for citation in message.get("citations", []):
            sections.append(("quote", f'{citation.get("file_name", "Документ")}, стр. {citation.get("page", "?")}, п. {citation.get("clause") or "без номера"}: {citation.get("text", "")}'))
        for identifier in sorted(_used_norms([message])):
            sections.append(("text", "Правовая ссылка ответа: " + identifier))
    return sections


def _edit_sections(edit):
    proposed = edit.get("custom_text") if edit.get("status") == "custom" else edit.get("proposed")
    proposed = proposed or ""
    original = edit.get("original") or ""
    sections = [("text", "Статус: " + edit.get("status", "proposed")), ("quote", "Было: " + original),
                ("text", "Предлагается: " + proposed), ("text", edit.get("rationale") or "")]
    if proposed:
        # Recompute for custom and legacy edits, never trust stale diff metadata.
        changes = describe_edit_changes(original, proposed)
        sections.append(("text", changes["notice"]))
        for segment in changes["segments"]:
            if segment["kind"] != "equal":
                label = "Добавлено: " if segment["kind"] == "added" else "Удалено: "
                sections.append(("quote", label + segment["text"]))
    return sections


def _secondary_publisher_url(snapshot):
    crosscheck = snapshot.get("crosscheck")
    url = crosscheck.get("url") if isinstance(crosscheck, dict) else None
    if not isinstance(url, str) or any(ord(char) < 32 for char in url) or "\\" in url:
        return None
    try:
        parsed = urlsplit(url)
        return url if parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password else None
    except ValueError:
        return None


def _clause_audit_sections(audit):
    if not audit:
        return [("heading", "Каждый пункт · ТК РФ"), ("text", "Пункты ещё не проверены по снимку ТК РФ.")]
    labels = {"structural": "Заголовок · учтён", "unreviewed": "Не проверено", "possible_conflict": "Возможное противоречие",
              "no_conflict_found_in_reviewed_norms": "В проверенных нормах противоречие не найдено",
              "needs_documents": "Нужны документы", "needs_source_confirmation": "Нужно уточнить исходный текст", "not_applicable": "Норма неприменима"}
    c, s = audit.get("counts", {}), audit.get("snapshot", {})
    context = audit.get("context") or {}
    sections = [("heading", "Каждый пункт · ТК РФ"),
                ("text", f'Модель: {context.get("model") or "не указана"}. Провайдер: {context.get("provider") or "не указан"}. Редакция исходного текста: {context.get("source_revision") or audit.get("source_revision") or "не указана"}.'),
                ("text", f'Всего фрагментов: {c.get("total", 0)}. Проверено пунктов: {c.get("processed", 0)} из {c.get("substantive", 0)}. Не проверено: {c.get("unreviewed", 0)}. Возможных противоречий: {c.get("conflicts", 0)}. Нужны документы: {c.get("needs_documents", 0)}.'),
                ("text", f'Источник сообщает редакцию {s.get("edition_date") or "не установлена"}; оценка на {s.get("assessment_date") or "не указана"}. Актуальность официально не удостоверена. Редакция действует с {s.get("effective_from")}; следующая известная редакция — с {s.get("effective_until_exclusive")}. Новые изменения могли появиться раньше; свежесть источника проверяется отдельно. Источник получен: {s.get("source_checked_at") or s.get("fetched_at") or "не указано"}; возраст {s.get("source_age_days", "не установлен")} дн., обновление не реже {s.get("freshness_max_age_days") or 7} дней. SHA256 снимка: {s.get("content_hash", "—")}.'),
                ("text", "Это оценка модели в пределах найденных норм, не подтверждение соответствия всему ТК РФ. Цитаты подтверждают источник, а не юридический вывод.")]
    if audit.get("stale"):
        sections.append(("text", "Предыдущая проверка устарела: нужен повторный анализ текущего текста и контекста."))
    sections.extend(("text", limit) for limit in audit.get("limitations", []))
    sections.extend(("text", limit.get("message", "")) for limit in audit.get("legal_review_limitations", []))
    if audit.get("errors"):
        sections.append(("text", "Некоторые ответы модели не прошли проверку. Полнота проверки не подтверждена."))
    for item in audit.get("items", []):
        sections.extend([("subheading", f'{item.get("label", "Фрагмент")} · {labels.get(item.get("status"), "Не проверено")}'), ("quote", item.get("text", ""))])
        if item.get("has_possible_conflict") and item.get("status") != "possible_conflict":
            sections.append(("text", "В рассмотренной части найдено возможное противоречие; остальная проверка не завершена."))
        sections.extend(("text", value) for value in item.get("document_dependencies", []))
        sections.extend(("text", evidence_scope_message(scope)) for scope in item.get("evidence_scope", []))
        for anchor in item.get("anchors", []):
            sections.append(("text", f'Источник: {anchor.get("source_id")}; файл {anchor.get("file_id")}, страница {anchor.get("page")}, редакция {anchor.get("span_revision")}.'))
        for assessment in item.get("assessments", []):
            sections.extend([("text", "Оценка модели: " + assessment.get("explanation", "")),
                             ("text", "Краткое объяснение может не перечислять все условия и исключения числовых пределов. Список выделенных фрагментов не является исчерпывающим; применимость требует отдельной проверки."),
                             ("quote", assessment.get("contract_quote", ""))])
            candidates = assessment.get("exception_evidence", [])
            candidate_keys = {(str(norm.get("article")), norm["paragraph_id"]) for norm in candidates if isinstance(norm.get("paragraph_id"), str)}
            cited_keys = {(str(norm.get("article")), norm["paragraph_id"]) for norm in assessment.get("evidence", []) if isinstance(norm.get("paragraph_id"), str)}
            refs = [(norm, (str(norm.get("article")), norm.get("paragraph_id")) in candidate_keys) for norm in assessment.get("evidence", [])]
            refs.extend((norm, True) for norm in candidates if (str(norm.get("article")), norm.get("paragraph_id")) not in cited_keys)
            for norm, candidate in refs:
                if candidate:
                    sections.append(("text", "Условия и возможные исключения · кандидат; применимость не установлена."))
                sections.extend([("text", f'Статья {norm.get("article")} · {norm.get("title", "ТК РФ")}; SHA256: {norm.get("sha256", "—")}'), ("quote", norm.get("quote", "")), ("text", norm.get("url", ""))])
                secondary = _secondary_publisher_url(s)
                if secondary:
                    sections.extend([("text", "Другой издатель · источник сверки (HTTPS): " + secondary),
                                     ("text", f'В оглавлении выберите статью {norm.get("article")}. Неофициальная публикация; сверка текстов не удостоверяет актуальность.')])
        sections.extend(("text", audit_message(code)) for code in item.get("errors", []))
    return sections


def export_report(document: dict, fmt: str) -> tuple[bytes, str]:
    d = public(present_source_coverage(document))
    if fmt == "json":
        # Escaping preserves legacy invalid Unicode exactly without creating an
        # invalid UTF-8 export. Human-readable formats visibly replace it below.
        return json.dumps(d, ensure_ascii=True, indent=2).encode("utf-8"), "application/json"
    sections: list[tuple[str, str]] = [("title", "Пункт · отчёт по договору"), ("text", d["title"]),
                                     ("text", f'Версия {d["version"]}. Документ обновлён: {d.get("updated_at") or "дата не указана"}. Режим: {d.get("analysis", {}).get("mode", "не выполнен")}.'),
                                     ("heading", "Состав отчёта"),
                                     ("text", "Условия, базовые замечания и решения, предложения правок, вопросы, ответы локального сервиса и сохранённая история. Включает личные заметки; проверьте их перед передачей файла."),
                                     ("text", "Основной сохранённый отчёт ТК РФ: " + ("включён." if d.get("clause_audit") else "не сохранён.")),
                                     ("text", "Другие варианты ТК РФ, отдельный отчёт Sol и его чат не входят. Выбор отчёта на экране не меняет состав этого файла.")]
    if d.get("synthetic"):
        sections.append(("text", "Синтетический учебный пример."))
    sections.append(("heading", "Ограничения проверки"))
    warnings = review_warnings(d)
    if not warnings:
        warnings = ["Автоматические замечания требуют проверки с учётом обстоятельств и применимой редакции норм."]
    sections.extend(("text", str(x)) for x in warnings)
    sections.extend(_clause_audit_sections(d.get("clause_audit")))
    sections.append(("heading", "Условия"))
    for field in d.get("fields", []):
        value = field.get("value")
        if isinstance(value, (dict, list)):
            value = json.dumps(value, ensure_ascii=False)
        sections.append(("text", f'{field.get("label", field.get("key"))}: {value or "не найдено"} [{field.get("status", "")}]'))
        sections.extend(("quote", c) for c in citation_text(d, field.get("source_ids", [])))
    sections.append(("heading", "Базовые замечания и решения"))
    for f in d.get("findings", []):
        sections.append(("subheading", f'{f["title"]} · {f.get("severity", "")} · {f.get("status", "open")}'))
        sections.extend(("text", str(f.get(key, ""))) for key in ("explanation", "action") if f.get(key))
        sections.extend(("quote", c) for c in citation_text(d, f.get("source_ids", [])))
        if f.get("note"):
            sections.append(("text", "Заметка пользователя: " + f["note"]))
        for norm in f.get("legal_refs", []):
            sections.append(("text", "Правовая ссылка: " + str(norm)))
    sections.append(("heading", "Предложения изменений"))
    sections.append(("text", "Это отчёт с предложениями. Исходный документ не изменён; файл не является Word Track Changes."))
    for edit in d.get("suggestions", []):
        sections.extend(_edit_sections(edit))
    sections.append(("heading", "Вопросы контрагенту"))
    sections.extend(("text", str(q)) for q in d.get("questions", []))
    if d.get("notes"):
        sections.extend([("heading", "Ожидания и заметки пользователя"), ("text", d["notes"])])
    sections.append(("heading", "Вопросы по документу · ответы локального сервиса"))
    sections.extend(_message_sections(d.get("messages", [])))
    pack = d.get("legal_snapshot", {})
    sections.append(("heading", "Правовые источники и редакция"))
    used = _used_norms([*d.get("findings", []), *d.get("messages", []), *d.get("suggestions", [])])
    sections.extend(_legal_sections(pack, used))
    if d.get("review_history"):
        sections.append(("heading", "История решений до изменения контекста"))
        for review in d["review_history"]:
            sections.append(("subheading", f'{review["at"]}: {review["reason"]}; сторона {review["party"]}; редакция текста {review["source_revision"]}.'))
            if review.get("clause_audit"):
                sections.extend(_clause_audit_sections(review["clause_audit"]))
            for f in review.get("findings", []):
                sections.append(("text", f'{f.get("title", "Замечание")}: {f.get("status", "open")}. {f.get("note") or ""}'))
            for s in review.get("suggestions", []):
                sections.extend(_edit_sections(s))
            if review.get("messages"):
                sections.append(("subheading", "Ответы до изменения контекста"))
                sections.extend(_message_sections(review["messages"]))
            sections.append(("subheading", "Правовые источники этой записи истории"))
            history_used = _used_norms([*review.get("findings", []), *review.get("messages", []), *review.get("suggestions", [])])
            sections.extend(_legal_sections(review.get("legal_snapshot"), history_used))
    sections = export_sections(sections)
    if fmt == "html":
        tags = {"title": "h1", "heading": "h2", "subheading": "h3", "text": "p", "quote": "blockquote"}
        body = "\n".join(f'<{tags[k]}>{html.escape(v)}</{tags[k]}>' for k,v in sections)
        text = '<!doctype html><html lang="ru"><meta charset="utf-8"><title>Пункт · отчёт</title><style>body{font:16px/1.6 system-ui;max-width:900px;margin:48px auto;padding:0 24px;color:#172c34}blockquote{border-left:3px solid #507c79;padding-left:16px;color:#40575b}p,blockquote{white-space:pre-wrap}h2{margin-top:40px}</style><main>' + body + '</main></html>'
        return text.encode("utf-8"), "text/html; charset=utf-8"
    if fmt != "docx":
        raise ValueError("Неизвестный формат экспорта.")
    from docx import Document
    from docx.shared import Pt
    output = Document()
    output.styles["Normal"].font.name = "Arial"
    output.styles["Normal"].font.size = Pt(10)
    for kind, value in sections:
        if kind == "title":
            output.add_heading(value, 0)
        elif kind in {"heading", "subheading"}:
            output.add_heading(value, 1 if kind == "heading" else 2)
        else:
            output.add_paragraph(value, style="Quote" if kind == "quote" else None)
    stream = io.BytesIO()
    output.save(stream)
    return stream.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _brief_references(document: dict, source_ids: list[str]) -> str:
    """Compact, verifiable addresses instead of repeating every long quotation."""
    sources = {s["id"]: s for s in document.get("spans", [])}
    references = []
    for identifier in dict.fromkeys(source_ids):
        source = sources.get(identifier)
        if source is None:
            continue
        clause = "п. " + str(source["clause"]) if source.get("clause") else "без номера пункта"
        address = f'{source.get("file_name", "Документ")}, {clause}, стр. {source.get("page", "?")}'
        if address not in references:
            references.append(address)
    return "; ".join(references)


def export_brief(document: dict, fmt: str = "txt") -> tuple[bytes, str]:
    """Export the user's personal review, deliberately excluding chats/history.

    The report is explicitly personal: notes and decisions are included. No
    permission to share it or judgment about signing a contract is implied.
    """
    if fmt not in {"txt", "html", "docx", "json"}:
        raise ValueError("Неизвестный формат личной сводки.")
    brief = build_brief(document)
    if fmt == "json":
        return json.dumps(brief, ensure_ascii=True, indent=2).encode("utf-8"), "application/json"
    counts = brief["counts"]
    sections = [("title", "Пункт · личная сводка"), ("text", brief["title"]),
                ("text", "Личный итог: ваши записи и решения по базовым замечаниям."),
                ("text", f'{brief["profile_label"]} · версия {brief["version"]} · сторона: {brief["party_label"]}'),
                ("text", f'Документ обновлён: {brief["updated_at"] or "дата не указана"}.'),
                ("text", "Для себя. Включает личные заметки и решения пользователя."),
                ("text", "Чаты и история не входят в личный итог. Проверьте личные записи перед передачей файла."),
                ("text", f'Базовых замечаний: {counts["total"]}. Решение отмечено по базовым замечаниям: {counts["reviewed"]}. Открыто или требует обсуждения: {counts["outstanding"]}.')]
    reports = brief["scope"]["available_reports"]
    sections.append(("text", "Отдельные отчёты: Sol — " + ("доступен" if reports["sol"] else "не сохранён")
                     + "; ТК РФ — " + ("доступен" if reports["tk"] else "не сохранён")
                     + ". Их выводы и решения не входят в личный итог. Наличие отчёта не подтверждает его свежесть или полноту проверки."))
    if counts["total"] and counts["reviewed"] == counts["total"]:
        sections.append(("text", "Решения отмечены по всем базовым замечаниям. Это не означает завершение других проверок или обсуждений."))
    if brief["synthetic"]:
        sections.append(("text", "Синтетический учебный пример."))
    sections.append(("heading", "Главные условия"))
    if not brief["highlights"]:
        sections.append(("text", "Условия ещё не извлечены."))
    for field in brief["highlights"]:
        status = "" if field["status"] == "found" else " — " + FIELD_STATUS.get(field["status"], field["status"])
        sections.append(("text", f'{field["label"]}: {field["value"]}{status}'))
        if field["detail"]:
            sections.append(("detail", field["detail"]))
        reference = _brief_references(document, field["source_ids"])
        if reference:
            sections.append(("reference", reference))
    sections.append(("heading", "Базовые замечания и мои решения"))
    if not brief["findings"]:
        sections.append(("text", "Выполненные базовые проверки не выявили замечаний. Это не подтверждает безопасность договора."))
    for finding in brief["findings"]:
        sections.append(("subheading", finding["title"]))
        sections.append(("text", "Моё решение: " + finding["status_label"]))
        if finding["explanation"]:
            sections.append(("text", finding["explanation"]))
        if finding["status"] == "discuss" and finding["action"]:
            sections.append(("text", "Вопрос контрагенту: " + finding["action"]))
        if finding["note"]:
            sections.append(("text", "Моя заметка: " + finding["note"]))
        reference = _brief_references(document, finding["source_ids"])
        if reference:
            sections.append(("reference", reference))
    if brief["questions"]:
        sections.append(("heading", "Что уточнить"))
        sections.extend(("text", f"{index}. {question}") for index, question in enumerate(brief["questions"], 1))
    if brief["notes"]:
        sections.extend((("heading", "Мои заметки"), ("text", brief["notes"])))
    sections.append(("heading", "Что учесть при чтении"))
    mode = {"rules": "извлечение и заданные правила", "hybrid": "правила и локальная модель",
            "llm": "локальная модель"}.get(brief["mode"], brief["mode"])
    sections.append(("text", "Режим анализа: " + str(mode) + "."))
    sections.append(("text", "Семантическая проверка полного комплекта: " + ("выполнена." if brief["semantic_complete"] else "не завершена.")))
    sections.extend(("text", limit) for limit in brief["limits"])
    sections.append(("text", "Адреса относятся к сохранённой копии для чтения. Для DOCX нумерация страниц может отличаться от Word. Решения и заметки отражают выбор пользователя, а не юридическое заключение."))
    sections = export_sections(sections)
    if fmt == "txt":
        text = "\n\n".join(value if kind not in {"reference", "detail"} else "  " + value for kind, value in sections)
        return (text + "\n").encode("utf-8"), "text/plain; charset=utf-8"
    if fmt == "html":
        tags = {"title": "h1", "heading": "h2", "subheading": "h3", "text": "p", "detail": "p", "reference": "p"}
        body = "\n".join(f'<{tags[kind]} class="{kind}">{html.escape(value)}</{tags[kind]}>' for kind, value in sections)
        text = '<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Пункт · личная сводка</title><style>body{font:16px/1.6 system-ui;max-width:800px;margin:40px auto;padding:0 24px;color:#20342e}h1{font-size:28px}h2{margin-top:32px;font-size:20px}h3{font-size:16px;margin-bottom:4px}p{white-space:pre-wrap;margin:6px 0}.reference,.detail{color:#52665d;font-size:13px}.reference{margin-bottom:16px}@media print{body{margin:0;max-width:none}h2,h3{break-after:avoid}p{orphans:3;widows:3}}</style></head><body><main>' + body + '</main></body></html>'
        return text.encode("utf-8"), "text/html; charset=utf-8"
    from docx import Document
    from docx.shared import Pt
    report = Document()
    report.styles["Normal"].font.name = "Arial"
    report.styles["Normal"].font.size = Pt(10)
    for kind, value in sections:
        if kind == "title":
            report.add_heading(value, 0)
        elif kind in {"heading", "subheading"}:
            report.add_heading(value, 1 if kind == "heading" else 2)
        else:
            paragraph = report.add_paragraph(value)
            if kind in {"reference", "detail"}:
                for run in paragraph.runs:
                    run.font.size = Pt(8)
    stream = io.BytesIO()
    report.save(stream)
    return stream.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
