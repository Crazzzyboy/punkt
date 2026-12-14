# «Пункт»: архитектура

Состояние на 13.12.2026. Сквозной путь «загрузить → разобрать → спросить → скачать DOCX» работает на Windows 11 (Python 3.12.10) без модели и с моделью. Разбор правилами готов сразу, после него модель в фоне уточняет ключевые условия (раздел 18) и ищет риски по темам (раздел 21). Запуск и проверка для читателя: [README.md](../README.md).

## 1. Раскладка

| Путь | Что это | Раздел |
|---|---|---|
| `app/` | модуль чтения файлов (PDF, DOCX, TXT, сканы через Tesseract), правил условий и замечаний (`app/analysis.py`), защит текста модели (`_safe_model_text`, `_numeric_claims_supported` и др.), хранилища SQLite и экспорта отчётов (DOCX/HTML/JSON); подробный интерфейс `app/static` | 2 |
| `punkt_v2/` | сервер, разбор, граф вопроса, поиск, шаги модели | |
| `punkt_v2/settings.py` | настройки из переменных окружения `PUNKT_V2_*` и значения по умолчанию | 6 |
| `punkt_v2/model_boundary.py` | граница модели: облако только для открытых данных и списка владельца, приём ответа, заглушка | 6 |
| `punkt_v2/models.py` | адаптеры `ChatOpenAI` (AITunnel, Neural Deep) и `ChatOllama` за `StructuredModel` | 17 |
| `punkt_v2/qa_schemas.py` | Pydantic: схема ответа модели и ответа API | 5 |
| `punkt_v2/qa_graph.py` | граф LangGraph вопроса; подмешивает пункты по теме вопроса к выдаче поиска | 4, 19, 20 |
| `punkt_v2/api.py`, `__main__.py` | FastAPI и запуск uvicorn; простой интерфейс `punkt_v2/static` на `/`, подробный `app/static` на `/classic` | 3, 12 |
| `punkt_v2/runtime.py`, `jobs.py`, `documents.py`, `locking.py` | состояние сервера, очередь разбора и фоновые шаги модели, вид документа, замок каталога | 12, 18 |
| `punkt_v2/convert.py` | приём ODT, RTF, DOC и Pages через LibreOffice | 14 |
| `punkt_v2/scan_prep.py` | подготовка скана или фото к распознаванию: выравнивание, снятие тени, 300 dpi | 9, 12 |
| `punkt_v2/segment.py` | нарезка фрагментов по пунктам, сноски, колонтитулы PDF | 15 |
| `punkt_v2/retrieval.py` | поиск e5 (по умолчанию) и поиск по словам (legacy, BM25 из `app/retrieval.py`) | 7, 16 |
| `punkt_v2/fields.py` | условия договора моделью с проверкой кодом | 18 |
| `punkt_v2/risks.py` | риски моделью по темам из кода | 21 |
| `punkt_v2/legal_words.py` | правовые слова в тексте модели: слово из пункта можно, оценку нельзя | 22 |
| `punkt_v2/traces.py` | локальные трассы JSONL и просмотрщик | 8, 13 |
| `punkt_v2/static/` | простой интерфейс (`simple.js`) | 18, 21 |
| `requirements-v2.txt`, `requirements-v2-e5.txt` | зависимости сверх `requirements.lock` (LangGraph, LangChain, `tzdata`, OpenCV для подготовки сканов); пакеты поиска e5 | 10, 16 |
| `tests_v2/` | тесты Python: 350 (на 13.12.2026 на Windows 349 прошли, 1 пропущен: только для POSIX). Тесты модулей `app/`, которыми пользуется сервер: `tests/`, на Windows 639 прошли и 3 не рассчитаны на эту систему (раздел 9). Тесты интерфейса: `scripts/test-drafts.cjs` 17, `scripts/test-frontend.cjs` 530, `scripts/test-quality-ui.cjs` 11, `scripts/test-simple-ui.cjs` 14, все зелёные. Те же проверки и сборку пакета запускает `.github/workflows/ci.yml` | |

Запуск и тесты (из корня репозитория):

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r <lock без хэшей + colorama>   # см. раздел 9
.venv\Scripts\python -m pip install -r requirements-v2.txt
.venv\Scripts\python -m pip install -r requirements-v2-e5.txt   # поиск e5 (раздел 16); без него работает поиск по словам
.venv\Scripts\python -m punkt_v2                    # http://127.0.0.1:8790/ (подробный интерфейс: /classic), модель Ollama
$env:PUNKT_V2_PROVIDER='dev_cloud'; $env:PUNKT_V2_MODEL='qwen3.5-9b'; .venv\Scripts\python -m punkt_v2  # облако (раздел 17)
.venv\Scripts\python -m pytest -q tests_v2
$env:PUNKT_READING_FONT='C:\Windows\Fonts\arial.ttf'; .venv\Scripts\python -m pytest -q tests   # раздел 9
node scripts/test-drafts.cjs; node scripts/test-frontend.cjs; node scripts/test-quality-ui.cjs; node scripts/test-simple-ui.cjs
.venv\Scripts\python -m punkt_v2.qa_graph          # печать схемы графа (mermaid)
```

Тесты запускать через `python -m pytest` из корня репозитория: так в `sys.path` попадают и `app`, и `punkt_v2`.

## 2. Что берётся из модуля `app/`, что своё в `punkt_v2`

Правило: чистые модули `app/` (без POSIX-вызовов и без глобального состояния) `punkt_v2` **импортирует**, а не копирует. Python-код `app/` используется как есть; где поведение нужно другое, `punkt_v2` работает поверх него: нарезка по пунктам после парсера (раздел 15), подготовка сканов до парсера, приведение записи чисел перед проверкой (раздел 20), своя проверка правовых слов (раздел 22).

| Модуль | Как используется | Зачем |
|---|---|---|
| `app/parsing.py` (`parse_file`) | импорт | чтение PDF, DOCX, TXT, сканов, страницы и координаты; на Windows нужен шрифт (раздел 9) |
| `app/exporting.py` (`export_report`, `export_brief`) | импорт | DOCX/HTML/JSON отчёта, «Мой итог» |
| `app/chat_scope.py` | импорт | область файлов до поиска и проверка цитат после ответа |
| `app/source_coverage.py`, `app/brief.py` | импорт | предупреждения о неполном чтении, сводка условий |
| `app/retrieval.py` | импорт | поиск по словам (legacy): BM25 со стеммером и синонимами, запасной поиск |
| `app/analysis.py` | импорт отдельных функций | правила условий и рисков (`analyse_document`), защиты ответа (разделы 4 и 6), откат `_extractive_answer` |
| `app/storage.py` (`Store`, SQLite) | импорт | хранилище документов; POSIX-вызовов нет |
| `app/llm.py` | только `LocalLLM.health()` | проверка Ollama перед вызовом (раздел 6); сам вызов модели идёт через LangChain в `punkt_v2/models.py` |
| `app/tk_corpus.py` | только в `scripts/refresh_tk_corpus.py` | обновление снимка ТК РФ `data/legal/tk_corpus.json`, по которому сверены правовые опоры `punkt_v2/risks.py`; сервер его не загружает |

Своё в `punkt_v2`: сервер `api.py` (адреса по контракту раздела 3), очередь `jobs.py` («прочитать → нарезать → индекс e5 → правила», затем шаги модели), замок каталога данных `locking.py` (раздел 9).

## 3. Контракт API для интерфейсов

Оба интерфейса, простой (`punkt_v2/static`, адрес `/`) и подробный (`app/static`, адрес `/classic`, скрипты `drafts.js`, `ux.js`, `app.js`), работают с одним API. Ниже адреса на пути «загрузить → дождаться разбора → спросить → выгрузить DOCX». Все изменяющие запросы шлют заголовок `X-CSRF-Token` из `/api/health`; при 403 с `code: "csrf"` интерфейс перечитывает токен и повторяет запрос один раз. Ошибки: JSON `{"detail": ..., "code": ...}` или `{"detail": {"code", "message"}}`.

| # | Метод и адрес | Что шлёт интерфейс | Что ждёт в ответе | Обработчик в `punkt_v2/api.py` |
|---|---|---|---|---|
| 1 | `GET /api/health` | ничего | `csrf_token`, `engine: "v2"`, `mode` (`rules` даёт зелёный «Базовый разбор»), `model`, `model_available`, `model_check`, `model_error`, `fields_model`, `risks_model`, `retriever`, `ocr`, `limits{max_file_mb,max_files,max_request_mb,max_documents}`, `preview` | `health` |
| 2 | `GET /api/documents` | ничего | `{"documents": [...]}`: `id,title,created_at,updated_at,version,parent_id,profile,party,status,stage,synthetic,file_count,finding_count`. **Ошибка здесь ломает запуск подробного интерфейса** | `documents` → `doc_summary` (`documents.py`) |
| 3 | `GET /api/legal`, `GET /api/settings` | ничего | при запуске через `allSettled`: отказ не ломает интерфейс. Правовая база: `review_status: "unavailable"`; настройки только для чтения | `legal`, `read_settings` |
| 4 | `POST /api/documents` (multipart) | `files` (1–12), `profile`, `party`, `operation_id`; для новой редакции `parent_id` | 202 и документ целиком (как п. 6) | `upload_documents` |
| 4а | `POST /api/samples/{employment\|services}` | ничего | 202 и документ | `sample`; удобно для демо |
| 5 | `GET /api/documents/{id}` с `If-None-Match` | ETag прошлого ответа | 200 + `ETag` или 304. Опрос идёт, пока `status` ∈ `queued, parsing, analyzing, cancelling` (простой интерфейс опрашивает и пока шаг модели `pending`, раздел 18); конец: `ready`, `partial`, `error`, `cancelled` | `document` → `present_document` (`documents.py`) |
| 6 | (тело документа) | | поля, которые читает интерфейс: `id, status, stage, progress, source_revision, files[]{id,name,pages,…}, spans[]{id,text,clause,page,file_id,…,text_reviewed}, title, profile, party, version, synthetic, fields, findings[], suggestions[], analysis{fields_model,risks_model,…}, brief, messages[], notes, questions, chat_draft, edit_tokens{title,profile,party,notes,questions,chat_draft}, updated_at, created_at, run_id, error_code, processing_started_at, coverage, legal_snapshot`. Для скрытых экранов: `sol_report: null`, `sol_messages: []`, `clause_audit` и `clause_audit_variants` отсутствуют | |
| 7 | `PATCH /api/documents/{id}` | **перед каждым вопросом**: `{"chat_draft": {question, selection, source_revision, client_request_id}, "expected": {"chat_draft": <токен>}}` | документ с новыми `chat_draft` и `edit_tokens.chat_draft`; 409 `edit_conflict` при чужой правке | `patch_document` |
| 8 | `POST /api/documents/{id}/ask` | `{question, client_request_id}`; при выделении ещё `selection{source_ids,text}` и `source_revision` | ответ (схема `qa_schemas.Answer`): `id, question, answer, citations[]{source_id,text,clause,page,file_name}, mode (llm\|extractive\|unavailable), limitations[]`, плюс `source_scope, source_revision, client_request_id, model, provider, retriever, trace_id`. Ответ **сохраняется** в `messages` документа: интерфейс показывает историю из документа. Повтор с тем же `client_request_id` возвращает сохранённый ответ | `ask` |
| 9 | `POST /api/documents/{id}/cancel` | ничего | документ со `status: "cancelling"` | `cancel` |
| 10 | `GET /api/documents/{id}/files/{file_id}/pages/{n}.png`, `…/original` | ссылка | картинка страницы, исходный файл; нужны, чтобы показать цитату на странице | `page_image`, `original` |
| 11 | `GET /api/documents/{id}/export?format=docx\|html\|json` и `?view=brief&format=docx\|html\|txt` | ссылка | файл, `Content-Disposition: attachment; filename="punkt-report-v{version}.docx"` | `export` → `export_report` / `export_brief` |
| 12 | `POST /api/documents/{id}/spans/{span_id}/confirm`, `POST /api/documents/{id}/ocr-review` | `source_revision` (и `expected_revision` у фрагмента, необязательный `file_id` у всего документа) | документ с подтверждённым распознанным текстом (раздел 20) | `confirm_span`, `review_ocr` |

Неготовые разделы подписаны «Скоро» в самом подробном интерфейсе: `app/static/app.js` смотрит на `engine: "v2"` в `/api/health` и отключает вкладки аудита по ТК, Sol и правок (`SOON_TABS`), кнопку «Предложить правку», «Спросить о фрагменте», исправление распознанного текста, добавление файлов к договору и смену настроек модели (список в разделе 11). Адреса этих разделов (`/clause-audit*`, `/sol-*`, `/suggestions*`, `PATCH /spans/*`, `PATCH /api/settings`) и любой другой неизвестный `/api/*` отвечают 501 `not_in_v2`; в обычной работе интерфейс их не вызывает. Решения и заметки к замечаниям в `/classic` работают через `PATCH /api/documents/{id}/findings/{finding_id}` (раздел «Адреса» в разделе 12).

## 4. Граф вопроса (LangGraph)

Файл `punkt_v2/qa_graph.py`. Это AI workflow из лекции 4: порядок шагов и все развилки решает код, модель заполняет один шаг. Агентом граф не является (рецензия архитектуры: агента в продукте не держать).

Схема скомпилированного графа (`python -m punkt_v2.qa_graph`, то есть `build_qa_graph(StubModel()).get_graph().draw_mermaid()`):

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	scope(scope)
	retrieve(retrieve)
	ask_model(ask_model)
	verify(verify)
	compose(compose)
	extract(extract)
	finalize(finalize)
	__end__([<p>__end__</p>]):::last
	__start__ --> scope;
	ask_model -.-> extract;
	ask_model -.-> verify;
	compose --> finalize;
	extract --> finalize;
	retrieve -.-> ask_model;
	retrieve -.-> extract;
	scope -.-> __end__;
	scope -.-> retrieve;
	verify -.-> compose;
	verify -.-> extract;
	finalize --> __end__;
	ask_model -.-> ask_model;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

Пунктир: условное ребро. Точные стрелки получаются потому, что функции рёбер помечены `Literal[...]`; без этого LangGraph рисует ребро в каждый узел (предупреждение в документации `add_conditional_edges`).

| Узел | Что делает | Защита (модуль `app/` или `punkt_v2`) |
|---|---|---|
| `scope` | какие файлы и фрагменты можно использовать; подтверждённый распознанный текст помечается `quality=reviewed` (раздел 20) | `capture_source_scope` (`app/chat_scope.py:11`), `confirmed_view` |
| `retrieve` | поиск фрагментов (e5 или по словам, раздел 16), подмешивание пунктов по теме; решает, можно ли звать модель | `retrieve_spans` (`app/retrieval.py:86`) или `E5Search`, фильтр `_INJECTION`, запрет модели при неподтверждённом распознавании и спорной сумме (`ocr_unconfirmed`, `money_conflict`, раздел 19) |
| `ask_model` | вызов модели по схеме с ID найденных фрагментов; перед вызовом проверка «облако только для открытых данных» | `_alias_sources` (`app/analysis.py:698`), промпт из `answer_question` (`:1047`) |
| `verify` | проверка текста модели кодом | `model_text_supported`: `_safe_model_text` (`:692`) на приведённой записи чисел (раздел 20), `_monetary_claims_supported` (`:606`), `legal_words_supported` (раздел 22) |
| `compose` | ответ модели + цитаты из хранилища | `_answer` → `_citation` (`:877`, `:872`) |
| `extract` | откат без модели: найденные фрагменты дословно | `_extractive_answer` (`:883`) |
| `finalize` | все цитаты из разрешённой области; версия промпта (`qa-answer-v2.0`) и поиск в ответ | `validate_answer_scope` (`app/chat_scope.py:36`) |

Условные рёбра и куда ведёт каждая ошибка:

| Откуда | Условие | Куда |
|---|---|---|
| `scope` | источники изменились (409), выбран чужой или пустой файл (422/409), нет текста | `END` с `error`: API вернёт этот код, модель не зовём |
| `retrieve` | нет модели (режим правил), поиск пуст, инструкция для ИИ в вопросе, неподтверждённое распознавание, спорная сумма | `extract` |
| `retrieve` | иначе | `ask_model` |
| `ask_model` | ошибка схемы или JSON (`retryable`), попыток < 2 | `ask_model` (один повтор с подсказкой) |
| `ask_model` | обрезан ответ, отказ, лишний вызов инструмента, сеть, любое исключение, облако для закрытого документа, вторая ошибка схемы | `extract` |
| `ask_model` | модель ответила `status: not_found` | `extract` (честный отказ: показываем фрагменты) |
| `ask_model` | ответ по схеме | `verify` |
| `verify` | нет цитат, URL, инструкция, номер пункта или число не из цитат, сумма с чужой оговоркой, правовая оценка | `extract` |
| `verify` | проверка пройдена | `compose` |
| `finalize` | цитата вне области документа | `END` с `error` 502 |

Состояние `QAState`: поле `limitations` с reducer `operator.add`, оговорки копятся со всех узлов и попадают в ответ.

Подмешивание по теме (`TOPICS`, `topic_spans` в `qa_graph.py`): для трудового договора и вопросов про сроки выплаты, размер оплаты (раздел 20), место работы, срок договора, испытательный срок и режим работы узел `retrieve` ставит впереди выдачи поиска до двух фрагментов, которые правила уже нашли по этой теме (заголовки разделов не берутся). Без модели ответ начинается словами «Ближайшие фрагменты договора; прямого условия может не быть», а не «Найдены следующие условия»: отказ «в договоре этого нет» говорит только модель (`status=not_found`).

Чего в графе нет: вопроса по выделенному фрагменту (`selection`, API отвечает 501) и правовых норм (`legal_refs`), см. раздел 11. Сохранение ответа и повтор по `client_request_id` сделаны в API (`punkt_v2/api.py`, `ask`), трассы в разделе 13.

## 5. Схема ответа модели

`punkt_v2/qa_schemas.py: make_answer_schema(aliases)` собирает Pydantic-модель под каждый вопрос (приём из ДЗ 2: `create_model` и `Literal[tuple(...)]`):

| Поле | Тип | Зачем |
|---|---|---|
| `source_ids` | `list[Literal["s1", …, "sN"]]`, до 8 | только ID фрагментов, найденных поиском; в JSON-схеме для модели это `enum` |
| `status` | `Literal["answered", "partial", "not_found"]` | возможность отказаться; `not_found` ведёт в извлечение, а не в выдумку |
| `answer` | `str`, до 2500 знаков | текст без цитат, ссылок и номеров пунктов |

Порядок полей: опора → вердикт → текст (schema-guided reasoning, лекция 4). `extra="forbid"`: лишние поля (например, своя «цитата») отклоняются. Модель видит короткие ID `s1…`, настоящие ID фрагментов знает только код. Текст цитаты, пункт, страницу и имя файла подставляет `_citation` из хранилища, модель их не пишет.

## 6. Граница вызова модели

Файлы `punkt_v2/settings.py`, `punkt_v2/model_boundary.py`, `punkt_v2/models.py`.

| Провайдер | Когда | Куда ходит | Какие документы |
|---|---|---|---|
| `ollama` (по умолчанию, модель `qwen3.5:9b`) | продукт | только `http://127.0.0.1:…` или `[::1]` (`PUNKT_V2_OLLAMA_URL`, по умолчанию `http://127.0.0.1:11434`), проверка `validate_local_url` (`app/config.py:49`) при чтении настроек | любые |
| `dev_cloud` | только разработка и оценка | OpenAI-совместимый сервер (AITunnel или Neural Deep), ключ из окружения или `.env` | только открытые наборы и локальный список владельца |

Как это обеспечено кодом:

1. `PUNKT_V2_PROVIDER=dev_cloud` включается только явно и только с явной `PUNKT_V2_MODEL`. Сервер выбирается `PUNKT_V2_CLOUD=aitunnel|neuraldeep` (по умолчанию `aitunnel`), адреса зашиты в `models.CLOUDS` (произвольный URL из окружения не принимается), ключ `AITUNNEL_KEY` или `NEURAL_DEEP_API_KEY` из окружения или `.env` проекта.
2. `OpenDataRegistry.from_dirs()` при старте считает SHA-256 **содержимого** всех файлов `data/samples`, `data/goszakupki`, `data/labor` и добавляет хэши из локального списка владельца `%LOCALAPPDATA%\punkt-private\cloud_allowlist.txt` (путь меняется `PUNKT_V2_CLOUD_ALLOWLIST`; строка `sha256 комментарий`; нет файла: только открытые наборы; строка не по формату: запуск отказывает). Узел `ask_model` и шаги условий и рисков перед вызовом облачной модели вызывают `open_data_gate`: каждый файл документа (`files[].sha256`, его считает загрузка) должен быть в этом списке, пустой список тоже отказ. Переименованный договор пользователя не пройдёт: сверяется содержимое, а не имя. При отказе модель не вызывается, ответ строится извлечением с оговоркой.
3. При старте `disable_remote_tracing()` выставляет `LANGSMITH_TRACING`, `LANGCHAIN_TRACING`, `LANGSMITH_TRACING_V2`, `LANGCHAIN_TRACING_V2` в `false`: `langsmith` ставится вместе с `langchain-core` и умеет слать трассы в облако.
4. `accept_structured_reply` принимает ответ `with_structured_output(..., include_raw=True)` только если он не обрезан (`done_reason` / `finish_reason` = `length`), без `refusal` и `content_filter`, без лишних вызовов инструментов (в `json_schema` ни одного, в `function_calling` ровно один) и разобран по схеме. Ошибка схемы помечена `retryable`, граф даёт один повтор.

Защиты вызова модели: где они в `app/` и как сделаны в `punkt_v2`.

| Защита | В `app/` | В `punkt_v2` |
|---|---|---|
| только loopback, без пароля, параметров, пути | `app/config.py:49` `validate_local_url` | `Settings.from_env` |
| запрет облачных моделей Ollama (`:cloud` в имени, `remote_host` в `/api/show`) | `app/llm.py:112` `_remote_model`, `app/llm.py:191` `LocalLLM.health` | `models.make_ollama_model`: перед каждым вызовом `LocalLLM(...).health()`; модель не установлена или облачная → `ModelBoundaryError` с кодом из health |
| без прокси и редиректов | `app/llm.py:158` `LocalLLM._request` (`trust_env=False`, `follow_redirects=False`) | `ChatOllama(client_kwargs={"trust_env": False, "follow_redirects": False})`: клиент `ollama` по умолчанию **следует** редиректам и берёт прокси из окружения (проверено по исходнику `ollama/_client.py` 0.6.5); для облака `ChatOpenAI(http_client=httpx.Client(trust_env=False, follow_redirects=False))` |
| явный адрес | | всегда передавать `base_url`: без него клиент берёт `OLLAMA_HOST` из окружения и подставляет `OLLAMA_API_KEY` |
| отказ от обрезанного ответа, tool call, отказа | `app/llm.py:235` `_completion` | `accept_structured_reply` |
| thinking у Qwen выключен | `app/llm.py:245` `payload["think"] = False` | `ChatOllama(reasoning=False)`: передаёт `think=False` (исходник `langchain_ollama/chat_models.py`, 1.2.0) |
| откат без модели при любом сбое | `app/analysis.py:1066` | узел `ask_model` ловит любое исключение → `extract` |
| цитата из источника, проверка чисел и сумм | `app/analysis.py:872`, `:692`, `:606` | узлы `verify`, `compose` |
| область файлов до и после ответа | `app/chat_scope.py:11`, `:36` | узлы `scope`, `finalize` |
| одна генерация за раз (память ноутбука) | `app/llm.py:24` `_GENERATION_LOCK` | `models._OLLAMA_LOCK` |

## 7. Поиск

| Шаг | Где | Решение |
|---|---|---|
| e5 (`intfloat/multilingual-e5-small`) | `punkt_v2/retrieval.py`, `E5Search` | основной поиск по умолчанию (раздел 16) |
| поиск по словам (legacy, BM25) | `app/retrieval.py` (стеммер, синонимы, буст номера пункта) | запасной путь, если e5 недоступен, и по выбору `PUNKT_V2_RETRIEVER=legacy` |
| RRF (слияние BM25 и e5, `k = 60`) | нет в коде | по замеру хуже e5 одного: MRR 0,741 против 0,879 на 42 вопросах |
| реранкер (cross-encoder mmarco) | нет в коде | по всем 42 вопросам разница с e5 в пределах шума (MRR 0,891 и 0,879), на test хуже (0,798 против 0,929), вопрос в 36 раз дольше |

Варианты сравнивались по recall@k и MRR на `data/eval/retrieval_v2.json` (`reports/retrieval_exp_v2.md`): e5 даёт recall@5 0,933 и MRR 0,879 против 0,686 и 0,647 у поиска по словам. На трудовом наборе (18 вопросов) e5 0,786 и 0,836 против 0,679 и 0,628; на втором трудовом наборе (32 вопроса, `reports/labor_2_eval.md`) 0,964 и 0,870 против 0,821 и 0,681. `retrieve` остаётся одним узлом графа: внутри цепочка поиска, снаружи список кандидатов.

## 8. Трейсы

Свой JSONL, наружу ничего. Пишет обработчик колбэков LangChain (`BaseCallbackHandler`, `on_chain_start/end/error`, `on_chat_model_start`, `on_llm_end`). LangGraph сам вызывает его на каждый узел и передаёт `run_id` и `parent_run_id`, так что дерево спанов получается без ручной разметки узлов. Журнал `logs/events.jsonl` в каталоге данных, тот же, куда пишет события `app/observability.py`; только разрешённые поля.

Формат строки (одна строка на завершённый спан):

```json
{"time": "2026-12-08T14:03:11.482Z", "event": "span", "trace_id": "8f3c…(32 hex)", "span_id": "a1b2…(16 hex)",
 "parent_span_id": "c3d4…(16 hex) или null", "name": "qa.ask_model", "status": "ok | error",
 "duration_ms": 812, "document_id": "…", "prompt_version": "qa-answer-v2.0", "provider": "ollama",
 "model": "qwen3.5:9b", "attempt": 1, "error_code": null, "input_tokens": 1830, "output_tokens": 96}
```

Статусов два, `ok` и `error`: откат на извлечение виден по `mode=extractive` у корня и по `error_code` у `qa.ask_model` (раздел 13). Правила: `trace_id` один на вопрос, `parent_span_id` у корня `null`; текст договора, вопрос, промпт и ответ не пишутся никогда (лекция 10: логи с промптами сами чувствительные данные); `error_code` только из кодов границы (`model_output_truncated` и т. п.). Размеры ID как в OpenTelemetry, чтобы при желании выгрузить в Phoenix или Langfuse локально.

## 9. Windows

Проверено на Windows 11, Python 3.12.10, путь профиля с кириллицей. Сервер рассчитан и на Linux и macOS: `python -m punkt_v2` не использует `fcntl` и `fork`.

**Установка.** `pip install --require-hashes -r requirements.lock` на Windows падает: pytest требует `colorama`, его в lock нет. Поэтому ставятся те же версии без хэшей плюс `colorama==0.4.6` (`grep -E "^[a-zA-Z].*==" requirements.lock | sed 's/ .*//'`, команда в `README.md`). Правильное исправление: пересобрать lock с маркером `colorama; sys_platform == "win32"`.

**Модуль `app/` на Windows.** Тесты `tests/` (13.12.2026, Tesseract 5 установлен, `PUNKT_READING_FONT=C:/Windows/Fonts/arial.ttf`): 639 прошли, 3 не рассчитаны на Windows. Не рассчитаны на Windows два теста: `test_parsing.py::test_spawned_parser_and_tesseract_never_inherit_model_credentials` подменяет `tesseract` shell-скриптом, а `test_engine_audit.py::test_diff_is_lossless_for_unicode_whitespace_empty_and_bounded_long_input` с очень длинной строкой даёт две ошибки на запуске (по одной на параметр): pytest кладёт имя теста в переменную окружения, а на Windows она не длиннее 32 767 знаков. На Linux проходят все: `tests_v2` и `tests` вместе 989 прошли, 2 пропущены (нет пакетов поиска по смыслу), Ubuntu 24.04, Python 3.12, Tesseract с `rus` и `eng`, LibreOffice (13.12.2026).

**Что в `app/` завязано на POSIX и как это обходит `punkt_v2`:**

| Место | Проблема | Как в `punkt_v2` |
|---|---|---|
| замок каталога данных | `fcntl` на Windows нет | `punkt_v2/locking.py`: `msvcrt.locking(fd, LK_NBLCK, 1)` на Windows, `fcntl.flock` на POSIX; обе блокировки снимает ОС при падении процесса |
| `app/parsing.py:118` `_stop_worker` | `os.killpg` только под `os.name == "posix"`, на Windows `terminate()` убивает только процесс чтения; запущенный им `tesseract` доживает сам | отмена через `threading.Event` и `process.terminate()` из `parse_file`; остановка дерева процессов (`taskkill /T`) не сделана (раздел 11) |
| `app/parsing.py:203` `_parse_worker` | лимиты `resource` (CPU, память) только на POSIX | на Windows остаётся тайм-аут `parse_timeout` |
| `app/parsing.py:734` `_find_font` | нет путей Windows | `settings.ensure_reading_font()` при старте ставит `PUNKT_READING_FONT` на `%WINDIR%\Fonts\arial.ttf` (или `DejaVuSans.ttf`), если переменная не задана |
| `app/tk_corpus.py:109` `ZoneInfo("Europe/Moscow")` | без пакета `tzdata` падает `ZoneInfoNotFoundError` | `tzdata` в `requirements-v2.txt` |
| `app/config.py:43` `default_data_dir` | на Windows `~\.local\share\punkt` | `settings.default_data_dir`: Windows `%LOCALAPPDATA%\Punkt\v2`, macOS `~/Library/Application Support/Punkt-v2`, Linux `$XDG_DATA_HOME/punkt-v2` или `~/.local/share/punkt-v2`; переопределяется `PUNKT_V2_DATA_DIR` |

Блокировка и отмена: один процесс uvicorn (`workers=1`), блокировка каталога данных на `msvcrt`, очередь разбора в одном рабочем потоке, шаги модели в своём потоке, отмена через `threading.Event`, который проверяется между шагами разбора; чтение файла идёт в отдельном процессе `spawn` (`app/parsing.py`).

**Сканы.** Tesseract ищется в PATH, языки `rus` и `eng` (`/api/health`, поле `ocr`). Если в `%LOCALAPPDATA%\Punkt\v2\tessdata_best` (или `PUNKT_TESSDATA_BEST`) лежат точные модели `rus`, `eng`, `osd`, сервер направляет на них `TESSDATA_PREFIX` (`settings.ensure_tessdata_best`). До `parse_file` скан или фото готовит `punkt_v2/scan_prep.py`: 300 dpi, поиск листа и выпрямление перспективы, выравнивание наклона, снятие тени, выпрямление строк; результат серый многостраничный TIFF. Готовятся изображения и PDF без текстового слоя; любая ошибка подготовки ведёт к чтению исходного файла, причина пишется в спан `jobs.prepare_scan`.

Копия от 6 страниц (`2 * PART_PAGES`) распознаётся частями параллельно (`scan_prep.parse_in_parts`): до 4 частей (по половине ядер процессора, не меньше 3 страниц на часть), у каждой части своё чтение в отдельном процессе со своим лимитом парсера 180 с. Результат и ID фрагментов те же, что у одного прохода по всей копии, страницы `page-N.png` собираются в общую папку. Ошибка любой части останавливает остальные, и тогда читается исходный файл; часть без текста (чистые страницы в конце) не считается ошибкой, копия читается одним проходом. На открытом скане постановления № 858 распознавание заняло 68–84 с вместо 166–246 с при том же качестве (CER 0,59%).

## 10. Версии библиотек

Проверено 08.12.2026: последние версии по PyPI, API по Context7 (`/websites/reference_langchain_python_langgraph`, `/websites/langchain`) и по исходникам установленных пакетов.

| Пакет | Версия в проекте | В курсе | Что проверено |
|---|---|---|---|
| `langgraph` | 1.2.25 | 1.1.6 (ДЗ 2, семинары 4–7), 1.2.24 (семинар 11) | `StateGraph`, `add_conditional_edges(source, path, path_map=None)`, `compile(name=…)`, `get_graph().draw_mermaid()` (без сети; `draw_mermaid_png` из семинара ходит в сеть) |
| `langchain-core` | 1.9.2 | 1.2.29 | `with_structured_output(schema, include_raw=True)` → `{"raw", "parsed", "parsing_error"}` |
| `langchain-ollama` | 1.2.0 | нет | `ChatOllama(reasoning=False)` → `think=False`; метод по умолчанию `json_schema`; `client_kwargs` уходят в httpx; причина остановки в `response_metadata["done_reason"]` |
| `langchain-openai` | 1.8.8 | 1.1.13, 1.8.5 | `ChatOpenAI.with_structured_output` по умолчанию `json_schema` (у базового класса `function_calling`); `base_url` = `openai_api_base`; свой `http_client` |
| `tzdata` | 2026.6 | | часовые пояса на Windows |

Где курс расходится с документацией или с нашей задачей:

- **Neural Deep и `json_schema`.** В ДЗ 2 (класс `NeuralDeepChat`) отмечено, что в режиме `json_schema` Neural Deep не показывает модели описания полей, и там принудительно включён `function_calling`. Для облака метод выбран по проверке каждой модели (`models.CLOUD_METHODS`, раздел 17), `accept_structured_reply` это учитывает (ровно один вызов инструмента). Для Ollama `json_schema`: ограниченная генерация по схеме.
- **«Ответ всегда соответствует схеме»** (слайд 6 лекции 4) верно только при ограниченной генерации; поэтому код всё равно проверяет схему и текст (`verify`).
- **`draw_mermaid_png()`** в семинарах ходит во внешний сервис отрисовки; в проекте только текст `draw_mermaid()`.
- **LangSmith** в семинаре 8 показан как облачный сервис; у нас трассы только локально (раздел 8), облачная отправка принудительно выключена.

## 11. Что не реализовано

В подробном интерфейсе (`/classic`) эти разделы подписаны «Скоро», их адреса отвечают 501 `not_in_v2` (раздел 3):

- аудит по ТК РФ (вкладка «tk», `/clause-audit*`);
- отчёт и чат Sol (вкладка «sol», получатель Sol в чате, `/sol-*`);
- предложения правок к замечаниям (вкладка «edits», кнопка «Предложить правку», `/suggestions*`);
- «Спросить о фрагменте» и вопрос по выделенной фразе (`selection` в `/ask` → 501 с просьбой снять выделение);
- исправление распознанного текста («Уточнить текст», `PATCH /spans/*`); подтвердить распознанный текст можно (раздел 20);
- добавление файлов к комплекту (`document_id` в загрузке → 501); новая редакция (`parent_id`) работает;
- смена настроек модели из интерфейса (`PATCH /api/settings`): настройки задаются переменными `PUNKT_V2_*` при запуске.

Кроме того:

- правовая база не подключена: `/api/legal` отвечает «не подключена», у ответов на вопросы нет `legal_refs`; правовую опору рисков задаёт код тем (раздел 21);
- `include_legal`, `require_model`, `expected_model` в вопросе принимаются; `require_model=true` без модели: 503;
- смысл ответа кодом не проверяется: судья (лекция 7) не подключён;
- Ollama живьём не проверялась, только тестами на подменённом сервере (раздел 17);
- отмена чтения останавливает процесс чтения, но не дерево процессов: запущенный им `tesseract` на Windows доживает сам (раздел 9).

## 12. Сервер и путь документа

Сквозной путь в браузере на Windows: открыть `http://127.0.0.1:8790/` → загрузить договор → дождаться разбора → задать вопрос → получить ответ с цитатой, пунктом и страницей → скачать «Мой итог» и полный отчёт в DOCX. Без модели граф вопроса уходит в узел `extract`.

### Адреса

| Адрес | Где | Как |
|---|---|---|
| `GET /`, `/ui/*` | `api.py`, конец `create_app` | простой интерфейс `punkt_v2/static` |
| `GET /classic`, `/static/*` | `api.py`, конец `create_app` | подробный интерфейс `app/static` |
| `GET /api/health` | `api.py: health` | поля раздела 3 плюс `engine: "v2"` (по нему подробный интерфейс подписывает неготовое «Скоро»), `ocr` (`tesseract` в PATH и языки `rus`, `eng`, проверка не чаще раза в минуту), `retriever`, поля проверки модели (раздел 17), `fields_model`, `risks_model`, `cloud_allowlisted` |
| `GET /api/settings`, `GET /api/legal` | `api.py: read_settings`, `legal` | только чтение: настройки из `PUNKT_V2_*`, правовая база «не подключена» |
| `GET /api/documents` | `api.py: documents` | `doc_summary` (`documents.py`) |
| `POST /api/documents`, `POST /api/samples/{kind}` | `api.py: upload_documents`, `sample` | файлы пишутся в `documents/<док>/<файл>/original.*`, документ и квитанция `operation_id` в одной транзакции (`Store.commit_upload`), затем разбор в очередь |
| `GET /api/documents/{id}` | `api.py: document` | `present_document` (`documents.py`), ETag и 304 |
| `PATCH /api/documents/{id}/findings/{finding_id}` | `api.py: patch_finding` | решение по замечанию (`status`: `open`, `discuss`, `accepted`, `resolved`) и личная заметка (`note`, до 6000 знаков); хотя бы одно из двух, иначе 422; токены `expected` как у PATCH документа, после переразбора старый токен даёт 409; идёт и пока работает шаг рисков моделью; решения и заметки попадают в «Мой итог» |
| `PATCH /api/documents/{id}` | `api.py: patch_document` | токены правки сверяются внутри транзакции; смена стороны или типа: ответы в архив, разбор заново |
| `POST /api/documents/{id}/ask` | `api.py: ask` | граф вопроса; ответ сохраняется в `messages`; повтор с тем же `client_request_id` возвращает сохранённый ответ, тот же id с другим вопросом: 409 |
| `POST …/spans/{span_id}/confirm`, `POST …/ocr-review` | `api.py: confirm_span`, `review_ocr` | подтверждение распознанного текста (раздел 20) |
| `POST …/analyse`, `POST …/cancel`, `DELETE /api/documents/{id}` | `api.py: analyse`, `cancel`, `delete_document` | повтор разбора, отмена, удаление записи и файлов |
| `GET …/files/{f}/pages/{n}.png`, `…/original` | `api.py: page_image`, `original` | картинки страниц для подсветки цитаты, исходный файл |
| `GET …/export?format=…&view=brief\|full` | `api.py: export` | `export_brief` и `export_report` из `app/exporting.py` |
| любой другой `/api/*` | `api.py: not_in_v2` | 501 `{"detail": {"code": "not_in_v2", "message": …}}` (раздел 11) |

### Как устроено

- **Хранилище**: `app/storage.py: Store` (SQLite, документ в JSON, `BEGIN IMMEDIATE`). Каталог данных: `%LOCALAPPDATA%\Punkt\v2` на Windows (другие системы в разделе 9), переопределяется `PUNKT_V2_DATA_DIR` (`settings.default_data_dir`).
- **Замок каталога**: `punkt_v2/locking.py`, `msvcrt.locking(LK_NBLCK)` на Windows, `fcntl.flock` на POSIX. Второй сервер на тот же каталог падает при старте с понятным текстом (и в том же процессе, и из другого).
- **Разбор**: `punkt_v2/jobs.py`, один рабочий поток. Шаги: чтение каждого непрочитанного файла (`parse_file` в процессе spawn; для сканов и фото сначала `scan_prep`, раздел 9) → нарезка по пунктам (`segment_parsed`, раздел 15) → векторы e5 (раздел 16) → `analyse_document(llm=None)` (условия, замечания, предложения правилами) → `Store.finish_run`. Статус после разбора `partial` («Готово с ограничениями»): вопросы и выгрузка доступны сразу. Затем, если модель настроена, в отдельном потоке идут шаги условий и рисков (разделы 18 и 21). Каждая запись проверяет, что документ всё ещё принадлежит этому запуску (`run_id`) и не отменён.
- **Статус при загрузке**: `Jobs.submit` возвращает документ, который сам поставил в очередь, поэтому ответ на загрузку не отстаёт от записи в базе.
- **Отмена**: `threading.Event` на документ; `parse_file` проверяет его каждые 0,1 с и завершает процесс чтения (`process.terminate()`).
- **Шрифт копии для чтения**: `settings.ensure_reading_font()` (раздел 9).
- **Защиты**: только локальный host, CSRF на изменяющих запросах, проверка `Origin` и `Sec-Fetch-Site`, лимит размера запроса, токены правки, `source_revision` → 409 (узел `scope` графа).

«Мой итог» не включает чат: в нём условия и замечания со ссылками «файл, п. N, стр. M». Ответы на вопросы с цитатами попадают в «Полный отчёт · DOCX».

### Проверка

- `tests_v2/test_documents_api.py`: путь загрузка → разбор → вопрос → DOCX на `data/samples/employment.txt`, картинка страницы и исходник, ETag, повтор загрузки с тем же `operation_id` (тот же документ, новых файлов нет; другие файлы: 409), один файл дважды (два независимых документа), токен правки и `source_revision`, защиты, 8 вопросов одновременно (все сохранены), 4 потока по 25 записей в `Store`, отмена во время чтения (сервер отвечает, статус `cancelled`), замок каталога (тот же и другой процесс), шрифт.
- Браузер (Playwright, Chromium), подробный интерфейс: синтетический `data/samples/employment.docx` и договор услуг `data/goszakupki/raw/egov66/223_ohrana.docx`. Скриншоты в `reports/v2_screens/`: 01 и 05 документ после разбора, 02 и 06 ответ с цитатами, 03 «Мой итог», 04 окно выгрузки. В скачанных DOCX: в полном отчёте вопрос и цитата «employment.docx, стр. 1, п. 2.2: «2.2. Испытательный срок составляет 6 месяцев.»» и «223_ohrana.docx, стр. 7, п. 3.7: …»; в «Моём итоге» адреса «п. 2.2, стр. 1» и «п. 3.7, стр. 7».

## 13. Трейсы: как устроены

Свои трассы в JSONL, наружу ничего: LangSmith и Langfuse не используются, при старте все `*_TRACING*` выключены. Код: `punkt_v2/traces.py`.

### Что пишется

- **Вопрос**: на каждый `POST /api/documents/{id}/ask` одна трасса. Корневой спан `qa.request` и дочерние `qa.scope`, `qa.retrieve`, `qa.ask_model` (по спану на каждую попытку), `qa.verify`, `qa.compose`, `qa.extract`, `qa.finalize` по фактическому пути. Встроено колбэком LangChain `TraceHandler`, который `api.py: ask` передаёт в `graph.invoke(config={"callbacks": [handler]})`. Вызов графа без колбэка (скрипты оценки) трасс не пишет. Узел отличается от функции условного ребра по `metadata["langgraph_node"] == имени вызова`.
- **Разбор документа**: `jobs.py`, одна трасса на прогон: корень `jobs.run`, спаны `jobs.prepare_scan`, `jobs.read`, `jobs.embed`, `jobs.analyze`, `jobs.write`, `jobs.model_gate` (почему шаги модели не запущены). Шаги модели: корни `jobs.fields` и `jobs.risks`, спаны `fields.group` и `risks.group` (разделы 18 и 21). Спаны делает контекстный менеджер `Trace.span()`.
- **Ответ API**: поле `trace_id` в ответе на вопрос (и в сохранённом сообщении, поэтому повтор по `client_request_id` отдаёт тот же `trace_id`).
- **Журнал**: `logs/events.jsonl`, строка `"event": "span"`. Поля из раздела 8 и `start`. У `qa.retrieve`: `candidate_count`, `candidate_ids`, `blocked`, `retriever`, `fallback`; у `qa.ask_model`: `provider`, `model`, `attempt`, `error_code`, `prompt_version`, `input_tokens`, `output_tokens`; у `qa.verify`: `verified`, `cited_ids`; у корня и `qa.finalize`: `mode`, `cited_ids`, `answer_chars`.
- **Приватность**: поля задаёт белый список `FIELDS`, строки длиннее 80 знаков обрезаются, списки ID до 20. Из состояния графа берутся только длины и ID, текст фрагментов, вопрос, промпт и ответ в трассу не попадают (тест сверяет журнал с текстами договора, вопроса и ответа).
- **Устойчивость**: любой сбой записи (диск, ошибка формата) глотается в `SpanWriter.write` и `TraceHandler`; ответ API и разбор документа не страдают.
- **Просмотрщик**: `python -m punkt_v2.traces <trace_id|начало|last>` печатает дерево, `--list` последние 10 трасс, `--data-dir` задаёт каталог (по умолчанию как у сервера, `PUNKT_V2_DATA_DIR`).

### Пример (реальный сервер, `data/samples/employment.txt`, без модели)

```
trace af14753d52566a2fcf1336484d3e5f51
qa.request  17 мс  mode=extractive question_chars=25 answer_chars=419 cited_ids=[src_22d5…, src_e8fd…, src_0a3f…, src_530c…]
  qa.scope  1 мс  permitted_count=16
  qa.retrieve  5 мс  candidate_count=4 candidate_ids=[src_22d5…, src_e8fd…, src_0a3f…, src_530c…]
  qa.extract  0 мс  mode=extractive answer_chars=419 cited_ids=[…]
  qa.finalize  1 мс  mode=extractive answer_chars=419 cited_ids=[…]

trace f29a9c0a3a5a300f3e4176f9292cabf9
jobs.run  2364 мс
  jobs.read  2120 мс  file_count=1
  jobs.analyze  124 мс  span_count=16
  jobs.write  17 мс
```

С моделью-заглушкой и повтором после ошибки схемы (тест `test_trace_with_model_and_schema_retry`):

```
qa.request  15 мс  mode=llm question_chars=53 answer_chars=43 cited_ids=[s-2]
  qa.scope  1 мс  permitted_count=4
  qa.retrieve  1 мс  candidate_count=3 candidate_ids=[s-2, s-1, s-3]
  qa.ask_model  2 мс [error]  attempt=1 provider=stub model=stub error_code=model_schema_invalid
  qa.ask_model  5 мс  attempt=2 provider=stub model=stub
  qa.verify  3 мс  verified=True cited_ids=[s-2]
  qa.compose  0 мс  mode=llm answer_chars=43 cited_ids=[s-2]
  qa.finalize  1 мс  mode=llm answer_chars=43 cited_ids=[s-2]
```

### Проверка

`tests_v2/test_traces.py`: трасса без модели, со `StubModel` и повтором (два `qa.ask_model`, attempt 1 и 2), устаревший `source_revision`, отсутствие текста в журнале, сбой записи не роняет ответ, обрезка полей, `trace_id` в ответе API, трасса разбора, трасса ошибки разбора, просмотрщик.

## 14. Приём ODT, RTF, DOC и Pages через LibreOffice

Большинство исходников госзакупок лежат в ODT и DOC, шаблоны Роструда в RTF. Такие файлы сервер переводит в DOCX через LibreOffice и разбирает копию.

### Как устроено

- `punkt_v2/convert.py`: `find_soffice()` (переменная `PUNKT_SOFFICE`, затем PATH, затем стандартные пути Windows, Linux и macOS; если `PUNKT_SOFFICE` задана, но файла нет, другой LibreOffice молча не подставляется), `check_signature()`, `convert_to_docx()`.
- Каждый вызов получает свой временный каталог и свой профиль пользователя (`-env:UserInstallation=file:///…`): открытый у человека LibreOffice не мешает, параллельные вызовы не делят профиль. В профиль пишется `registrymodifications.xcu`: макросы выключены (`MacroSecurityLevel=3`), ссылки из документа не обновляются. Сетевой изоляции на уровне ОС нет: «без сети» здесь означает «макросы и обновление ссылок выключены».
- Тайм-аут 180 с. По тайм-ауту `soffice` убивается вместе с дочерним `soffice.bin` (`taskkill /T /F` на Windows, группа процессов на POSIX), ответ 504. Временный каталог удаляется с повторами и с префиксом длинного пути: профиль LibreOffice глубже 260 знаков.
- Результат проверяется: файл есть, не пуст, не больше `max_file_bytes`, и проходит те же проверки DOCX, что у загруженного файла (`app.parsing._preflight(deep=True)`: ZIP-бомбы, зашифрованные части, XML-объявления).
- В `punkt_v2/api.py: upload_documents` оригинал сохраняется как `original.odt|rtf|doc|pages`, DOCX-копия как `converted.docx` в том же каталоге файла. Разбирается копия (`_path`), скачивается оригинал (`_original_path`, `GET …/original`). В имени файла в цитатах остаётся исходное имя (`….rtf, п. 4.2, стр. 3`). У файла поле `converted_from` (`odt`, `rtf`, `doc`, `pages`), а в его `warnings` для интерфейса добавляется строка «Текст получен конвертацией из RTF через LibreOffice: нумерация и вёрстка могут отличаться от исходного файла» (`api.py: present`; `jobs.py` перезаписывает `warnings` после чтения, поэтому пометка добавляется при выдаче документа).
- Конвертация идёт в запросе загрузки (в пуле потоков, остальные запросы не блокируются). При повторе загрузки с тем же `operation_id` файлы уже лежат на диске и повторно не конвертируются.

### Проверка сигнатуры и ошибки

| Формат | Сигнатура | Ошибка |
|---|---|---|
| `.rtf` | начинается с `{\rtf` | 415 `invalid_signature` |
| `.doc` | OLE: `D0CF11E0A1B11AE1` | 415 `invalid_signature` |
| `.odt` | ZIP, первая запись `mimetype` равна `application/vnd.oasis.opendocument.text`, число и размер записей в пределах `PARSER_LIMITS` | 415 `invalid_signature`, 422 `unsafe_archive` |
| `.pages` | ZIP с маркерной записью Pages (`PAGES_MARKER`), те же пределы | 415 `invalid_signature`, 422 `unsafe_archive` |
| нет LibreOffice | | 503 `libreoffice_missing`: «Для файлов ODT, RTF, DOC и Pages нужен LibreOffice. Установите его или сохраните файл как DOCX или PDF.» |
| LibreOffice не прочитал файл, результат некорректен | | 422 `conversion_failed` |
| тайм-аут | | 504 `conversion_timeout` |

Лимит размера, CSRF, `Origin` и остальные защиты загрузки общие для всех форматов: файл проходит их до конвертации.

### Проверка (Windows 11, LibreOffice из `C:\Program Files\LibreOffice`)

- `tests_v2/test_convert.py`: ODT и DOC из `data/goszakupki/raw/egov66`, RTF из `data/labor`, подмена расширения (DOCX и RTF под видом ODT, RTF и DOC и обратно) → 415 без следов на диске, нет LibreOffice → 503, тайм-аут, отсутствие временных каталогов, файлы Pages. Без LibreOffice тесты конвертации пропускаются.
- Через настоящий сервер: загружены `rostrud_td_bessrochnyj.rtf`, `44_gotovye_blyuda_v1.odt`, `44t_tek_remont_2021.odt`, `223_ddd.doc`. Все дошли до статуса `partial`, вопрос дал цитаты с пунктом и страницей, оригинал скачивается байт в байт, DOCX-выгрузка отдаётся.
- Время: ODT и DOC около 3 с на конвертацию, весь разбор 9–16 с. RTF от Роструда (140–160 КБ) конвертируется около 52 с (LibreOffice долго читает RTF из Word); запрос загрузки возвращается только после конвертации.

### Ограничения

- Выбор файла в обоих интерфейсах (`accept` в `punkt_v2/static/index.html` и `app/static/index.html`) перечисляет `.odt`, `.rtf`, `.doc` и `.pages`. Сообщения об ошибках из `detail.message` интерфейс показывает.
- К файлам `.pages` добавляется совет сохранить PDF-экспорт (`PAGES_NOTE`): после конвертации Pages стартовые номера списков теряются чаще, чем у других форматов («3.» становится «1.»).
- Нумерация, автоматические списки и вёрстка после конвертации могут отличаться от исходной; для точной раскладки лучше загрузить PDF-экспорт.
- Ограничения LibreOffice: `.doc` с паролем и RTF с повреждённой структурой дают `conversion_failed`.
- LibreOffice кладёт в DOCX `mc:AlternateContent`, который `app/parsing.py` не читает: у многих сконвертированных ODT и RTF интерфейс пишет «Часть исходника не прочитана» (`alternate_docx_content`).

## 15. Нарезка по пунктам поверх фрагментов парсера

Парсер `app/parsing.py` ставит номер пункта, только если с него начинается текст фрагмента, а фрагмент у него это абзац Word, строка PDF или абзац TXT. Продолжения пунктов, подпункты «а)» и строки на следующей странице остаются без номера. Нарезка `punkt_v2/segment.py` идёт по фрагментам одного файла по порядку и ставит каждому пункт; страница и рамка подсветки остаются от парсера.

Место в разборе: `punkt_v2/jobs.py`, сразу после `parse_file`, до анализа (`segment_parsed`). Если нарезка упала, остаются фрагменты парсера и в журнал пишется событие `segment_failed`. Счётчики нарезки сохраняются в описании файла (`files[].segment`).

### Правила

| Что в тексте | Что получает фрагмент | Пример |
|---|---|---|
| номер в начале | `clause` = номер, `clause_origin = "text"` | «3.1.», «2.4.6.5», «2.7.*» (маркер сноски), «14.», «Вариант 1. <39> 4.1.» |
| абзац «а)» после пункта | `clause` = пункт + буква | «а)» после «10.» → `10а` (формат эталонов `data/eval`) |
| текст без номера после пункта | номер последнего пункта, `clause_origin = "inherited"` | продолжение на следующей странице, «Вариант II…», «- выполнять работу…» |
| номер в начале строки внутри фрагмента | фрагмент режется, у каждой части своя рамка | `223_ohrana.docx`: «Вариант II. Указывается…⏎3.7. Заказчик…» |
| то же, но раскладку не восстановить | не режется; номер первой нумерованной строки, `clause_origin = "first_line"`, список номеров в `inner_clauses` | строка таблицы из нескольких ячеек |
| короткие абзацы-строки | склеиваются до следующего номера, текст через «\n» | форма для микропредприятий (`pp858`) |
| заголовок раздела | поле `section`, наследование сбрасывается | «3. ЦЕНА ДОГОВОРА…», «II. Права и обязанности работника» (сам получает `II`), «ПРЕДМЕТ ДОГОВОРА» |
| «Приложение № 1 …» | наследование сбрасывается, `section` = заголовок приложения | нумерация пунктов в приложении своя |
| примечание «<39> Выбирается…» | пункт, где стоит ссылка «<39>»; `clause_origin = "note"`, `note = "примечание 39"` | типовые контракты МЧС (`fed_*`) |
| сноска DOCX (`footnotes.xml`, `endnotes.xml`) | отдельный фрагмент сразу после абзаца со ссылкой: его пункт, страница и рамка; `note = "сноска 8"` | `223_*`, `fed_postavka_tsr.docx` |
| номера, потерянные автонумерацией Word | заголовок раздела и пункты между, например, 2.4.5 и 3.2 получают номер по соседним (`_infer_lost_numbers`); ложные «1», «1.1» после перезапуска списка в LibreOffice заменяются; без опоры номера не выдумываются (`test_no_numbers_are_invented`) | |
| пункт, разорванный границей страницы | склеивается, если страница кончилась без точки и следующая не начинает новое предложение (`PAGE_MERGE_MAX` 3000 знаков) | |
| колонтитулы PDF и номера страниц | срезаются до нарезки: строки, повторяющиеся на 60% страниц и не меньше чем на трёх | |
| номер страницы скана | на скане он распознаётся не на каждой странице, поэтому первая или последняя строка страницы из одного числа, которое отличается от номера страницы файла не больше чем на 2, срезается отдельно (`strip_scan_page_numbers`) | печатный номер на скане № 858 |

Поля фрагмента от нарезки: `clause_origin` (`text`, `inherited`, `first_line`, `note` или пусто), `clause_parent` (родитель для подпунктов: `3.3а` → `3.3`, `2.4.6` → `2.4`), `section`, `variant`, `context` (заголовок раздела и начало пункта-владельца, до 200 знаков: входит в индекс e5, раздел 16, в цитату не входит; у сноски контекст её собственного пункта), `segment_from` (ID фрагментов парсера, из которых собран фрагмент), у сносок `note`.

Как решается, что номер в середине текста это новый пункт, а не ссылка «пунктом 3.6.»: номер не меньше текущего и не дальше чем на два раздела вперёд (`_plausible`). Для начала абзаца DOCX и TXT проверки нет: абзац с номера начинают намеренно. Для строк PDF и OCR проверка есть: там перенос строки мог поставить ссылку в начало строки.

Склейка (`_mergeable`): тот же файл и страница, последняя строка предыдущего и первая строка следующего не длиннее 85 знаков, предыдущий не кончается точкой (или следующий начинается со строчной буквы, со скобки или состоит из «-----»), вместе не больше 1000 знаков. Строки «-----» остаются в тексте (цитата дословная), но отдельным фрагментом не бывают.

Буквенные подпункты внутри одного абзаца (TXT: «18.⏎а)…⏎б)…») не режутся: при такой резке поиск по словам находит «18а» вместо пункта 18 и вопрос `lab_m_schedule` проваливается (тот же эффект в `reports/retrieval_exp_v2.md`). Отдельный абзац «а)» получает `18а`.

### Цитата, адрес и ID

- Текст фрагмента дословный: части разрезанного фрагмента это подстроки исходного, склейка это части через «\n» (так их соединяют и смещения `char_start` / `char_end` парсера). Номера сносок, приклеенные к словам («договора8»), остаются в тексте: распознавание смотрит только на начало строки, а из заголовков раздела они убираются (`КОНТРАКТА29` → `КОНТРАКТА`).
- Рамки частей: для DOCX и TXT строки копии для чтения пересчитываются тем же шрифтом и переносом, что в `app/parsing.py` (`_wrap_lines`, страница 1240 × 1754, строка 34 пикселя); если число строк не совпало с высотой рамки, фрагмент не режется. Для PDF рамка делится по строкам поровну.
- ID: нетронутый фрагмент сохраняет ID парсера; у части разрезанного ID = хеш (ID исходного, номер части, текст), у склейки хеш ID исходных, у сноски хеш (документ, файл, номер, текст). Повторный разбор того же файла даёт те же ID (тест `test_ids_stable_and_unique`).
- Ответ берёт цитату, пункт и страницу из хранилища по ID (`_citation`), `validate_answer_scope` проверяет, что ID из выбранных файлов (тест `test_answer_cites_clause_from_store_after_segmentation`).

### Сноски и колонтитулы DOCX

`read_docx_notes` читает `word/footnotes.xml` и `endnotes.xml` парсером python-docx (внешние сущности не разворачиваются) и находит ссылки `w:footnoteReference` в `document.xml`. Сноска встаёт отдельным фрагментом сразу после фрагмента, где найден текст перед ссылкой. На копии для чтения сносок нет, поэтому подсвечивается абзац со ссылкой. Предупреждение «Колонтитулы и сноски DOCX не входят…» (`headers_footnotes_excluded`) снимается, если сноски прочитаны, а в колонтитулах нет букв (только номер страницы или короткая служебная подпись). Колонтитулы с текстом не читаются, и предупреждение тогда остаётся.

### Замеры

Смоук открытых договоров через сервер (`scripts/smoke_v2_documents.py`, без модели, отчёт `reports/smoke_v2_documents_segment.md` и `.json`): 106 случаев, разобралось 92 файла, из них 89 договоров. Отчёт снят 08.12.2026, до восстановления номеров автонумерации Word, и не перепрогонялся.

| Замер | Значение |
|---|---|
| фрагменты договоров с номером пункта | 17 720 из 19 910 (89%) |
| ответ на вопрос с цитатой с номером пункта | 92 из 92 |
| доля текста исходника в фрагментах, договоры | минимум 1,0, медиана 1,0 |
| «часть исходника не прочитана» | 28 из 92 (27 из них `alternate_docx_content` у сконвертированных ODT и RTF, раздел 14) |
| чтение файла (`jobs.read`), медиана / максимум | 6,0 / 9,1 с |

Условия правилами на этой нарезке (`reports/fields_eval_rules.md`, 134 записи, 11 документов): пункт верен в 88% (102/116), статус «есть / нет» верен в 93% (125/134). Опыт поиска (`reports/retrieval_exp_v2.md`): все 53 ожидаемые цитаты первого набора и все 25 трудового целиком лежат в одном фрагменте с верным номером пункта.

### Ограничения

- Наследование не знает смысла: подписи и реквизиты после последнего пункта получают его номер (в форме `pp858` блок «Работник ознакомлен…» и реквизиты подписаны пунктом 34), если перед ними нет заголовка.
- Абзац «Приложение …» короче 150 знаков сбрасывает нумерацию, даже если это строка списка приложений внутри пункта.
- Колонтитулы с текстом, `mc:AlternateContent` и текстовые поля (`fed_postavka_tsr.docx`) не читаются: их не разбирает `app/parsing.py`.
- Сноска подсвечивает абзац со ссылкой, а не текст самой сноски (его нет на странице копии для чтения).

### Проверка

`tests_v2/test_segment.py` на реальных файлах из `data/`: резка «Вариант II…⏎3.7.» в `223_ohrana.docx` с рамками и смещениями, пункты 2.4.2–2.4.4 внутри абзацев, «договора8» в цитате, 19 сносок и снятый баннер, склейка формы `pp858` (пункт 14 с продолжением, `10а`, раздел `IV`), ответ графа без модели с номером пункта из хранилища и `validate_answer_scope`, «2.7.*» в бессрочном договоре, ссылка «3.6.» в строке PDF не режет пункт, заголовок и приложение сбрасывают наследование, ID стабильны и уникальны, восстановление потерянных номеров, склейка через страницу, колонтитулы PDF. Рамки частей проверены глазами на отрисованных страницах `223_ohrana.docx` (стр. 7) и `pp858` (стр. 7).

## 16. Поиск e5 и поиск по словам (legacy)

Опыт `reports/retrieval_exp_v2.md` выбрал `intfloat/multilingual-e5-small` (раздел 7). Он включён по умолчанию; поиск по словам выбирается явно (`PUNKT_V2_RETRIEVER=legacy`) и остаётся запасным путём: если пакетов или весов нет, модель не загрузилась или у документа нет индекса, ответ идёт поиском по словам с оговоркой (`retriever=legacy_fallback`).

### Что нужно для e5

1. Пакеты (один раз): `.venv\Scripts\python -m pip install -r requirements-v2-e5.txt` (torch 2.15 CPU, sentence-transformers 6.3, около 1 ГБ на диске вместе с зависимостями).
2. Веса (один раз, около 470 МБ): `.venv\Scripts\python -c "from huggingface_hub import snapshot_download; snapshot_download('intfloat/multilingual-e5-small')"`.
3. Запуск: `.venv\Scripts\python -m punkt_v2` (поиск по словам: `$env:PUNKT_V2_RETRIEVER = "legacy"` перед запуском). В консоли строка «поиск: e5», через 8–17 с «поиск e5 готов». Состояние видно в `GET /api/health`, поле `retriever` (`state`: `loading`, `ready`, `unavailable`; при `unavailable` в `message` команда, что поставить).
4. Документы, разобранные без e5, получают индекс при повторном анализе; до этого вопросы по ним идут поиском по словам с оговоркой.

### Как устроено

- Интерфейс один (`punkt_v2/retrieval.py`): `retriever(вопрос, разрешённые фрагменты, лимит, документ) → Retrieved(spans, retriever, fallback)`. `legacy_search` вызывает `retrieve_spans` из `app/retrieval.py` (лимит 6 фрагментов, 18 000 знаков). `E5Search` ищет по смыслу. Документ передаётся, чтобы e5 нашёл свой индекс; поиск по словам его не читает.
- Узел `retrieve` (`punkt_v2/qa_graph.py`) зовёт этот интерфейс, фильтр инъекций и блокировки модели работают при любом поиске. `build_qa_graph(model, registry=None, retriever=None)`: `None` означает поиск по словам (так граф строят скрипты без e5), сервер передаёт `E5Search`, если выбран e5. Тот же интерфейс зовут шаги условий и рисков (разделы 18 и 21).
- Модель грузится один раз на процесс (`E5Encoder`), в фоновом потоке при старте сервера (lifespan в `api.py`), только из локального кэша: `snapshot_download(..., local_files_only=True)`, `SentenceTransformer(путь, local_files_only=True)`, `HF_HUB_OFFLINE=1`, если пользователь не задал своё значение. При вопросе сетевых вызовов нет. Пакеты импортируются только внутри загрузчика: без них сервер работает с поиском по словам.
- Векторы фрагментов считаются при разборе (`jobs.py`, шаг «Готовим поиск по смыслу», спан `jobs.embed`) сразу после нарезки и сохраняются в `documents/<id>/e5_index.npz` (ID фрагмента, хэш текста, вектор; запись через временный файл). Текст для индекса: `context` (заголовок раздела и начало пункта-владельца из `segment.py`) + текст фрагмента, с префиксом `passage: `; цитатой остаётся сам фрагмент. При повторном анализе векторы фрагментов с тем же текстом берутся из файла. Тексты идут в модель пачками близкой длины: со смешанными пачками векторы того же договора считаются 15,5 с, а не 7.
- При вопросе считается только вектор вопроса (префикс `query: `); векторы нормированы, поэтому балл = скалярное произведение = косинус. Берутся лучшие 6 под тот же предел 18 000 знаков. Соседние абзацы, как у поиска по словам, не добавляются: в опыте поиск мерился без них.
- Индекс помечен моделью и ревизией весов (хэш снимка в кэше), `SEGMENT_VERSION` и форматом текста индекса. Не совпало что-то одно или у фрагмента другой текст: индекс устарел, при вопросе он не пересчитывается, а поиск откатывается на поиск по словам до повторного анализа.
- Откат: `retriever="legacy_fallback"` с кодом причины (`loading`, `packages_missing`, `weights_missing`, `load_failed`, `index_missing`, `index_stale`, `query_failed`). Виден в ответе (поле `retriever` и оговорка «Поиск по смыслу (e5) сейчас недоступен: …») и в трассе (`qa.retrieve`: `retriever`, `fallback`). При обычной работе `retriever` = `legacy` или `e5`.
- Порога «ответа нет» у e5 нет: косинус вопросов без ответа и с ответом перекрывается (0,815–0,858 против 0,813 и выше на первом наборе). Отказ остаётся за моделью (`status=not_found`).

### Оценка ответов без модели (`scripts/eval_answers.py --model none`)

По умолчанию `--retriever e5` (как в приложении); `--retriever legacy` даёт поиск по словам. Для e5 скрипт строит индекс тем же `build_index` при разборе каждого документа. Если e5 недоступен, скрипт останавливается, а не откатывается молча.

| 60 вопросов | прошло | recall | precision | числа | цитаты верны | отказ на 11 без ответа | отчёт |
|---|---|---|---|---|---|---|---|
| e5 | 43 (0,717) | 0,827 | 0,316 | 35/38 | 1,000 | 0 | `reports/answers_eval_none_e5.md`, 13.12.2026 |
| поиск по словам | 32 (0,533) | 0,602 | 0,236 | 25/38 | 1,000 | 0 | `reports/answers_eval_none.md`, 08.12.2026 |

Строка поиска по словам снята 08.12.2026 и с тех пор не перепрогонялась, поэтому сравнение ответов приблизительное; сравнение одного поиска на одних данных в разделе 7. С e5 по наборам: услуги и синтетика 30 из 42 (0,714), трудовые 13 из 18 (0,722). Без модели все 11 вопросов без ответа остаются без отказа: граф отказывает только при пустой выдаче. Остальные 6 провалов: процитированы не те пункты (`guard_damage`, `ads_acceptance_deadline`, `ads_small_business_share`, `vent_third_parties`, `emp_bonus_policy`, `lab_d_contact_silence`).

### Затраты (через API, `44_reklama_v4.txt`, 82 КБ, 168 фрагментов, ноутбук i7-12700H)

| | поиск по словам | e5 |
|---|---|---|
| память процесса сервера после старта | 88 МБ | 1 218 МБ |
| пик за разбор и три вопроса | 97 МБ | 1 459 МБ |
| загрузка модели в фоне | | 8,5 с (17 с при холодном кэше диска) |
| разбор договора (загрузка → готово) | 5,1 с | 12,3 с, из них векторы 7,0 с |
| вопрос через API (три вопроса) | 62–172 мс | 78–375 мс |
| файл индекса | | 282 КБ |

Память мерилась у процесса интерпретатора (у `python.exe` из venv на Windows сервер работает в дочернем процессе), чтение файла идёт в отдельном процессе и сюда не входит. Скрипт замера в репозиторий не клался (одноразовый, `psutil`).

### Проверка

`tests_v2/test_retrieval.py`: поиск по словам даёт тот же список фрагментов, что `retrieve_spans`; e5 на поддельной модели: векторы считаются при разборе один раз, вопросы не пересчитывают фрагменты, префиксы `query: ` и `passage: `; повторный разбор пересчитывает только изменённый фрагмент; откат при отсутствии пакетов, весов, при загрузке, без индекса, при изменённом тексте и новой ревизии модели; команда скачивания в сообщении; через API с `retriever=e5`: индекс на диске, ответ `retriever=e5`, спаны `jobs.embed` и `qa.retrieve`; трасса отката. Тест на настоящих весах пропускается, если их нет; без пакетов e5 `test_retrieval.py` пропускается.

## 17. Модель: адаптеры, выбор, оценка

Для разработки и оценки модель облачная (AITunnel). Ollama на компьютере разработки не ставилась; вместо неё взяты модели того класса, что пошли бы на ноутбуке 16 ГБ без видеокарты, и эталон сильнее. Свой обезличенный трудовой договор владелец явно разрешил облачной модели (локальный список, раздел 6).

### Как устроено

- **Адаптеры** `punkt_v2/models.py`, класс `ChatStructuredModel` за протоколом `StructuredModel`. Облако: `ChatOpenAI` с `base_url` AITunnel или Neural Deep (`make_cloud_model`), свой `httpx.Client(trust_env=False, follow_redirects=False)`, тайм-аут 60 с, `use_responses_api=False`. Ollama: `ChatOllama(reasoning=False, num_ctx=16384)`, `client_kwargs` без прокси и редиректов, перед каждым вызовом проверка `LocalLLM.health()` из `app/llm.py` (модель установлена и не облачная), одна генерация за раз (`_OLLAMA_LOCK`). Живьём Ollama не проверялась, только тестами на подменённом сервере.
- **Приём ответа**: `with_structured_output(schema, method=..., include_raw=True)` → `accept_structured_reply`, в том числе отказ по `finish_reason=content_filter`. Исключения SDK переводятся в коды без текста: `model_output_truncated` (`LengthFinishReasonError`), `model_refusal`, `model_timeout`, `model_connection_error`, `model_rate_limited`, `model_server_error`, `model_redirect_blocked`, `model_http_<код>`, `model_failed`.
- **Повтор**: при 429, 5xx и обрыве связи до двух повторов с паузой 2 и 4 с; тайм-аут не повторяется (он уже стоил минуту ожидания). Повтор после ошибки схемы делает граф (раздел 4), не адаптер.
- **Метод** по факту проверки каждой модели (`models.CLOUD_METHODS`, таблица ниже); `PUNKT_V2_MODEL_METHOD` переопределяет. Ollama всегда `json_schema` (ограниченная генерация).
- **Запуск**: `python -m punkt_v2` собирает модель по `PUNKT_V2_PROVIDER` (`ollama` по умолчанию, `dev_cloud`), `PUNKT_V2_MODEL`, `PUNKT_V2_CLOUD` (`aitunnel` по умолчанию или `neuraldeep`). Нет ключа, неверное значение или ошибка в списке разрешённых: запуск отказывает с понятным сообщением. Модель недоступна: вопросы отвечаются извлечением, интерфейс пишет «Модель пока недоступна».
- **`/api/health`**: `model_available`, `model_error`, `model_check` (`ok`, `failed`, `not_checked`), `model_method`, `cloud_allowlisted` (число документов из списка владельца). Проверка без генерации: у облака `GET /models` (ключ принят, модель есть в каталоге), у Ollama `LocalLLM.health()`; результат кэшируется на 60 с. `/api/settings` показывает настоящего провайдера.
- **Ворота облака**: `create_app` передаёт графу и шагам модели `OpenDataRegistry` (раздел 6). Кроме открытых наборов в реестр входят хэши из `%LOCALAPPDATA%\punkt-private\cloud_allowlist.txt` (`PUNKT_V2_CLOUD_ALLOWLIST`), файл вне репозитория. Сервер хранит SHA-256 загруженного файла как есть, а не DOCX-копии после конвертации, поэтому в список вносится хэш того файла, который загружают.
- **Трейсы**: `TraceHandler.on_llm_end` прибавляет `input_tokens` и `output_tokens` к спану `qa.ask_model` (LangGraph передаёт колбэк в вызов модели внутри узла); текст ответа не пишется.
- **Оценка**: `scripts/eval_answers.py` принимает `--model <имя>`, `--provider`, `--cloud`, `--method`, `--ids`, `--tag`; в отчёте раздел «Граница модели» (схема, verify, токены, стоимость) и таблица вопросов без ответа. `scripts/probe_models.py`: пробный прогон кандидатов, `reports/model_probe.md`.

### Выбор модели (`reports/model_probe.md`, 5 вопросов, оба метода)

Цены AITunnel, ₽ за 1 млн токенов ввод / вывод, aitunnel.ru/models на 12.12.2026.

| модель | класс | цена | лучший метод | схема | verify | прошёл | с на ответ |
|---|---|---|---|---|---|---|---|
| `qwen3.5-9b` | ноутбук | 17 / 25 | function_calling | 5/5 | 4/4 | 5/5 | 2,2 |
| `gpt-oss-20b` | ноутбук | 6 / 26 | function_calling | 5/5 | 3/4 | 5/5 | 1,7 |
| `mistral-nemo` | ноутбук | 5,8 / 6 | json_schema | 5/5 | 3/5 | 3/5 | 4,2 |
| `llama-3.2-3b-instruct` | ноутбук | 10 / 66 | json_schema (вызова инструментов у провайдера нет, HTTP 404) | 5/5 | 2/5 | 3/5 | 3,8 |
| `qwen3.7-plus` | эталон | 8,83 / 176,16 | нет хорошего: рассуждающая, обрезается и зовёт лишние инструменты | 3/5 | 1/1 | 4/5 | 26 |
| `gpt-5.4-mini` | эталон | 15 / 900 | оба одинаково, взят function_calling | 5/5 | 4/4 | 5/5 | 1,8 |

Основная модель класса «ноутбук»: **`qwen3.5-9b`, `function_calling`**. Она же стоит по умолчанию для Ollama (`qwen3.5:9b`), так что облачная оценка мерит ту модель, что пойдёт в продукт. `json_schema` у неё хуже: verify 2/4 против 4/4. Эталон: **`gpt-5.4-mini`**. `mistral-nemo` и `llama-3.2-3b` на вопрос без ответа отвечают, а не отказывают.

Neural Deep проверен одним вызовом (`qwen3.6-35b-a3b-noreason`, `function_calling`): ответ прошёл схему и verify.

### Оценка: 60 вопросов, поиск e5 (`reports/answers_eval_*_e5*.md`)

| | без модели | `qwen3.5-9b`, k=1 | `gpt-5.4-mini`, k=1 | `qwen3.5-9b`, k=3 |
|---|---|---|---|---|
| дата прогона | 13.12 | 13.12 | 12.12 | 12.12 |
| прошли (pass@1) | 43/60 (0,717) | **58/60 (0,967)** | 52/60 (0,867) | 0,900 |
| pass@3 / pass^3 | | | | 0,900 / 0,900 |
| услуги и синтетика / трудовые | 0,714 / 0,722 | 0,976 / 0,944 | 0,905 / 0,778 | 0,952 / 0,778 |
| recall / precision опоры | 0,827 / 0,316 | 0,895 / 0,859 | 0,837 / 0,692 | 0,823 / 0,733 |
| цитаты дословно и без чужих номеров | 1,000 | 1,000 | 1,000 | 1,000 |
| нет отказа на вопросах с ответом | 1,000 | 0,959 | 0,980 | 0,973 |
| отказы на 11 вопросах без ответа | 0/11 | **11/11** | 9/11 | 33/33 |
| ответ прошёл схему | | 60/60 | 56/56 | 168/168 |
| answered/partial прошли verify | | 46/48 | 41/47 | 111/132 |
| вызовов модели, ошибок границы | 0 | 60, 0 | 56, 0 | 168, 0 |
| секунд на ответ | | 2,4 | 1,8 | 1,6 |
| стоимость прогона | | 1,70 ₽ | 6,47 ₽ | 4,65 ₽ |

Прогоны `gpt-5.4-mini` и `qwen3.5-9b` с k=3 сняты 12.12.2026, на коде без денежного блока раздела 19 и проверки правовых слов раздела 22, и не перепрогонялись: с основной строкой они прямо не сравнимы.

Что видно:

- Отказ через `not_found` работает: основная модель отказала на всех 11 вопросах без ответа (и 33 из 33 при k=3), ни разу не «натянула» ответ. Порог владельца (не меньше 8 из 11) выполнен, проверка фрагментов моделью (CRAG) по этой причине не нужна. Эталон «натянул» 2 ответа со статусом `partial` (`guard_insurance_none`, `svc_warranty_none`): частичный ответ на вопрос, которого в договоре нет.
- pass@3 = pass^3: при температуре 0 ответы от прогона к прогону не меняются, k=3 здесь мерит стабильность, а не разброс.
- Precision опоры 0,32 без модели и 0,86 с моделью: модель ссылается на 2–3 нужных фрагмента вместо шести найденных.
- Оба провала основной модели от поиска: `ads_small_business_share` (процитирован не тот пункт, промах e5 из `reports/retrieval_exp_v2.md`) и `lab_d_contact_silence` (нужные пункты 1.10 и 7.3.1 в выдаче e5 на местах 37 и 25, модель ответила `not_found`, показаны фрагменты).
- Эталон не лучше основной модели на этом наборе: проверки кодом и узкая схема выравнивают модели, разница уходит в отказы.

### Договор владельца

Проверено одним вопросом через API (загружен обезличенный трудовой договор, его хэш в списке разрешённых): `cloud_allowlisted=2`, облако вызвано один раз, ответ `mode=llm`, `provider=dev_cloud`. Тот же файл без списка: облако не вызвано, ответ извлечением с оговоркой «Документ не из открытого набора». Каталог данных проверки удалён; ответы и текст договора в репозиторий и отчёты не попали.

### Проверка

`tests_v2/test_models.py` на настоящих `ChatOpenAI` и `ChatOllama` поверх `httpx.MockTransport`, без сети: оба метода, обрезанный ответ, отказ, `content_filter`, два вызова инструмента и вызов в `json_schema`, ответ вне схемы (повторяемый), 429 и 503 с повтором, предел повторов, 401 и 302 без повтора, тайм-аут без повтора, обрыв связи, ключ из `.env` с пробелами, проверка каталога `/models`, Ollama: `think=False` и `format`, обрезание, проверка перед вызовом; граф с адаптером пишет токены в трассу без текста. `tests_v2/test_model_boundary.py`: список разрешённых (из списка проходит, не из списка нет, файла нет: только открытые наборы, битая строка: ошибка), настройки и `/api/health`. В `tests_v2/test_eval_answers.py` тест таблицы вопросов без ответа и стоимости.

### Ограничения

- Ollama живьём не проверялась. Время на ноутбуке будет другим, облачные секунды его не предсказывают.
- Облачная `qwen3.5-9b` у AITunnel может отличаться от `qwen3.5:9b` в Ollama квантованием и шаблоном чата.
- Смысл ответа кодом не проверяется: судья (лекция 7) не подключён.

## 18. Условия моделью: structured output + SGR

Правила (`app/analysis.py:_extract_fields`) ищут условия по словам и не отличают «условие есть» от «в шаблоне пропуск» и «условия нет»: «Цена договора: ______ рублей» для них найденная цена. Модуль `punkt_v2/fields.py` добавляет модель, но решения о том, что показать, остаются за кодом.

### Как устроено

1. **Правила** считаются всегда: это базовая линия и запасной результат.
2. **Кандидаты** на каждое условие: поиск по описанию условия (`DESCRIPTIONS`, тот же e5 или поиск по словам, что у вопросов) до 4 фрагментов плюс до 3 фрагментов правил; фрагменты с инструкцией для ИИ отбрасываются.
3. **Группы** (`GROUPS`): «стороны и предмет», «деньги», «сроки», «ответственность и споры». Один вызов модели на группу, итого **4 вызова на договор** (у услуг 10 условий, у трудового 16); при ошибке схемы один повтор на группу, всего не больше 8.
4. **Схема** собирается под документ (`create_model`): по полю на условие, порядок полей SGR: `source_ids` (один Literal из ID фрагментов группы) → `status` (`present | blank | absent | conflict`) → `value` (до 300 знаков) → `note` (вопрос контрагенту или оговорка). Literal один на группу, а не на условие: модель иногда ссылается на кандидата соседнего условия, и при своём Literal у каждого условия Pydantic отклонял бы ответ целиком.
5. **Проверка кодом** (`check_condition`): `present` и `conflict` только с опорой и со значением, которое дословно лежит в опоре или проходит защиты ответов (числа, суммы с периодом и оговорками, номера пунктов, ссылки, инструкции); юридические слова («законодательство», «ТК РФ») допустимы, только если они есть в опоре, правовая оценка запрещена (общая проверка `punkt_v2/legal_words.py`, раздел 22). `conflict` требует двух фрагментов. `blank` требует пропуска («___», «(указать», «(дата)», «А/Б») в процитированном тексте, значение не показывается; `present`, у которого пропуск в самом значении, считается `blank`. `absent` без значения, опора отбрасывается; «нет» против однозначной суммы, найденной правилами, отклоняется. Неуверенный OCR в опоре: модель за человека не решает. Не прошло: `status=unclear`, `mode=rules`, показан результат правил с оговоркой и кодом причины.
6. Облачной модели только открытые данные (`open_data_gate`, как в графе вопроса). Цитата, пункт, страница берутся из хранилища по ID.

Версия промпта и схемы: `fields-v2.2` (`fields.PROMPT_VERSION`).

### Оценка (`scripts/eval_fields.py --model ...`, 134 записи, 11 документов, поиск e5)

| | правила | qwen3.5-9b | gpt-5.4-mini |
|---|---|---|---|
| статус из четырёх верен | не различают | **74%** (99/134) | 63% (84/134) |
| «в шаблоне пропуск» → blank | 0 из 46 | **38 из 46** | 20 из 46 |
| «условия нет» → показано «нет» | 9 из 17 | 7 из 17 | 10 из 17 |
| «есть / нет» верно (что видит пользователь) | 93% | 92% | 93% |
| пункт верен | 88% (102/116) | 92% (107/116) | 95% (109/115) |
| значение совпало | не сравнивается | 80% (20/25) | 78% (21/27) |
| ответ модели принят проверкой | | 94% (126/134) | 90% |
| вызовов / стоимость прогона | 0 | 44 / 2,49 ₽ | 49 / 9,91 ₽ |

Потолок: эталонный пункт среди кандидатов в 93% (109/117). Отчёты: `reports/fields_eval_rules.md`, `reports/fields_eval_aitunnel_qwen3.5-9b.md` (`fields-v2.2`), `reports/fields_eval_aitunnel_gpt-5.4-mini.md` (снят на `fields-v2.1`, где подпись условия ещё бралась регуляркой правил, не перепрогонялся), обвязка на заглушке `reports/fields_eval_stub.md`. Эталон написал ИИ-исполнитель, человек его не проверял.

Что видно по ошибкам:
- У gpt-5.4-mini остаются ошибки схемы (11 из 49 вызовов); причина не разобрана (вероятно, длина `value` или больше 4 `source_ids`).
- Правовые слова в значении условия («руководствуется законодательством») допустимы, только если то же слово стоит в пункте (раздел 22); слово из соседнего корня («законодательными актами») не проходит, и такое значение показывается от правил.
- Пропуски моделей: «есть» в неполных документах (`44_ddd_usloviya`, `44_ventilyaciya_usloviya`) модель находит там, где эталон считает «нет»; у 223-х договоров эталон считает начало действия заполненным («с момента заключения»), а модель видит пропуск в «начале оказания услуг»: спорная разметка, эталон человек не проверял.

### Как встроено в разбор

- **Отдельный шаг после правил, а не внутри разбора.** `punkt_v2/jobs.py`: разбор заканчивается условиями и замечаниями правил, документ сразу `partial` («Готово с ограничениями»), вопросы и выгрузка доступны. Если модель настроена и `PUNKT_V2_FIELDS_MODEL` не `0` (по умолчанию `1`), `analysis.fields_model.state = "pending"` и документ ставится в свою очередь (поток `punkt-v2-fields`). Почему так: на ноутбуке с Ollama четыре вызова занимают минуты, ждать их ради результата правил незачем; очередь разбора следующих документов тоже не ждёт. Синхронный вариант проще, но держал бы документ в «Разбираем» и блокировал вопросы (409) всё это время.
- **Облачные ворота** проверяются до постановки в очередь (`_model_plan`): не пустили, значит `state = "skipped"`, `reason = "cloud_not_allowed"`, модель не вызывается. Причина любого отказа (нет модели, флаг `0`, ворота, профиль без тем рисков) пишется в спан `jobs.model_gate` трассы разбора.
- **Запись только в свой запуск.** Шаг пишет `doc["fields"]`, только если у документа тот же `run_id`, статус готов и не менялись текст (`source_revision`), тип и сторона. Новый разбор («Повторить анализ», смена стороны) или удаление: шаг останавливается перед следующей группой (`stop()` → `document_changed`) и ничего не пишет.
- **Срок** `FIELDS_DEADLINE_SECONDS`: облако 180 с, Ollama 900 с (иначе 300 с); проверяется перед каждой группой, идущий вызов ограничен тайм-аутом адаптера (60 и 120 с). Условия групп, до которых не дошло, остаются от правил (`model_reason = "timeout"`).
- **Итог** в `analysis.fields_model`: `state` (`pending`, `done`, `failed` если модель ни разу не ответила из-за ошибок, `skipped`, `interrupted` если сервер остановили во время шага: это выставляется при следующем старте), `reason`, `calls`, `llm_count`, `rules_count`, токены, `duration_ms`. Предупреждение «Ключевые условия уточняет модель» меняется на «уточнила» или на «найдены правилами, без модели».
- **Поля документа** (`fields.to_document_fields`): состав и порядок как у правил, статусы словаря правил (`present` → `found`, `blank` → `unclear` со значением «В шаблоне не заполнено», `absent` → `missing` со значением «В договоре такого условия нет», `conflict` → `conflict`), поэтому `app/brief.py`, подробный интерфейс `/classic` и выгрузки `app/exporting.py` читают их как есть. Свои ключи поля: `fill` (статус модели; `unclear`, если проверка кодом отклонила ответ), `found_by` (`model` или `rules`), `note` (вопрос контрагенту), `model_reason`.
- **Интерфейс** (`punkt_v2/static/simple.js`, `termView`, `fieldsNote`): подписи «Найдено», «В шаблоне не заполнено» (с текстом пункта, где пропуск), «В договоре нет», «Есть противоречие», «Неясно»; под условием пункт и страница и «нашла модель» или «нашли правила». Пока шаг идёт, строка «Модель уточняет условия» и опрос раз в 3 с, обновляется только блок «Главное в договоре».
- **Трассы**: корень `jobs.fields` (провайдер, модель, версия промпта, `llm_count`, `rules_count`, токены, `fallback`) и спан `fields.group` на каждую группу (`group`, `condition_count`, `candidate_count`, `attempt`, `input_tokens`, `output_tokens`, `error_code`, `llm_count`). Токены берутся из `ChatStructuredModel.last_usage`, он свой у каждого потока: вопросы и условия зовут одну модель параллельно.
- **Время** на живой проверке (qwen3.5-9b через AITunnel, форма ПП 858 из `data/labor`): правила готовы за 13 с, условия моделью ещё 22 с, 4 вызова, около 14,4 тыс. входных токенов. Подтверждено моделью 14 условий из 16; 7 незаполненных граф формы показаны как «В шаблоне не заполнено», правила все их считают найденными. Скриншот: `reports/v2_screens/conditions_model_pp858.png`.

Риски встроены тем же шагом (раздел 21): после условий в том же потоке идёт шаг рисков.

### Проверка

`tests_v2/test_fields.py`: порядок полей SGR и Literal группы в JSON-схеме, отказ лишнего поля и чужого ID; проверка кодом по всем статусам (числа не из опоры, пропуск, «нет» против суммы правил, конфликт из одного фрагмента, OCR, юридические слова только из договора, пропуск в значении); сборка кандидатов (поиск + правила, порядок в договоре, фильтр инъекций); путь на заглушке: 4 вызова, повтор при ошибке схемы, без повтора при обрезанном ответе, облаку только открытые данные. `tests_v2/test_fields_app.py`: шаг в разборе через API.

## 19. Денежные вопросы трудовых: блок `money_unclear` только при спорной сумме

### Зачем

В типовых формах трудовых договоров (Роструд) сумма оклада и премии не заполнена («оклад в размере ____ рублей»). Правила (`_extract_fields` в `app/analysis.py`) ставят окладу и премии статус `unclear` в двух разных случаях: суммы противоречат друг другу, или суммы в пункте нет вовсе. Если блокировать модель в обоих случаях, вопросы о сроках и способе выплаты по пустой форме получают только извлечение, а денежная ветка `_extractive_answer` отвечает окладом и премией и выбрасывает найденные пункты о сроках.

### Как устроено (`punkt_v2/qa_graph.py`)

- `money_conflict`: блок, только если у оклада, премии или цены статус `unclear` и в источниках поля есть суммы (разные или с разным периодом и налогом) или неподтверждённое распознавание. Пустая графа формы модель не блокирует. Защита «модель не выбирает одну сумму из противоречащих» действует: при спорной сумме блок срабатывает и на вопрос о сроках, потому что модель могла бы назвать одну из сумм.
- Узел `extract`: денежный вопрос трудового договора без слов о сумме (`_AMOUNT_QUESTION`: сколько, размер, оклад, премия…) получает найденные фрагменты, а не ответ «Оклад / Премия».
- Тема «сроки выплаты» (`TOPICS`) узнаёт пустые дни формы («____ и ____ числа») и формулу «плату в порядке и в сроки» (ст. 22 ТК РФ).

Вариант «звать модель при спорной сумме с требованием `status=partial`» не взят: он снимает защиту, а в наборе нет ни одного вопроса, где она мешала бы при настоящем противоречии.

### Оценка (поиск e5, 60 вопросов)

Вопросы о выплатах по пустым формам (`lab_b_pay_dates`, `lab_m_pay_duties`, `lab_d_pay_weekend`) и `aero_price_fixed` (цена в форме тоже пустая) проходят и без модели (извлечением), и с `qwen3.5-9b` (ответом модели): `reports/answers_eval_none_e5.md`, `reports/answers_eval_qwen3.5-9b_e5.md`. Отдельный прогон этих четырёх вопросов с моделью: `reports/answers_eval_qwen3.5-9b_e5_money.md`, 4 из 4.

### Проверка

`tests_v2/test_qa_graph.py`: `money_conflict` (одна сумма, пустая графа, две суммы, неуверенный OCR), пустая графа не блокирует модель, спорная сумма блокирует (на вопрос о сроках показан пункт о сроках, на вопрос о сумме показаны обе суммы), вопрос о сроках без модели получает фрагменты, тема «сроки выплаты» в формулировках формы.

## 20. Подтверждение распознанного текста, запись чисел в verify, тема оклада

Договоры владельца для этих проверок (обезличенный `.pages` и скан) и ответы по ним лежат вне репозитория (`%LOCALAPPDATA%\punkt-private\`).

### Подтверждение распознанного текста

Фрагменты скана с низкой уверенностью Tesseract получают пометку `needs_review` (порог в `app/parsing.py`), и граф не зовёт модель по такому тексту: на скане договора владельца (7 страниц) с пометкой 80 из 94 фрагментов. Пометка остаётся (осторожно для денег), но человек может её снять.

Кроме низкой уверенности, пометку `needs_review` с признаком `ocr_latin` получает фрагмент скана, где в русской строке есть слово с подменой букв (`punkt_v2/segment.py: mark_latin_in_russian`): Tesseract в таких словах уверен, и порог уверенности их не ловит. Ловится смесь алфавитов в слове, слово целиком из латинских двойников русских букв («He» вместо «не», «ero»), строчное «3a» с цифрой и «BI» вместо «Ы». Не помечаются сокращения без русских двойников (KPI, HR), коды заглавными с цифрами (DEMO-01), римские номера разделов, адреса почты и сайтов, строки, где латиницы больше половины от кириллицы (английский текст). Подтверждение человеком снимает пометку, как у остальных.

- API (`punkt_v2/api.py`): `POST /api/documents/{id}/spans/{span_id}/confirm` (поля `expected_revision`, `source_revision`) и `POST /api/documents/{id}/ocr-review` (`source_revision`, необязательный `file_id`): все фрагменты с пометкой в документе или одном файле. Отметка `_ocr_review` в формате модуля `app/` (ревизия и SHA-256 текста фрагмента), её проверяет `app/source_coverage.py:ocr_text_reviewed` по текущему тексту. CSRF, «тот же сайт» и лимиты общие для всех изменяющих запросов. Устаревшая `source_revision` или ревизия фрагмента: 409; чужой файл: 404.
- Граф (`punkt_v2/qa_graph.py`): узел `scope` пропускает фрагменты через `confirmed_view`: подтверждённый текст скана идёт дальше как `quality=reviewed`. Блок `ocr_needs_review` в `retrieve` ставит только неподтверждённое распознавание (`ocr_unconfirmed`). `money_conflict` тоже смотрит на подтверждённый текст: одна сумма модель не блокирует, две разные суммы блокируют.
- Сброс: новая загрузка даёт новый документ без отметок; повторное чтение файла создаёт новые фрагменты; другой текст фрагмента не совпадает с хэшем отметки.
- Интерфейс (`app/static/app.js`, только для `engine: v2`): в обзоре блок «Проверка распознавания» под условиями, в нём предупреждение, кнопка «Я проверил распознанный текст» (окно подтверждения на весь документ) и список «Проверить по одному». Окно сверки фрагмента («Проверить текст») открывается, текст в нём только для чтения: исправить текст нельзя (раздел 11), подтвердить можно. Замечание «Нужно подтвердить распознанный текст» не показывается, когда все его фрагменты подтверждены (`punkt_v2/documents.py`); в хранилище и выгрузке DOCX оно остаётся. Снимок: `reports/v2_screens/11_ocr_confirm_button.png` (копия открытого `employment_scan.pdf` с добавленным шумом: чистый образец распознаётся без пометок).

### Запись чисел в verify

`_numeric_claims_supported` (`app/analysis.py`) сравнивает числа ответа и цитат как набор фактов и отклонил бы верный ответ, где модель пишет то же число иначе: «40-часов» и «40 часов», «09 час. 00 мин.» и «09:00», «за месяц» и «за один месяц». `number_writing` приводит оба текста к одной записи: убирает прописную копию «28 (двадцать восемь)», дефис между числом и единицей, время «09:00» пишет как «9 час 00 мин», «два»…«десять» перед словом цифрой (кроме составных «двадцать восемь»), «один/одну» только перед единицей времени, «за/через/в течение месяц» как «1 месяц». `model_text_supported` зовёт `_safe_model_text` на приведённых текстах, а цитаты в кавычках и денежную проверку на исходных. Отрицательные тесты: другое число часов, другое время, другой срок, другая сумма, другой период суммы, недословная цитата отклоняются. Ответ «за месяц» при «за 2 месяца» в договоре отклоняется.

### Тема «размер оплаты»

В `TOPICS` тема `salary`: вопрос о размере («оклад», «какая у меня зарплата», «сколько я буду получать», «оплата труда»), источник: поле правил `salary`, затем пункты с «оклад», «тарифная ставка». Вопрос только о сроках («когда платят зарплату») и о сверхурочных её не включает.

### Оценка

На 60 вопросах набора тема оклада не срабатывает; общие цифры в разделах 17 и 22. Договоры владельца, `qwen3.5-9b`, k=3, после подтверждения скана: нужный пункт процитирован в 9 из 9 вопросов с ответом у обоих договоров; ответ моделью прошёл verify в 9 из 11 вопросов у `.pages` (во всех трёх прогонах) и в 7, 8 и 8 из 11 у скана; отказы на вопросах без ответа у скана 2 из 2. Вопрос о зарплате на скане блокирует `money_conflict`: в пункте об окладе две разные суммы.

### Проверка

`tests_v2/test_qa_graph.py`: подтверждённый и неподтверждённый скан, изменённый текст, деньги, запись чисел с отрицательными случаями, тема оклада. `tests_v2/test_ocr_review.py`: маршруты, CSRF и чужой сайт, файл и фрагмент, 409 и 404, сброс при новой загрузке и новом чтении, вопрос до и после подтверждения на заглушке. `node scripts/test-frontend.cjs`: кнопка подтверждения показывается только при `engine: v2`.

## 21. Риски моделью: темы из кода, правовая опора от кода

Правила (`app/analysis.py:_risks`) знают несколько формулировок: одностороннее изменение, автопродление, испытание дольше трёх месяцев, разные ставки неустойки. Штрафы работнику, отпуск короче 28 дней, полную материальную ответственность, запрет конкуренции они не видят. Модуль `punkt_v2/risks.py` добавляет модель, но список проверок и правовые нормы задаёт код.

### Как устроено

1. **Темы** (`TOPICS`): трудовой договор 11 тем (взгляд работника), услуги 7 тем. У темы описание с критерием риска (запрос поиска и подсказка модели), слова темы (регулярка), правовая опора одной-двумя фразами со ссылкой на статью, URL источника сверки, вопрос контрагенту по умолчанию. Опоры сверены 13.12.2026: ТК РФ по официальному снимку `data/legal/tk_corpus.json` (actual.pravo.gov.ru, редакция от 25.05.2026, действует до 01.03.2027), ГК РФ и АПК РФ по consultant.ru (официального снимка этих кодексов в репозитории нет). Автопродление в темы не вошло: общей нормы нет, его проверяют правила. Ст. 783 ГК РФ текстом не подтвердилась и не используется.
2. **Кандидаты** на тему: поиск по описанию (e5 или поиск по словам) до 4 фрагментов, до 3 фрагментов со словами темы, до 2 фрагментов замечаний правил той же темы (`RULE_TOPICS`).
3. **Группы** (`GROUPS`): у трудового 3 вызова модели, у услуг 2. Схема под документ, порядок полей SGR: `source_ids` (Literal группы) → `verdict` (`risk | no_risk | unclear`) → `severity` → `why` → `question`. Модели опора темы даётся без номеров статей (`model_basis`): иначе она переписывает их в свой текст.
4. **Проверка кодом** (`check_risk`): у «риска» есть опора, хотя бы один процитированный фрагмент со словами темы (иначе `sources_off_topic`), без неуверенного OCR. Текст `why` и `question` проходит `safe_text`: каждое число есть в процитированных фрагментах или в сверенной опоре темы (числительные опоры словами тоже считаются, «трёх» = 3; единицы не сверяются: «за 3 дня» при «за 3 календарных дня» проходит), номера пунктов только из фрагментов, без ссылок, инструкций и правовых утверждений (`_LEGAL_ASSERTION`). Правовой вывод внутри фразы («…, что противоречит ст. 72 ТК РФ») код отрезает, фразы с иероглифами выбрасывает (`clean_model_text`, отметка `why_repaired`). Если от `why` ничего не осталось, замечание не показывается. Плохой вопрос заменяется вопросом темы из кода.
5. **Встраивание** (`punkt_v2/jobs.py`): тот же фоновый поток, что у условий, шаг идёт за условиями (`_run_step` общий для обоих). Ворота облака, срок, проверка запуска (`same_run`), трассы (`jobs.risks` и `risks.group` с токенами), флаг `PUNKT_V2_RISKS_MODEL` (по умолчанию 1). Профили кроме трудового и услуг: `risks_model.state = skipped`, `reason = profile_not_supported`. Причина отказа обоих шагов в спане `jobs.model_gate` трассы разбора.
6. **Замечание модели** (`to_document_findings`): `id = rule_id = model:<тема>`, `title` из темы, `explanation` = почему, `action` = вопрос контрагенту, `severity`, `source_ids`, `legal_refs` (ссылки опоры: в полном DOCX строка «Правовая ссылка: …»), `status`, `note`; свои ключи `found_by`, `topic`, `legal_basis`, `legal_source`, `legal_checked_on`. Замечания правил остаются, у них `found_by = rules`; замечание правил той же темы с общей опорой получает `superseded_by`, простой интерфейс его не повторяет (в `/classic` и выгрузках оно есть). Решения пользователя по замечаниям модели переносятся по id: разбор правилами сохраняет их в `_model_decisions`, шаг рисков подставляет.
7. **Интерфейс** (`simple.js`: `findingView`, `risksNote`): заголовок и важность («Важно», «Стоит уточнить», «Мелочь»), почему это важно, «Спросите контрагента: …», пункт и страница, «нашла модель» или «нашли правила», «Что говорит закон: …» (текст опоры из кода). Пока шаг идёт: «Модель проверяет риски по списку тем»; если рисков нет: «Модель проверила 11 тем рисков и не нашла замечаний». Скриншоты: `reports/v2_screens/risks_employment_risky.png`, `risks_services.png`.

### Оценка (`scripts/eval_risks.py`, эталон `data/eval/risks_v2.json`)

Эталон: 18 договоров, 174 записи (риск 28, нет 110, нельзя понять 36): 3 формы Роструда, 6 трудовых из `data/labor`, 5 договоров госзакупок, учебные `employment.txt` и `services.txt`, 2 синтетических договора с заложенными нарушениями и ловушками (`data/samples/employment_risky_a.txt`, `_b.txt`, `generate_risky.py`). Разметку сделали ИИ-исполнители, человек не проверял; 64 спорных места выписаны отдельно для проверки человеком (вне репозитория).

| | правила | qwen3.5-9b, `risks-v1.1` |
|---|---|---|
| найдено рисков | 32% (9/28) | 68% (19/28) |
| точность | 100% (9/9) | 90% (19/21) |
| ложные тревоги (эталон «нет») | 0% (0/110) | 2% (2/110), обе на спорной разметке |
| верный пункт | 100% (9/9) | 95% (18/19) |
| трудовые / услуги: найдено | 38% / 25% | 81% / 50% |
| «риск» отклонён проверкой кодом | | 17% (6/36) |
| pass^3 на 5 договорах | | 89% (42/47), прогоны не расходились |
| стоимость прогона с повторами | 0 | 4,54 ₽ (74 вызова) |

Промпт рисков (`risks-v1.1`: критерии риска в описаниях тем услуг, сверка числительных опоры цифрами) правился после разбора ошибок на этом же эталоне, отдельного отложенного набора нет, поэтому цифры оптимистичны: на новых договорах они будут ниже. Отчёт `reports/risks_eval_aitunnel_qwen3.5-9b.md`.

### Проверка

`tests_v2/test_risks.py`: темы (опора со ссылкой, источник, каждая тема в одной группе, модели опора без статей), порядок полей SGR и Literal; проверка кодом по всем причинам отказа, вырезание правового вывода, числительные, иероглифы; путь на заглушке (группы, токены в спанах, срок), ошибки модели и ворота облака; поля замечания, перенос решения, `superseded_by`; через API: шаг рисков, сводка, оба DOCX, `/classic`, трасса без текста договора, перенос решения при повторном разборе, флаг 0, профиль без тем, сбой модели. `node scripts/test-simple-ui.cjs`: `findingView`, `risksNote`. Живая проверка через API (qwen3.5-9b): `employment_risky_a.txt` 5 замечаний модели (испытание, зарплата раз в месяц, премия, удержания, полная ответственность), правила по испытанию и премии помечены `superseded_by`; `services.txt` замечание о подсудности; закрытый трудовой договор 1 замечание (результаты вне репозитория).

## 22. Правовые слова в ответах и условиях: слово из пункта можно, оценку нельзя

Правило (решение владельца, строгий вариант): правовое слово из процитированного пункта повторять можно; оценки закона и номера статей модель своими словами не пишет никогда.

### Зачем

Общая защита модуля `app/` (`_LEGAL_ASSERTION` в `_safe_model_text`) отклоняет текст модели целиком при любом правовом слове, даже повторённом из пункта («в соответствии с законодательством»), а регулярка без границы слова ловит «ничтож» внутри «уничтожение». Сравнение по первым буквам совпавшей фразы, наоборот, пропустило бы оценку «Это условие соответствует законодательству» при пункте «в соответствии с законодательством РФ». Поэтому для ответов, условий и вопросов контрагенту правовые слова проверяет своя функция.

### Как устроено: `punkt_v2/legal_words.py`, `legal_words_supported(text, support)`

Одна проверка для ответа (`qa_graph.model_text_supported`), значения условия и вопроса контрагенту (`fields.check_condition`). Она идёт вместе с `_safe_model_text(..., has_law=True)`: `has_law` отключает правовую проверку `_safe_model_text`, остальные защиты (числа, суммы, номера пунктов, ссылки, инструкции) остаются. Опора: только процитированные фрагменты.

Пропускает:
- правовое слово, которое есть в опоре в другом падеже («законодательства» при «законодательством», «Трудовому кодексу» при «Трудовым кодексом»); слова сравниваются целиком после снятия окончания;
- «в соответствии с законодательством» (после «соответств…» сразу «с»: это пересказ);
- термин договора «законный представитель», «законные интересы», «законная сила», если он есть в опоре;
- ссылку на статью, если статья с тем же номером есть в опоре.

Не пропускает:
- слово, которого нет в опоре: «закону», если в пункте только «законодательством», и наоборот; «законодательством», если в пункте «законодательными актами»;
- оценку: «соответствует / не соответствует / противоречит / нарушает закон», «законно / незаконно», «правомерно», «недействительно», «ничтожно», «закон запрещает», «обеспечивает законность». Допустима только дословная выдержка: тот же оборот в опоре в той же форме и с тем же «не» перед ним. Поэтому «соответствует закону», вырезанное из «не соответствует закону», не проходит, и для условия проверка идёт до проверки «значение дословно в опоре»;
- номер статьи, которого нет в опоре.

Сознательно строго: сокращение «ТК РФ» при «Трудовым кодексом» в пункте не проходит (другое слово).

### Оценка (`qwen3.5-9b`, AITunnel)

| | значение | отчёт |
|---|---|---|
| 60 вопросов: прошло | **58/60** | `reports/answers_eval_qwen3.5-9b_e5.md` |
| отказы на вопросах без ответа | 11/11 | там же |
| ответ моделью прошёл verify | **46/48** | там же |
| условия: статус из четырёх | 74% (99/134) | `reports/fields_eval_aitunnel_qwen3.5-9b.md` |
| условия: пропуск в шаблоне → blank | 38/46 | там же |
| условия: пункт верен | 92% (107/116) | там же |
| договор владельца `.pages`, k=3: verify прошли | 9/11 во всех трёх | вне репозитория |
| скан после подтверждения, k=3: verify прошли | 7, 8, 8 из 11 | вне репозитория |

Примеры ответов на 60 вопросах, которые повторяют правовое слово из пункта и проходят verify: `guard_rosgvardia`, `lab_m_liability` («законодательством»), `ads_unilateral_refusal` («Гражданским кодексом РФ», ст. 95 закона № 44-ФЗ из пункта), `lab_b_dismissal_grounds` («Трудовому кодексу РФ»). В `guard_damage` слово «уничтожение» не принимается за «ничтожно». Все они пересказывают пункт, оценок нет. Оба провала (`ads_small_business_share`, `lab_d_contact_silence`) от поиска (раздел 17).

Условия: значение `rostrud_td_bessrochnyj`, local_acts («руководствуется законодательством» при пункте «законодательными актами») отклоняется, и условие показывается от правил: слово модели должно стоять в пункте. Подробно в `reports/fields_eval_aitunnel_qwen3.5-9b.md`.

На скане договора владельца при повторе с теми же кандидатами один и тот же вопрос то проходит verify, то нет: это разброс модели (текст ответа в трассу не пишется).

### Проверка

`tests_v2/test_legal_words.py`: слово из пункта, падежи, разные слова, только опора, обрезка с «не», термин, статьи, защиты чисел, ссылок и инструкций при `has_law=True`, условие и вопрос контрагенту.
