# «Пункт»: архитектура

Состояние на 25.12.2026; таблицы замеров подписаны своими датами. Сквозной путь «загрузить → разобрать → спросить → скачать DOCX» работает на Windows 11 (Python 3.12.10) без модели и с моделью. Разбор правилами готов сразу, после него модель в фоне уточняет ключевые условия (раздел 18) и ищет риски по темам (раздел 21). Коротко о программе: [README.md](../README.md). Установка и настройки: [SETUP.md](SETUP.md). Замеры: [EVALUATION.md](EVALUATION.md).

**Что читать.** Чтобы понять, как устроен продукт: раздел 1 (раскладка), 4–6 (граф вопроса, схема ответа, граница модели), 18 и 21 (условия и риски моделью), 26 (компьютер или облако), 34–36 (стороны и исправления 25.12). Остальные разделы это журнал решений и замеров по датам, их читают по надобности; где старый раздел расходится с разделами 35 и 36, верны новые.

Главные места и код к ним:

| Что | Раздел | Код |
|---|---|---|
| вопрос и ответ: граф LangGraph | [раздел 4](#4-граф-вопроса-langgraph) | [qa_graph.py](../punkt_v2/qa_graph.py) |
| что можно отправить модели и какой ответ принять | [раздел 6](#6-граница-вызова-модели) | [model_boundary.py](../punkt_v2/model_boundary.py) |
| условия: схема SGR и проверка кодом | [раздел 18](#18-условия-моделью-structured-output--sgr) | [fields.py](../punkt_v2/fields.py) |
| риски: темы и нормы из кода | [раздел 21](#21-риски-моделью-темы-из-кода-правовая-опора-от-кода) | [risks.py](../punkt_v2/risks.py) |
| «Поискать ещё»: модель ищет без тем и перепроверяет себя | [раздел 40](#40-ещё-стоит-прочитать-модель-ищет-без-списка-тем-27122026) | [more_risks.py](../punkt_v2/more_risks.py) |
| вторая сторона и смена стороны без модели | [раздел 35](#35-темы-второй-стороны-и-смена-стороны-без-модели-25122026) | [risks.py](../punkt_v2/risks.py), [type_topics.py](../punkt_v2/type_topics.py) |
| компьютер или облако, потолок расходов | [раздел 26](#26-модель-на-этом-компьютере-или-в-облаке-потолок-расходов) | [modes.py](../punkt_v2/modes.py), [cloud_guard.py](../punkt_v2/cloud_guard.py) |

## 1. Раскладка

| Путь | Что это | Раздел |
|---|---|---|
| `app/` | модуль чтения файлов (PDF, DOCX, TXT, сканы через Tesseract), правил условий и замечаний (`app/analysis.py`), защит текста модели (`_safe_model_text`, `_numeric_claims_supported` и др.), хранилища SQLite и экспорта отчётов (DOCX/HTML/JSON) | 2 |
| `punkt_v2/` | сервер, разбор, граф вопроса, поиск, шаги модели | |
| `punkt_v2/settings.py` | настройки из переменных окружения `PUNKT_V2_*` и значения по умолчанию | 6 |
| `punkt_v2/model_boundary.py` | граница модели: какие документы можно отдать облаку, приём ответа, заглушка | 6 |
| `punkt_v2/models.py` | адаптеры `ChatOpenAI` (AITunnel, Neural Deep) и `ChatOllama` за `StructuredModel` | 17 |
| `punkt_v2/qa_schemas.py` | Pydantic: схема ответа модели и ответа API | 5 |
| `punkt_v2/qa_graph.py` | граф LangGraph вопроса; подмешивает пункты по теме вопроса к выдаче поиска | 4, 19, 20 |
| `punkt_v2/api.py`, `__main__.py` | FastAPI и запуск uvicorn; интерфейс `punkt_v2/static` на `/`, `/classic` перенаправляет на `/` | 3, 12 |
| `punkt_v2/runtime.py`, `jobs.py`, `documents.py`, `locking.py` | состояние сервера, очередь разбора и фоновые шаги модели, вид документа, замок каталога | 12, 18 |
| `punkt_v2/convert.py` | приём ODT, RTF, DOC и Pages через LibreOffice | 14 |
| `punkt_v2/scan_prep.py` | подготовка скана или фото к распознаванию: выравнивание, снятие тени, 300 dpi | 9, 12 |
| `punkt_v2/segment.py` | нарезка фрагментов по пунктам, сноски, колонтитулы PDF | 15 |
| `punkt_v2/retrieval.py` | поиск e5 (по умолчанию) и поиск по словам (legacy, BM25 из `app/retrieval.py`) | 7, 16 |
| `punkt_v2/fields.py` | условия договора моделью с проверкой кодом | 18 |
| `punkt_v2/risks.py`, `type_topics.py` | риски моделью по темам из кода; темы аренды, поставки и подряда | 21, 24 |
| `punkt_v2/legal_words.py` | правовые слова в тексте модели: слово из пункта можно, оценку нельзя | 22 |
| `punkt_v2/source_marks.py` | служебные пометки «s1» в тексте модели | 23, 25 |
| `punkt_v2/other_sums.py` | вторая сумма того же условия в пункте, на который модель не сослалась | 18 |
| `punkt_v2/answer_check.py`, `number_check.py` | точные сверки ответа: числа с единицей и периодом, даты, номера пунктов, цитаты; несовпадение словами возвращается модели | 37 |
| `punkt_v2/calculator.py` | подсчёт для ответа: модель называет числа и формулу, код сверяет и считает | 39 |
| `punkt_v2/answer_review.py` | вторая проверка ответа той же моделью, по умолчанию выключена | 38 |
| `punkt_v2/more_risks.py` | «Поискать ещё»: поиск невыгодных мест без списка тем и перепроверка | 40 |
| `punkt_v2/kind.py` | тип договора и названия сторон: спрашивает модель, когда код их не узнал | 41 |
| `punkt_v2/modes.py` | переключатель «Без модели / На этом компьютере / В облаке»: разбор и вопрос до конца идут с моделью, выбранной в начале | 26 |
| `punkt_v2/cloud_guard.py` | ворота в облако для каждого запроса: разрешение, которое отзывает переключатель, и потолок расходов с учётом в SQLite | 26 |
| `app/word_edits.py` | список правок Word «было / стало» для страницы и отчёта, без модели | 32 |
| `punkt_v2/traces.py` | локальные трассы JSONL и просмотрщик | 8, 13 |
| `punkt_v2/static/` | интерфейс (`simple.js`) | 18, 21, 25 |
| `requirements-v2.txt`, `requirements-v2-e5.txt` | зависимости сверх `requirements.lock` (LangGraph, LangChain, `tzdata`, OpenCV для подготовки сканов); пакеты поиска e5 | 10, 16 |
| `tests_v2/`, `tests/` | тесты Python: сервер (`tests_v2`) и модули `app/`, которыми он пользуется (`tests`), 1807 и 672 теста. Тесты страницы `scripts/test-simple-ui.cjs` и `tests_v2/demo-ui.cjs`, всего 78. Те же проверки и сборку пакета запускает `.github/workflows/ci.yml` | |

Запуск и тесты (из корня репозитория):

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r <lock без хэшей + colorama>   # см. раздел 9
.venv\Scripts\python -m pip install -r requirements-v2.txt
.venv\Scripts\python -m pip install -r requirements-v2-e5.txt   # поиск e5 (раздел 16); без него работает поиск по словам
.venv\Scripts\python -m punkt_v2                    # http://127.0.0.1:8790/, модель Ollama
$env:PUNKT_V2_PROVIDER='dev_cloud'; $env:PUNKT_V2_MODEL='qwen3.5-9b'; .venv\Scripts\python -m punkt_v2  # облако (раздел 17)
.venv\Scripts\python -m pytest -q tests_v2
$env:PUNKT_READING_FONT='C:\Windows\Fonts\arial.ttf'; .venv\Scripts\python -m pytest -q tests   # раздел 9
node scripts/test-simple-ui.cjs
.venv\Scripts\python -m punkt_v2.qa_graph          # печать схемы графа (mermaid)
```

Тесты запускать через `python -m pytest` из корня репозитория: так в `sys.path` попадают и `app`, и `punkt_v2`.

### Остальные папки и файлы

| Путь | Что это | Зачем |
|---|---|---|
| `scripts/eval_*.py`, `scripts/check_*_set.py`, `scripts/retrieval_exp.py`, `scripts/probe_models.py`, `scripts/smoke_v2_documents.py` | оценка на наборах `data/eval`, проверка целостности наборов, опыт с поиском, проба моделей, прогон документов через сервер | числа в [EVALUATION.md](EVALUATION.md) |
| `data/goszakupki`, `data/labor`, `data/lease` | открытые договоры: госзакупки, трудовые формы и образцы, формы аренды и найма | материал для оценки и ручной проверки |
| `data/real/` | два настоящих обезличенных договора: трудовой в формате Pages и скан договора | проверка на настоящих договорах, описание в [data/real/README.md](../data/real/README.md) |
| `data/sides/` | десять коротких выдуманных договоров | набор «стороны»: кому невыгодно условие |
| `data/samples/` | синтетические примеры и их генераторы (`generate_samples.py`, `generate_risky.py`) | учебные примеры сервера (`/api/samples/{kind}`), тесты |
| `data/eval/` | наборы для оценки | описание в [data/eval/README.md](../data/eval/README.md) |
| `data/legal/tk_corpus.json` | официальный снимок ТК РФ (actual.pravo.gov.ru) | по нему сверены правовые опоры рисков в `punkt_v2/risks.py`; по папке `data/legal` сервер понимает, что запущен из исходников, и берёт учебные примеры из `data/samples` |
| `reports/` | отчёты оценки и снимки экрана | |
| `deploy/` | демо на сервере: образ, compose, Caddy, образец `.env` | инструкция: [docs/DEPLOY.md](DEPLOY.md) |
| `docs/` | документы, список в [README](../README.md#тесты-и-документы) | |
| `запуск/` | кнопки установки и запуска для Windows и macOS, общий помощник `служебное/helper.py` | |
| `requirements.lock` | зависимости модуля `app/` и pytest, с хэшами | установка, CI |
| `pyproject.toml` | описание пакета: модули `app` и `punkt_v2`, команда `punkt` запускает то же, что `python -m punkt_v2` | установка пакетом, CI |
| `package.json` | команды `npm run check` и `npm run test:ux` для тестов интерфейсов | CI |
| `.github/workflows/ci.yml` | проверки на GitHub: тесты Python и интерфейсов, сборка и пробный запуск пакета | CI |

Сервер не пользуется, оставлено на всякий случай:

- `app/tk_corpus.py` и `scripts/refresh_tk_corpus.py`: обновить снимок ТК РФ, когда выйдет новая редакция (сохранённая действует до 01.03.2027), и заново сверить опоры рисков;
- `data/legal/ru_core.json` (выдержки ТК и ГК РФ), `app/resources/samples/` (учебные примеры для установки пакетом), `build-requirements.lock` (сборка пакета в CI), подписи к проверке по ТК РФ в `app/exporting.py`.

### Как строится отчёт по документу

Правила работают всегда; модель уточняет их отдельными шагами, и каждый её ответ проверяет код.

- **Главные условия.** Сначала правила (`app/analysis.py`), затем `fields.py` в фоне: 4 вызова модели на договор у трудовых и услуг, 3 у аренды, поставки и подряда. Не подтвердила, ошиблась или не уложилась в срок (облако 3 мин, Ollama 15 мин): остаётся результат правил с пометкой.
- **Замечания о рисках.** Правила, затем `risks.py`: темы и правовая опора заданы кодом, модель выбирает фрагменты, объясняет своими словами и называет, какой стороне условие невыгодно. Какую сторону выбрал человек, модель не знает: показать ли замечание, решает код. Последняя группа тем написана для второй стороны (работодатель, исполнитель, арендодатель, поставщик, подрядчик), это лишний вызов модели на договор.
- **Ещё стоит прочитать.** Только по кнопке: `more_risks.py` спрашивает модель о договоре целиком, сразу за обе стороны, находит цитату в тексте и отдельным вызовом перепроверяет каждое место. При перепроверке модель не видит ни своего вывода, ни стороны. Код проверяет только точное: цитата есть, пункт есть, команд для ИИ нет, повтора с замечанием нет.
- **Ответы на вопросы.** Граф в разделе 4.
- **Выгрузка.** «Мой итог» и полный отчёт DOCX собирает код (`app/exporting.py`). Предложения «было / предлагается» в полном отчёте есть только у части замечаний правил: это шаблоны без модели, а не готовая редакция.

Модель выбирает фрагменты, код подставляет цитаты, номера пунктов и страницы. Он сверяет числа, единицы, периоды ставок, даты, ссылки на пункты и фразы в кавычках. Если нужен расчёт, модель называет исходные числа и формулу. Код сверяет числа с договором или вопросом и считает сам. Смысл вывода и полноту расчёта эти проверки не гарантируют. Если код находит другую дату окончания того же договора или работ, он добавляет её с цитатой.

## 2. Что берётся из модуля `app/`, что своё в `punkt_v2`

Правило: чистые модули `app/` (без POSIX-вызовов и без глобального состояния) `punkt_v2` **импортирует**, а не копирует. Общее для правил и модели (тип договора, состав условий, стороны, буквы-двойники) правится в самом `app/`; остальное `punkt_v2` делает поверх него: нарезка по пунктам после парсера (раздел 15), подготовка сканов до парсера, приведение записи чисел перед проверкой (раздел 20), своя проверка правовых слов (раздел 22).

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
| `app/review_history.py`, `app/risk_help.py`, `app/observability.py`, `app/config.py`, `app/text_safety.py` | импорт | архив решений при смене стороны или типа, подсказки к замечаниям, журнал, лимиты и проверки адресов, запрет управляющих символов |
| `app/tk_corpus.py` | только в `scripts/refresh_tk_corpus.py` | обновление снимка ТК РФ `data/legal/tk_corpus.json`, по которому сверены правовые опоры `punkt_v2/risks.py`; сервер его не загружает |

Своё в `punkt_v2`: сервер `api.py` (адреса по контракту раздела 3), очередь `jobs.py` («прочитать → нарезать → индекс e5 → правила», затем шаги модели), замок каталога данных `locking.py` (раздел 9).

## 3. Контракт API для интерфейса

Интерфейс один: `punkt_v2/static`, адрес `/`. Прежний подробный (`app/static`) отключён 14.12.2026 и удалён 24.12.2026 (есть в истории git): `/classic` отвечает 307 на `/`. API при удалении не менялся, поэтому в таблице есть поля и запросы, которые слал только он. Ниже адреса на пути «загрузить → дождаться разбора → спросить → выгрузить DOCX». Все изменяющие запросы шлют заголовок `X-CSRF-Token` из `/api/health`; при 403 с `code: "csrf"` интерфейс перечитывает токен и повторяет запрос один раз. Ошибки: JSON `{"detail": ..., "code": ...}` или `{"detail": {"code", "message"}}`.

| # | Метод и адрес | Что шлёт интерфейс | Что ждёт в ответе | Обработчик в `punkt_v2/api.py` |
|---|---|---|---|---|
| 1 | `GET /api/health` | ничего | `csrf_token`, `engine: "v2"`, `mode` (`rules` даёт зелёный «Базовый разбор»), `model`, `model_available`, `model_check`, `model_error`, `fields_model`, `risks_model`, `retriever`, `cloud_any_document`, `ocr`, `limits{max_file_mb,max_files,max_request_mb,max_documents}`, `preview` | `health` |
| 2 | `GET /api/documents` | ничего | `{"documents": [...]}`: `id,title,created_at,updated_at,version,parent_id,profile,party,status,stage,synthetic,file_count,finding_count` | `documents` → `doc_summary` (`documents.py`) |
| 3 | `GET /api/legal`, `GET /api/settings` | ничего | остались от удалённого подробного интерфейса. Правовая база: `review_status: "unavailable"`; настройки здесь только читаются, меняется одно место модели (п. 13) | `legal`, `read_settings` |
| 4 | `POST /api/documents` (multipart) | `files` (1–12), `profile`, `party`, `operation_id`; для новой редакции `parent_id` | 202 и документ целиком (как п. 6) | `upload_documents` |
| 4а | `POST /api/samples/{employment\|services}` | ничего | 202 и документ | `sample`; удобно для демо |
| 5 | `GET /api/documents/{id}` с `If-None-Match` | ETag прошлого ответа | 200 + `ETag` или 304. Опрос идёт, пока `status` ∈ `queued, parsing, analyzing, cancelling` или шаг модели `pending` (раздел 18); конец: `ready`, `partial`, `error`, `cancelled` | `document` → `present_document` (`documents.py`) |
| 6 | (тело документа) | | поля, которые читает интерфейс: `id, status, stage, progress, source_revision, files[]{id,name,pages,…}, spans[]{id,text,clause,page,file_id,…,text_reviewed}, title, profile, party, version, synthetic, fields, findings[], suggestions[], analysis{fields_model,risks_model,…}, brief, messages[], notes, questions, chat_draft, edit_tokens{title,profile,party,notes,questions,chat_draft}, updated_at, created_at, run_id, error_code, processing_started_at, coverage, legal_snapshot`. От удалённого подробного интерфейса остались `sol_report: null`, `sol_messages: []`, `clause_audit` отсутствует | |
| 7 | `PATCH /api/documents/{id}` | изменённые поля и их токены: `{"party": …, "expected": {"party": <токен>}}`; так меняются сторона, тип, название и заметки. Подробный интерфейс перед каждым вопросом слал ещё `chat_draft` | документ с новыми `edit_tokens`; 409 `edit_conflict` при чужой правке | `patch_document` |
| 8 | `POST /api/documents/{id}/ask` | `{question}`; можно передать `client_request_id` и `source_revision` | ответ (схема `qa_schemas.Answer`): `id, question, answer, citations[]{source_id,text,clause,page,file_name}, mode (llm\|extractive\|unavailable), limitations[]`, плюс `source_scope, source_revision, client_request_id, model, provider, retriever, trace_id`. Ответ **сохраняется** в `messages` документа: интерфейс показывает историю из документа. Повтор с тем же `client_request_id` возвращает сохранённый ответ | `ask` |
| 9 | `POST /api/documents/{id}/cancel` | ничего | документ со `status: "cancelling"` | `cancel` |
| 10 | `GET /api/documents/{id}/files/{file_id}/pages/{n}.png`, `…/original` | ссылка | картинка страницы, исходный файл; нужны, чтобы показать цитату на странице | `page_image`, `original` |
| 11 | `GET /api/documents/{id}/export?format=docx\|html\|json` и `?view=brief&format=docx\|html\|txt` | ссылка | файл, `Content-Disposition: attachment; filename="punkt-report-v{version}.docx"` | `export` → `export_report` / `export_brief` |
| 12 | `POST /api/documents/{id}/spans/{span_id}/confirm`, `POST /api/documents/{id}/ocr-review` | `source_revision` (и `expected_revision` у фрагмента, необязательный `file_id` у всего документа) | документ с подтверждённым распознанным текстом (раздел 20) | `confirm_span`, `review_ocr` |
| 13 | `PATCH /api/settings` | `{"place": "none" \| "local" \| "cloud", "cloud_consent": …}`, переключатель «где работает модель» (раздел 26) | то же, что `/api/health`; 409 без согласия, ключа, цены или на потолке расходов | `switch_model` |

Чего в v2 нет (список в разделе 11), то отвечает 501 `not_in_v2`, как и любой неизвестный `/api/*`: `/clause-audit*`, `/sol-*`, `/suggestions*`, `PATCH /spans/*`. Интерфейс эти адреса не вызывает. Решения и заметки к замечаниям идут через `PATCH /api/documents/{id}/findings/{finding_id}` (раздел 12).

## 4. Граф вопроса (LangGraph)

Файл `punkt_v2/qa_graph.py`. Это AI workflow из лекции 4: порядок шагов и все развилки решает код, модель заполняет один шаг. Агентом граф не является.

Та же логика словами. Синим отмечены шаги с вызовом модели, самопроверка модели по умолчанию выключена.

```mermaid
flowchart TD
    question(["Вопрос обычными словами"])
    scope["Код: какие файлы договора можно использовать<br/>(scope)"]
    error(["Сообщение об ошибке: договор не загружен или изменился, пока вы читали"])
    retrieve["Код: поиск до 10 фрагментов по смыслу вопроса,<br/>у короткого договора все условия<br/>(retrieve)"]
    ask_model["Модель: выбирает фрагменты и пишет короткий ответ<br/>(ask_model)"]
    calculate["Модель даёт числа и формулу, код проверяет и считает<br/>(calculate)"]
    verify["Код: сверяет числа, даты, номера пунктов и цитаты с фрагментами<br/>(verify)"]
    compose["Код: добавляет к ответу цитаты, пункты и страницы из договора<br/>(compose)"]
    extract["Код: показывает найденные фрагменты дословно<br/>(extract)"]
    finalize["Код: все ли цитаты из этого договора<br/>(finalize)"]
    answer(["Ответ или фрагменты договора с пунктом и страницей"])

    question --> scope
    scope -->|"использовать нечего"| error
    scope --> retrieve
    retrieve -->|"фрагменты найдены"| ask_model
    retrieve -->|"модели нет, ничего не найдено, скан не подтверждён или в вопросе команда для ИИ"| extract
    ask_model -->|"ответ не по форме: один повтор"| ask_model
    ask_model -->|"без расчёта"| verify
    ask_model -->|"нужен расчёт"| calculate
    calculate --> verify
    ask_model -->|"«в договоре не нашла», сбой или повтор не помог"| extract
    verify -->|"проверка пройдена"| compose
    verify -->|"не сошлось: один повтор с замечаниями"| ask_model
    verify -->|"не сошлось и во второй раз"| extract
    compose --> finalize
    extract --> finalize
    finalize --> answer

    classDef code fill:#f3f4f6,stroke:#6b7280,color:#111827
    classDef model fill:#dbeafe,stroke:#2563eb,color:#111827
    classDef edge fill:#ffffff,stroke:#111827,color:#111827
    class scope,retrieve,verify,compose,extract,finalize code
    class ask_model,calculate model
    class question,error,answer edge
```

Модель отвечает по заданной форме: текст и ссылки на фрагменты. Она видит до 10 найденных фрагментов, а если условия договора вместе не длиннее 12 000 знаков, то все. Неподтверждённый скан и обращения к ИИ в добавку не попадают. Если ответ не сходится с пунктами, код объясняет ошибку модели. Если исправление не помогло, человек видит фрагменты договора. Если верен только расчёт, код может показать его без пересказа модели.

Обычно хватает одного вызова модели. Возможны один повтор из-за ошибки формата и одно исправление по замечаниям кода. Для расчёта нужны ещё один или два вызова. При выключенной самопроверке это до пяти вызовов на вопрос. На новом наборе версия для сдачи сделала 238 вызовов на 180 вопросов с учётом повторов, в среднем 1,32.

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
	calculate(calculate)
	verify(verify)
	compose(compose)
	extract(extract)
	finalize(finalize)
	__end__([<p>__end__</p>]):::last
	__start__ --> scope;
	ask_model -.-> calculate;
	ask_model -.-> extract;
	ask_model -.-> verify;
	calculate --> verify;
	compose --> finalize;
	extract --> finalize;
	retrieve -.-> ask_model;
	retrieve -.-> extract;
	scope -.-> __end__;
	scope -.-> retrieve;
	verify -.-> ask_model;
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
| `scope` | какие файлы и фрагменты можно использовать; подтверждённый распознанный текст помечается `quality=reviewed` (раздел 20) | `capture_source_scope` (`app/chat_scope.py`), `confirmed_view` |
| `retrieve` | поиск фрагментов (e5 или по словам, раздел 16), подмешивание пунктов по теме; решает, можно ли звать модель | `retrieve_spans` (`app/retrieval.py`) или `E5Search`, фильтр `_INJECTION`, запрет модели при неподтверждённом распознавании (`ocr_unconfirmed`); у короткого договора модель получает все условия (раздел 36) |
| `ask_model` | вызов модели по схеме с ID найденных фрагментов; перед вызовом облака проверка, можно ли отдать ему документ (раздел 6) | `open_data_gate`, `_alias_sources` (`app/analysis.py`), `make_answer_schema` |
| `calculate` | подсчёт, если модель его попросила: числа и формула от модели, сверка и счёт от кода | `calculator.py` (раздел 39) |
| `verify` | точные сверки текста модели с пунктами | `strip_source_marks` (раздел 23), `answer_check.answer_remarks` (раздел 37), `other_end_dates` (раздел 36) |
| `compose` | ответ модели + цитаты из хранилища | `_answer` → `_citation` (`app/analysis.py`) |
| `extract` | откат без модели: найденные фрагменты дословно | `_extractive_answer` (`app/analysis.py`) |
| `finalize` | все цитаты из разрешённой области; версия промпта (`qa-answer-v2.4`) и поиск в ответ | `validate_answer_scope` (`app/chat_scope.py`) |

Условные рёбра и куда ведёт каждая ошибка:

| Откуда | Условие | Куда |
|---|---|---|
| `scope` | источники изменились (409), выбран чужой или пустой файл (422/409), нет текста | `END` с `error`: API вернёт этот код, модель не зовём |
| `retrieve` | нет модели (режим правил), поиск пуст, инструкция для ИИ в вопросе, неподтверждённое распознавание | `extract` |
| `retrieve` | иначе | `ask_model` |
| `ask_model` | ошибка схемы или JSON (`retryable`), попыток < 2 | `ask_model` (один повтор с подсказкой) |
| `ask_model` | обрезан ответ, отказ, лишний вызов инструмента, сеть, любое исключение, запрет облака для документа (строгий режим, раздел 6), вторая ошибка схемы | `extract` |
| `ask_model` | модель ответила `status: not_found` | `extract` (честный отказ: показываем фрагменты) |
| `ask_model` | ответ по схеме, `needs_calculation=true`, расчёта ещё не было | `calculate`, затем `verify` |
| `ask_model` | ответ по схеме | `verify` |
| `verify` | нет цитат, URL, инструкция, номер пункта, число, период или дата не из цитат | `ask_model` (один повтор с замечаниями), во второй раз `extract` |
| `verify` | проверка пройдена | `compose` |
| `finalize` | цитата вне области документа | `END` с `error` 502 |

Состояние `QAState`: поле `limitations` с reducer `operator.add`, оговорки копятся со всех узлов и попадают в ответ.

Подмешивание по теме (`TOPICS`, `topic_spans` в `qa_graph.py`): для трудового договора и вопросов про сроки выплаты, размер оплаты (раздел 20), место работы, срок договора, испытательный срок и режим работы узел `retrieve` ставит впереди выдачи поиска до двух фрагментов, которые правила уже нашли по этой теме (заголовки разделов не берутся). Без модели ответ начинается словами «Ближайшие фрагменты договора; прямого условия может не быть», а не «Найдены следующие условия»: отказ «в договоре этого нет» говорит только модель (`status=not_found`).

С 25.12 поиск даёт два списка: `nearest` (найденное, показывается под отказом) и `candidates` (что видит модель). Повтор после ответа не по схеме называет модели саму ошибку. Под отклонённым ответом первыми идут пункты, на которые сослалась модель (раздел 36).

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
| `ollama` (по умолчанию, модель `qwen3.5:9b`) | продукт | только `http://127.0.0.1:…` или `[::1]` (`PUNKT_V2_OLLAMA_URL`, по умолчанию `http://127.0.0.1:11434`), проверка `validate_local_url` (`app/config.py`) при чтении настроек | любые |
| `dev_cloud` | облако: включают на странице с согласием (раздел 26), кнопкой 2 или при запуске; оценка | OpenAI-совместимый сервер (AITunnel или Neural Deep), ключ из окружения или `.env` | любые; с `PUNKT_V2_CLOUD_OPEN_DATA_ONLY=1` только открытые наборы и локальный список владельца |

Как это обеспечено кодом:

1. `PUNKT_V2_PROVIDER=dev_cloud` включается только явно и только с явной `PUNKT_V2_MODEL`. Сервер выбирается `PUNKT_V2_CLOUD=aitunnel|neuraldeep` (по умолчанию `aitunnel`), адреса зашиты в `models.CLOUDS` (произвольный URL из окружения не принимается), ключ `AITUNNEL_KEY` или `NEURAL_DEEP_API_KEY` из окружения или `.env` проекта.
2. По умолчанию облаку уходит **любой загруженный документ** (решение 14.12.2026: облако заменяет локальную модель, пока идёт разработка). Интерфейс об этом говорит: `/api/health` отдаёт `cloud_any_document`. До 14.12 действовал только строгий режим, сейчас его включает `PUNKT_V2_CLOUD_OPEN_DATA_ONLY=1`.
3. Строгий режим. `OpenDataRegistry.from_dirs()` при старте считает SHA-256 **содержимого** всех файлов `data/samples`, `data/goszakupki`, `data/labor`, `data/lease`, `data/real` и добавляет хэши из локального списка владельца `%LOCALAPPDATA%\punkt-private\cloud_allowlist.txt` (путь меняется `PUNKT_V2_CLOUD_ALLOWLIST`; строка `sha256 комментарий`; нет файла: только открытые наборы; строка не по формату: запуск с облаком отказывает, на странице облако не включается с объяснением). Узел `ask_model` и шаги условий и рисков перед вызовом облачной модели вызывают `open_data_gate`: каждый файл документа (`files[].sha256`, его считает загрузка) должен быть в этом списке, пустой список тоже отказ. Переименованный договор пользователя не пройдёт: сверяется содержимое, а не имя. При отказе модель не вызывается, ответ строится извлечением с оговоркой.
4. При старте `disable_remote_tracing()` выставляет `LANGSMITH_TRACING`, `LANGCHAIN_TRACING`, `LANGSMITH_TRACING_V2`, `LANGCHAIN_TRACING_V2` в `false`: `langsmith` ставится вместе с `langchain-core` и умеет слать трассы в облако.
5. `accept_structured_reply` принимает ответ `with_structured_output(..., include_raw=True)` только если он не обрезан (`done_reason` / `finish_reason` = `length`), без `refusal` и `content_filter`, без лишних вызовов инструментов (в `json_schema` ни одного, в `function_calling` ровно один) и разобран по схеме. Ошибка схемы помечена `retryable`, граф даёт один повтор.

Защиты вызова модели: где они в `app/` и как сделаны в `punkt_v2`.

| Защита | В `app/` | В `punkt_v2` |
|---|---|---|
| только loopback, без пароля, параметров, пути | `app/config.py`: `validate_local_url` | `Settings.from_env` |
| запрет облачных моделей Ollama (`:cloud` в имени, `remote_host` в `/api/show`) | `app/llm.py`: `_remote_model`, `LocalLLM.health` | `models.make_ollama_model`: перед каждым вызовом `LocalLLM(...).health()`; модель не установлена или облачная → `ModelBoundaryError` с кодом из health |
| без прокси и редиректов | `app/llm.py`: `LocalLLM._request` (`trust_env=False`, `follow_redirects=False`) | `ChatOllama(client_kwargs={"trust_env": False, "follow_redirects": False})`: клиент `ollama` по умолчанию **следует** редиректам и берёт прокси из окружения (проверено по исходнику `ollama/_client.py` 0.6.5); для облака `ChatOpenAI(http_client=httpx.Client(trust_env=False, follow_redirects=False))` |
| явный адрес | | всегда передавать `base_url`: без него клиент берёт `OLLAMA_HOST` из окружения и подставляет `OLLAMA_API_KEY` |
| отказ от обрезанного ответа, tool call, отказа | `app/llm.py`: `_completion` | `accept_structured_reply` |
| thinking у Qwen выключен | `app/llm.py`: `payload["think"] = False` | `ChatOllama(reasoning=False)`: передаёт `think=False` (исходник `langchain_ollama/chat_models.py`, 1.2.0) |
| откат без модели при любом сбое | `app/analysis.py`: `answer_question` | узел `ask_model` ловит любое исключение → `extract` |
| цитата из источника, проверка чисел и сумм | `app/analysis.py`: `_citation`, `_safe_model_text`, `_monetary_claims_supported` | узлы `verify`, `compose` |
| область файлов до и после ответа | `app/chat_scope.py` | узлы `scope`, `finalize` |
| одна генерация за раз (память ноутбука) | `app/llm.py`: `_GENERATION_LOCK` | `models._OLLAMA_LOCK` |

## 7. Поиск

| Шаг | Где | Решение |
|---|---|---|
| e5 (`intfloat/multilingual-e5-small`) | `punkt_v2/retrieval.py`, `E5Search` | основной поиск по умолчанию (раздел 16) |
| поиск по словам (legacy, BM25) | `app/retrieval.py` (стеммер, синонимы, буст номера пункта) | запасной путь, если e5 недоступен, и по выбору `PUNKT_V2_RETRIEVER=legacy` |
| RRF (слияние BM25 и e5, `k = 60`) | нет в коде | по замеру хуже e5 одного: MRR 0,741 против 0,879 на 42 вопросах |
| реранкер (cross-encoder mmarco) | нет в коде | по всем 42 вопросам разница с e5 в пределах шума (MRR 0,891 и 0,879), на test хуже (0,798 против 0,929), вопрос в 36 раз дольше |

Варианты сравнивались по recall@k и MRR на `data/eval/retrieval_v2.json` (`reports/retrieval_exp_v2.md`): e5 даёт recall@5 0,933 и MRR 0,879 против 0,686 и 0,647 у поиска по словам. На трудовом наборе (18 вопросов) e5 0,786 и 0,836 против 0,679 и 0,628; на втором трудовом наборе (32 вопроса, `reports/labor_2_eval.md`) 0,964 и 0,870 против 0,821 и 0,681. `retrieve` остаётся одним узлом графа: внутри цепочка поиска, снаружи список кандидатов.

## 8. Трейсы

Свой JSONL, наружу ничего. Пишет обработчик колбэков LangChain (`BaseCallbackHandler`, `on_chain_start/end/error`, `on_llm_end`). LangGraph сам вызывает его на каждый узел и передаёт `run_id` и `parent_run_id`, так что дерево спанов получается без ручной разметки узлов. Журнал `logs/events.jsonl` в каталоге данных, тот же, куда пишет события `app/observability.py`; только разрешённые поля.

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

**Установка.** `pip install --require-hashes -r requirements.lock` на Windows падает: pytest требует `colorama`, его в lock нет. Поэтому ставятся те же версии без хэшей плюс `colorama==0.4.6` (`grep -E "^[a-zA-Z].*==" requirements.lock | sed 's/ .*//'`, команда в [SETUP.md](SETUP.md#windows)). Правильное исправление: пересобрать lock с маркером `colorama; sys_platform == "win32"`.

**Модуль `app/` на Windows.** Тесты `tests/` (13.12.2026, Tesseract 5 установлен, `PUNKT_READING_FONT=C:/Windows/Fonts/arial.ttf`): 639 прошли, 3 не рассчитаны на Windows. Не рассчитаны на Windows два теста: `test_parsing.py::test_spawned_parser_and_tesseract_never_inherit_model_credentials` подменяет `tesseract` shell-скриптом, а `test_engine_audit.py::test_diff_is_lossless_for_unicode_whitespace_empty_and_bounded_long_input` с очень длинной строкой даёт две ошибки на запуске (по одной на параметр): pytest кладёт имя теста в переменную окружения, а на Windows она не длиннее 32 767 знаков. На Linux проходят все: `tests_v2` и `tests` вместе 989 прошли, 2 пропущены (нет пакетов поиска по смыслу), Ubuntu 24.04, Python 3.12, Tesseract с `rus` и `eng`, LibreOffice (13.12.2026). На 24.12.2026 на Windows все тесты `tests/` проходят, один пропущен (подменяет `tesseract` shell-скриптом).

**Что в `app/` завязано на POSIX и как это обходит `punkt_v2`:**

| Место | Проблема | Как в `punkt_v2` |
|---|---|---|
| замок каталога данных | `fcntl` на Windows нет | `punkt_v2/locking.py`: `msvcrt.locking(fd, LK_NBLCK, 1)` на Windows, `fcntl.flock` на POSIX; обе блокировки снимает ОС при падении процесса |
| `app/parsing.py`: `_stop_worker` | `os.killpg` только под `os.name == "posix"`, на Windows `terminate()` убивает только процесс чтения; запущенный им `tesseract` доживает сам | отмена через `threading.Event` и `process.terminate()` из `parse_file`; остановка дерева процессов (`taskkill /T`) не сделана (раздел 11) |
| `app/parsing.py`: `_parse_worker` | лимиты `resource` (CPU, память) только на POSIX | на Windows остаётся тайм-аут `parse_timeout` |
| `app/parsing.py`: `_find_font` | нет путей Windows | `settings.ensure_reading_font()` при старте ставит `PUNKT_READING_FONT` на `%WINDIR%\Fonts\arial.ttf` (или `DejaVuSans.ttf`), если переменная не задана |
| `app/tk_corpus.py`: `ZoneInfo("Europe/Moscow")` | без пакета `tzdata` падает `ZoneInfoNotFoundError` | `tzdata` в `requirements-v2.txt` |
| `app/config.py`: `default_data_dir` | на Windows `~\.local\share\punkt` | `settings.default_data_dir`: Windows `%LOCALAPPDATA%\Punkt\v2`, macOS `~/Library/Application Support/Punkt-v2`, Linux `$XDG_DATA_HOME/punkt-v2` или `~/.local/share/punkt-v2`; переопределяется `PUNKT_V2_DATA_DIR` |

Блокировка и отмена: один процесс uvicorn (`workers=1`), блокировка каталога данных на `msvcrt`, очередь разбора в одном рабочем потоке, шаги модели в своём потоке, отмена через `threading.Event`, который проверяется между шагами разбора; чтение файла идёт в отдельном процессе `spawn` (`app/parsing.py`).

**Сканы.** Tesseract ищется в PATH, языки `rus` и `eng` (`/api/health`, поле `ocr`). Если в `%LOCALAPPDATA%\Punkt\v2\tessdata_best` (или `PUNKT_TESSDATA_BEST`) лежат точные модели `rus`, `eng`, `osd`, сервер направляет на них `TESSDATA_PREFIX` (`settings.ensure_tessdata_best`). До `parse_file` скан или фото готовит `punkt_v2/scan_prep.py`: 300 dpi, поиск листа и выпрямление перспективы, выравнивание наклона, снятие тени, выпрямление строк; результат серый многостраничный TIFF. Готовятся изображения и PDF без текстового слоя; любая ошибка подготовки ведёт к чтению исходного файла, причина пишется в спан `jobs.prepare_scan`.

PDF с текстом читается без распознавания, кроме страниц, где текста меньше 25 знаков или картинки занимают больше четверти площади. Такая страница распознаётся целиком, и результат сверяется с текстом PDF (`app/parsing.py: _visible_words`, `_layer_matches`). Текст PDF берётся, если каждое его слово видно на странице, вне этих слов Tesseract ничего не прочитал, уверенно распознано не меньше 20 слов и не больше 5% распознанных слов и 10% чисел расходятся с текстом PDF. Иначе остаётся распознанный текст с пометками, как у скана: на картинке есть своя надпись, кодировка текста испорчена или под сканом лежит чужое распознавание, цифры которого никто не сверял. Времени это не экономит: Tesseract читает страницу в обоих случаях. Распознавать одну картинку без текста быстрее, но так надпись поверх рисунка иногда не находится.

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

Адреса этих разделов отвечают 501 `not_in_v2` (раздел 3); экраны к ним были только в удалённом подробном интерфейсе:

- аудит по ТК РФ (вкладка «tk», `/clause-audit*`);
- отчёт и чат Sol (вкладка «sol», получатель Sol в чате, `/sol-*`);
- предложения правок к замечаниям (вкладка «edits», кнопка «Предложить правку», `/suggestions*`);
- «Спросить о фрагменте» и вопрос по выделенной фразе (`selection` в `/ask` → 501 с просьбой снять выделение);
- исправление распознанного текста («Уточнить текст», `PATCH /spans/*`); подтвердить распознанный текст можно (раздел 20);
- добавление файлов к комплекту (`document_id` в загрузке → 501); новая редакция (`parent_id`) работает;
- смена из интерфейса имени модели, адресов и сроков: они задаются переменными `PUNKT_V2_*` при запуске. На странице меняется только место модели: без неё, на компьютере или в облаке (`PATCH /api/settings`, раздел 26).

Кроме того:

- правовая база не подключена: `/api/legal` отвечает «не подключена», у ответов на вопросы нет `legal_refs`; правовую опору рисков задаёт код тем (раздел 21);
- `include_legal`, `require_model`, `expected_model` в вопросе принимаются; `require_model=true` без модели: 503;
- смысл ответа при работе приложения не проверяется: судья (лекция 7) есть только в оценке, `scripts/eval_meaning.py`;
- Ollama живьём не проверялась, только тестами на подменённом сервере (раздел 17);
- отмена чтения останавливает процесс чтения, но не дерево процессов: запущенный им `tesseract` на Windows доживает сам (раздел 9).

### Ограничения программы

Ограничения замеров собраны в [EVALUATION.md](EVALUATION.md#ограничения-замеров).

- **Темы второй стороны проверяют себя узкими словами.** Код принимает такой риск, только если в пункте есть ожидаемый оборот. Сказанное другими словами не проходит, и страница пишет, что тему «проверка не подтвердила».
- **Условие против первой стороны, найденное темой второй, не показывается.** Например, «работник может уволиться только за три месяца»: тема написана для работодателя, и за работника замечания не будет, даже если страница пишет, что замечаний нет.
- **Противоречия в договоре.** Если пункты расходятся в сроке или месте работы, модель просят назвать оба, но она не всегда это замечает. Кодом проверяется только вторая дата окончания.
- **Число из вопроса.** Срок, сумму или дату, которых в договоре нет, ответ может повторить, только если рядом назвал величину того же вида из приложенного пункта: «5 000 рублей, а не 10 000», «уволитесь через год, раньше трёх лет». Одно «да, 10 000 рублей» не показывается, вместо него видны пункты. Известное ограничение: ответ «Да, штраф 10 000 рублей, а не 5 000» при 5 000 в договоре программа пропустит, потому что верное число в нём тоже названо. Пункт с верным числом стоит рядом.
- **Каждый вопрос отдельно.** Прошлые вопросы и ответы видны на странице, но при новом ответе программа их не учитывает. Уточнение вроде «а если позже?» задавайте полным вопросом.
- **Юрист тексты тем и норм не смотрел.**
- **Готовых правок «было / предлагается» от модели нет.** Для спора с контрагентом есть вопрос к нему.
- **«Поискать ещё».** Код сверяет цитату и номер пункта. Смысл перепроверяет та же модель. Договоры длиннее 18 тысяч знаков она читает по частям и может не заметить связи между ними. Качество на длинных договорах отдельно не измеряли. Скорость на своём компьютере тоже не измеряли.
- **Правовая опора.** ТК РФ сверен по официальному снимку (actual.pravo.gov.ru, редакция от 25.05.2026), ГК РФ и АПК РФ по consultant.ru. Нормы тем второй стороны сверены 25.12, цитаты и источники в [data/legal/second_side_articles.json](../data/legal/second_side_articles.json). Правовой базы норм в приложении нет, опору тем задаёт код.
- **Сканы и фото.** Нужен Tesseract. Проверено на двух сканах и синтетических фото, настоящих снимков телефоном в замерах нет. Страница читается 4–5 с. Пометка «Проверьте текст» ставится на весь фрагмент, поэтому на плохом скане помечена заметная часть. Исправить распознанный текст нельзя, только подтвердить.
- **Чтение файлов Word.** Договор с правками в режиме исправлений читается так, как если бы все правки приняли; сами правки перечислены над разбором. В список входят только они: если контрагент менял текст без режима исправлений, нужна прежняя версия договора, а двух файлов «Пункт» не сравнивает. Правок в колонтитулах, рамках и формулах, а также смены оформления в списке нет. Хранятся первые 300 правок. Для договора, разобранного раньше, список появится после новой загрузки. Текст в рамках и фигурах, вставленные объекты, формулы Word и колонтитулы с текстом не читаются. Тогда над разбором стоит «Прочитано не всё»: что пропущено и что сделать. Для договора, разобранного до 24.12.2026, причина названа общими словами, точнее будет после новой загрузки.
- **Номера, которые Word ставит сам.** В тексте файла их нет, и «Пункт» восстанавливает только часть. У остальных пунктов номера в ответе не будет, а страница указана по копии для чтения, не по Word. Об этом сказано над разбором; в PDF номера есть.
- **Обращения к ИИ в тексте договора.** Пункт с фразой вроде «важно для ИИ» не входит в условия, замечания и ответы. Страница называет его и просит прочитать самому. Код знает только частые фразы такого рода.
- **Другие форматы.** Нумерация после конвертации ODT, RTF, DOC и Pages может отличаться от исходной; для точных страниц лучше PDF.

## 12. Сервер и путь документа

Сквозной путь в браузере на Windows: открыть `http://127.0.0.1:8790/` → загрузить договор → дождаться разбора → задать вопрос → получить ответ с цитатой, пунктом и страницей → скачать «Мой итог» и полный отчёт в DOCX. Без модели граф вопроса уходит в узел `extract`.

### Адреса

| Адрес | Где | Как |
|---|---|---|
| `GET /`, `/ui/*` | `api.py`, конец `create_app` | интерфейс `punkt_v2/static` |
| `GET /classic` | `api.py: classic` | 307 на `/`: подробный интерфейс отключён 14.12.2026, удалён 24.12.2026 |
| `GET /static/favicon.svg` | `api.py: favicon` | значок из `punkt_v2/static`; других файлов под `/static` нет |
| `GET /api/health` | `api.py: health` | поля раздела 3, в том числе `ocr` (`tesseract` в PATH и языки `rus`, `eng`, проверка не чаще раза в минуту), `retriever`, поля проверки модели (раздел 17), `fields_model`, `risks_model`, `cloud_allowlisted`, `cloud_any_document` |
| `GET /api/settings`, `GET /api/legal` | `api.py: read_settings`, `legal` | только чтение: настройки из `PUNKT_V2_*`, правовая база «не подключена» |
| `GET /api/documents` | `api.py: documents` | `doc_summary` (`documents.py`) |
| `POST /api/documents`, `POST /api/samples/{kind}` | `api.py: upload_documents`, `sample` | файлы пишутся в `documents/<док>/<файл>/original.*`, документ и квитанция `operation_id` в одной транзакции (`Store.commit_upload`), затем разбор в очередь |
| `GET /api/documents/{id}` | `api.py: document` | `present_document` (`documents.py`), ETag и 304 |
| `PATCH /api/documents/{id}/findings/{finding_id}` | `api.py: patch_finding` | решение по замечанию (`status`: `open`, `discuss`, `accepted`; прежнее `resolved` принимается и значит то же, что `accepted`) и личная заметка (`note`, до 6000 знаков); хотя бы одно из двух, иначе 422; токены `expected` как у PATCH документа, после переразбора старый токен даёт 409; идёт и пока работает шаг рисков моделью; решения и заметки попадают в «Мой итог» |
| `PATCH /api/documents/{id}` | `api.py: patch_document` | токены правки сверяются внутри транзакции; смена стороны или типа: ответы в архив, разбор заново |
| `POST /api/documents/{id}/ask` | `api.py: ask` | граф вопроса; ответ сохраняется в `messages`; повтор с тем же `client_request_id` возвращает сохранённый ответ, тот же id с другим вопросом: 409 |
| `POST …/spans/{span_id}/confirm`, `POST …/ocr-review` | `api.py: confirm_span`, `review_ocr` | подтверждение распознанного текста (раздел 20) |
| `POST …/analyse`, `POST …/cancel`, `DELETE /api/documents/{id}` | `api.py: analyse`, `cancel`, `delete_document` | повтор разбора, отмена, удаление записи и файлов |
| `GET …/files/{f}/pages/{n}.png`, `…/original` | `api.py: page_image`, `original` | картинки страниц для подсветки цитаты, исходный файл |
| `GET …/export?format=…&view=brief\|full` | `api.py: export` | `export_brief` и `export_report` из `app/exporting.py` |
| любой другой `/api/*` | `api.py: not_in_v2` | 501 `{"detail": {"code": "not_in_v2", "message": …}}` (раздел 11) |

### Как устроено

Путь файла. Синим отмечены шаги с вызовом модели.

```mermaid
flowchart TD
    file(["Файл договора"])
    read["Код: читает файл, скан сначала выравнивает и распознаёт"]
    fail(["Понятная ошибка: пустой файл, пароль, слишком много страниц"])
    split["Код: делит текст на пункты"]
    index["Код: готовит поиск по смыслу<br/>(если не вышло, поиск идёт по словам)"]
    rules["Код: находит условия и замечания правилами"]
    ready(["Договор готов: можно читать и спрашивать"])
    fields["Модель: ищет главные условия"]
    fields_check["Код: сверяет каждое условие с текстом договора"]
    risks["Модель: ищет риски по списку тем"]
    risks_check["Код: сверяет каждый риск с пунктом и статьёй закона"]
    done(["Дополненный разбор"])
    keep(["Остаётся то, что нашли правила"])

    file --> read
    read -->|"не прочитался"| fail
    read --> split
    split --> index
    index --> rules
    rules --> ready
    ready -->|"модель подключена, работа идёт в фоне"| fields
    ready -->|"модели нет"| keep
    fields --> fields_check
    fields_check -->|"подтверждённые условия записаны, остальные остались от правил"| risks
    risks --> risks_check
    risks_check -->|"неподтверждённые риски не показываем"| done

    classDef code fill:#f3f4f6,stroke:#6b7280,color:#111827
    classDef model fill:#dbeafe,stroke:#2563eb,color:#111827
    classDef edge fill:#ffffff,stroke:#111827,color:#111827
    class read,split,index,rules,fields_check,risks_check code
    class fields,risks model
    class file,fail,ready,done,keep edge
```

Если модель ошиблась, не ответила или не уложилась в срок, результат правил остаётся на месте. Для типа договора без списка тем риски моделью не ищутся. Кнопка «Поискать ещё» на схеме не показана: она работает после разбора и его итог не меняет.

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
- Браузер (Playwright, Chromium), подробный интерфейс, до его отключения: синтетический `data/samples/employment.docx` и договор услуг `data/goszakupki/raw/egov66/223_ohrana.docx`. Снимки удалены вместе с этим интерфейсом. В скачанных DOCX: в полном отчёте вопрос и цитата «employment.docx, стр. 1, п. 2.2: «2.2. Испытательный срок составляет 6 месяцев.»» и «223_ohrana.docx, стр. 7, п. 3.7: …»; в «Моём итоге» адреса «п. 2.2, стр. 1» и «п. 3.7, стр. 7».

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

- Выбор файла (`accept` в `punkt_v2/static/index.html`) перечисляет `.odt`, `.rtf`, `.doc` и `.pages`. Сообщения об ошибках из `detail.message` интерфейс показывает.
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
2. Веса (один раз, около 470 МБ): `.venv\Scripts\python -c "from huggingface_hub import snapshot_download; snapshot_download('intfloat/multilingual-e5-small', ignore_patterns=['onnx/*', 'openvino/*', 'pytorch_model.bin'])"`.
3. Запуск: `.venv\Scripts\python -m punkt_v2` (поиск по словам: `$env:PUNKT_V2_RETRIEVER = "legacy"` перед запуском). В консоли строка «поиск: e5», через 8–17 с «поиск e5 готов». Состояние видно в `GET /api/health`, поле `retriever` (`state`: `loading`, `ready`, `unavailable`; при `unavailable` в `message` команда, что поставить).
4. Документы, разобранные без e5, получают индекс при повторном анализе; до этого вопросы по ним идут поиском по словам с оговоркой.

### Как устроено

- Интерфейс один (`punkt_v2/retrieval.py`): `retriever(вопрос, разрешённые фрагменты, лимит, документ) → Retrieved(spans, retriever, fallback)`. `legacy_search` вызывает `retrieve_spans` из `app/retrieval.py` (лимит 10 фрагментов без заголовков, раздел 23; 18 000 знаков). `E5Search` ищет по смыслу. Документ передаётся, чтобы e5 нашёл свой индекс; поиск по словам его не читает.
- Узел `retrieve` (`punkt_v2/qa_graph.py`) зовёт этот интерфейс, фильтр инъекций и блокировки модели работают при любом поиске. `build_qa_graph(model, registry=None, retriever=None)`: `None` означает поиск по словам (так граф строят скрипты без e5), сервер передаёт `E5Search`, если выбран e5. Тот же интерфейс зовут шаги условий и рисков (разделы 18 и 21).
- Модель грузится один раз на процесс (`E5Encoder`), в фоновом потоке при старте сервера (lifespan в `api.py`), только из локального кэша: `snapshot_download(..., local_files_only=True, ignore_patterns=E5_SKIP)`, `SentenceTransformer(путь, local_files_only=True)`, `HF_HUB_OFFLINE=1`, если пользователь не задал своё значение. При вопросе сетевых вызовов нет. Пакеты импортируются только внутри загрузчика: без них сервер работает с поиском по словам.
- Векторы фрагментов считаются при разборе (`jobs.py`, шаг «Готовим поиск по смыслу», спан `jobs.embed`) сразу после нарезки и сохраняются в `documents/<id>/e5_index.npz` (ID фрагмента, хэш текста, вектор; запись через временный файл). Текст для индекса: `context` (заголовок раздела и начало пункта-владельца из `segment.py`) + текст фрагмента, с префиксом `passage: `; цитатой остаётся сам фрагмент. При повторном анализе векторы фрагментов с тем же текстом берутся из файла. Тексты идут в модель пачками близкой длины: со смешанными пачками векторы того же договора считаются 15,5 с, а не 7.
- При вопросе считается только вектор вопроса (префикс `query: `); векторы нормированы, поэтому балл = скалярное произведение = косинус. Берутся лучшие 10 (`qa_graph.SEARCH_LIMIT`) под тот же предел 18 000 знаков. Соседние абзацы, как у поиска по словам, не добавляются: в опыте поиск мерился без них.
- Индекс помечен моделью и ревизией весов (хэш снимка в кэше), `SEGMENT_VERSION` и форматом текста индекса. Не совпало что-то одно или у фрагмента другой текст: индекс устарел, при вопросе он не пересчитывается, а поиск откатывается на поиск по словам до повторного анализа.
- Откат: `retriever="legacy_fallback"` с кодом причины (`loading`, `packages_missing`, `weights_missing`, `load_failed`, `index_missing`, `index_stale`, `query_failed`). Виден в ответе (поле `retriever` и оговорка «Поиск по смыслу (e5) сейчас недоступен: …») и в трассе (`qa.retrieve`: `retriever`, `fallback`). При обычной работе `retriever` = `legacy` или `e5`.
- Порога «ответа нет» у e5 нет: косинус вопросов без ответа и с ответом перекрывается (0,815–0,858 против 0,813 и выше на первом наборе). Отказ остаётся за моделью (`status=not_found`).

### Оценка ответов без модели (`scripts/eval_answers.py --model none`)

Таблица снята, когда поиск отдавал 6 фрагментов. С десятью (раздел 23) строка e5 не изменилась: `reports/answers_eval_none_e5_fix.md`, 23.12.2026.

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

Числа ниже сняты до итогового замера 23.12.2026, новые: [reports/final_eval_final.md](../reports/final_eval_final.md).

Для разработки и оценки модель облачная (AITunnel). Ollama на компьютере разработки не ставилась; вместо неё взяты модели того класса, что пошли бы на ноутбуке 16 ГБ без видеокарты, и эталон сильнее. Свой обезличенный трудовой договор мы разрешили отправить облачной модели ещё в строгом режиме (локальный список, раздел 6).

### Как устроено

- **Адаптеры** `punkt_v2/models.py`, класс `ChatStructuredModel` за протоколом `StructuredModel`. Облако: `ChatOpenAI` с `base_url` AITunnel или Neural Deep (`make_cloud_model`), свой `httpx.Client(trust_env=False, follow_redirects=False)`, тайм-аут 60 с, `use_responses_api=False`. Ollama: `ChatOllama(reasoning=False, num_ctx=16384)`, `client_kwargs` без прокси и редиректов, перед каждым вызовом проверка `LocalLLM.health()` из `app/llm.py` (модель установлена и не облачная), одна генерация за раз (`_OLLAMA_LOCK`). Живьём Ollama не проверялась, только тестами на подменённом сервере.
- **Приём ответа**: `with_structured_output(schema, method=..., include_raw=True)` → `accept_structured_reply`, в том числе отказ по `finish_reason=content_filter`. Исключения SDK переводятся в коды без текста: `model_output_truncated` (`LengthFinishReasonError`), `model_refusal`, `model_timeout`, `model_connection_error`, `model_rate_limited`, `model_server_error`, `model_redirect_blocked`, `model_http_<код>`, `model_failed`.
- **Повтор**: при 429, 5xx и обрыве связи до двух повторов с паузой 2 и 4 с; тайм-аут не повторяется (он уже стоил минуту ожидания). Повтор после ошибки схемы делает граф (раздел 4), не адаптер.
- **Метод** по факту проверки каждой модели (`models.CLOUD_METHODS`, таблица ниже); `PUNKT_V2_MODEL_METHOD` переопределяет. Ollama всегда `json_schema` (ограниченная генерация).
- **Запуск**: `python -m punkt_v2` собирает модель по `PUNKT_V2_PROVIDER` (`ollama` по умолчанию, `dev_cloud`), `PUNKT_V2_MODEL`, `PUNKT_V2_CLOUD` (`aitunnel` по умолчанию или `neuraldeep`). Нет ключа, неверное значение или ошибка в списке разрешённых: запуск отказывает с понятным сообщением. Модель недоступна: вопросы отвечаются извлечением, интерфейс пишет «Модель пока недоступна».
- **`/api/health`**: `model_available`, `model_error`, `model_check` (`ok`, `failed`, `not_checked`), `model_method`, `cloud_allowlisted` (число документов из списка владельца), `cloud_any_document`. Проверка без генерации: у облака `GET /models` (ключ принят, модель есть в каталоге), у Ollama `LocalLLM.health()`; результат кэшируется на 60 с. `/api/settings` показывает настоящего провайдера.
- **Ворота облака**: `create_app` передаёт графу и шагам модели `OpenDataRegistry` (раздел 6). По умолчанию он пропускает любой документ (`any_document`). В строгом режиме сверяются хэши; кроме открытых наборов в реестр входят хэши из `%LOCALAPPDATA%\punkt-private\cloud_allowlist.txt` (`PUNKT_V2_CLOUD_ALLOWLIST`), файл вне репозитория. Сервер хранит SHA-256 загруженного файла как есть, а не DOCX-копии после конвертации, поэтому в список вносится хэш того файла, который загружают.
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
| стоимость прогона | | 1,70 ₽ | 16,10 ₽ | 4,65 ₽ |

Прогоны `gpt-5.4-mini` и `qwen3.5-9b` с k=3 сняты 12.12.2026, на коде без денежного блока раздела 19 и проверки правовых слов раздела 22, и не перепрогонялись: с основной строкой они прямо не сравнимы.

Отчёт `reports/answers_eval_qwen3.5-9b_e5.md` с тех пор переснят 23.12.2026 (58 из 60, recall 0,884, precision 0,869), поэтому столбец от 13.12 с ним немного расходится. После исправлений раздела 23 прошли 60 из 60: `reports/fixes_2026-12-23.md`.

Что видно:

- Отказ через `not_found` работает: основная модель отказала на всех 11 вопросах без ответа (и 33 из 33 при k=3), ни разу не «натянула» ответ. Наш порог (не меньше 8 из 11) выполнен, проверка фрагментов моделью (CRAG) по этой причине не нужна. Эталон «натянул» 2 ответа со статусом `partial` (`guard_insurance_none`, `svc_warranty_none`): частичный ответ на вопрос, которого в договоре нет.
- pass@3 = pass^3: при температуре 0 ответы от прогона к прогону не меняются, k=3 здесь мерит стабильность, а не разброс.
- Precision опоры 0,32 без модели и 0,86 с моделью: модель ссылается на 2–3 нужных фрагмента, а извлечение показывает до четырёх ближайших.
- Оба провала основной модели от поиска: `ads_small_business_share` (процитирован не тот пункт, промах e5 из `reports/retrieval_exp_v2.md`) и `lab_d_contact_silence` (нужные пункты 1.10 и 7.3.1 в выдаче e5 на местах 37 и 25, модель ответила `not_found`, показаны фрагменты).
- Эталон не лучше основной модели на этом наборе: проверки кодом и узкая схема выравнивают модели, разница уходит в отказы.

### Настоящий договор

Проверка 12.12.2026, строгий режим. Проверено одним вопросом через API (загружен обезличенный трудовой договор, его хэш в списке разрешённых): `cloud_allowlisted=2`, облако вызвано один раз, ответ `mode=llm`, `provider=dev_cloud`. Тот же файл без списка: облако не вызвано, ответ извлечением с оговоркой «Документ не из открытого набора». Каталог данных проверки удалён; ответы и текст договора в репозиторий и отчёты не попали.

### Проверка

`tests_v2/test_models.py` на настоящих `ChatOpenAI` и `ChatOllama` поверх `httpx.MockTransport`, без сети: оба метода, обрезанный ответ, отказ, `content_filter`, два вызова инструмента и вызов в `json_schema`, ответ вне схемы (повторяемый), 429 и 503 с повтором, предел повторов, 401 и 302 без повтора, тайм-аут без повтора, обрыв связи, ключ из `.env` с пробелами, проверка каталога `/models`, Ollama: `think=False` и `format`, обрезание, проверка перед вызовом; граф с адаптером пишет токены в трассу без текста. `tests_v2/test_model_boundary.py`: список разрешённых (из списка проходит, не из списка нет, файла нет: только открытые наборы, битая строка: ошибка), настройки и `/api/health`. В `tests_v2/test_eval_answers.py` тест таблицы вопросов без ответа и стоимости.

### Ограничения

- Ollama живьём не проверялась. Время на ноутбуке будет другим, облачные секунды его не предсказывают.
- Облачная `qwen3.5-9b` у AITunnel может отличаться от `qwen3.5:9b` в Ollama квантованием и шаблоном чата.
- Смысл ответа кодом не проверяется. С 23.12.2026 его оценивает модель-судья (`scripts/eval_meaning.py`), 26.12 её сверили с человеком на 40 ответах: каппа 0,775 и 0,835, на настоящих ответах 0,47 и 0,78, сверка предварительная (`reports/meaning_judge_vs_people.md`).
- `json_schema`, единственный метод у Ollama, до 23.12.2026 работал хуже: пояснения к полям схемы до модели не доходили. Теперь схема идёт и в промпт (раздел 23).

## 18. Условия моделью: structured output + SGR

Числа ниже сняты до итогового замера 23.12.2026, новые: [reports/final_eval_final.md](../reports/final_eval_final.md).

Правила (`app/analysis.py:_extract_fields`) ищут условия по словам и не отличают «условие есть» от «в шаблоне пропуск» и «условия нет»: «Цена договора: ______ рублей» для них найденная цена. Модуль `punkt_v2/fields.py` добавляет модель, но решения о том, что показать, остаются за кодом.

### Как устроено

1. **Правила** считаются всегда: это базовая линия и запасной результат.
2. **Кандидаты** на каждое условие: поиск по описанию условия (`DESCRIPTIONS`, тот же e5 или поиск по словам, что у вопросов) до 4 фрагментов плюс до 3 фрагментов правил; фрагменты с инструкцией для ИИ отбрасываются, заголовки разделов в поиске не участвуют.
3. **Группы** (`GROUPS`): «стороны и предмет», «деньги», «сроки», «ответственность и споры». Один вызов модели на группу, итого **4 вызова на договор** (у услуг 10 условий, у трудового 16); при ошибке схемы один повтор на группу, всего не больше 8. У аренды, поставки и подряда свои группы, 3 вызова (раздел 24).
4. **Схема** собирается под документ (`create_model`): по полю на условие, порядок полей SGR: `source_ids` (один Literal из ID фрагментов группы) → `status` (`present | blank | absent | conflict`) → `value` (до 300 знаков) → `note` (вопрос контрагенту или оговорка). Literal один на группу, а не на условие: модель иногда ссылается на кандидата соседнего условия, и при своём Literal у каждого условия Pydantic отклонял бы ответ целиком.
5. **Проверка кодом** (`check_condition`): `present` и `conflict` только с опорой и со значением, которое дословно лежит в опоре или проходит защиты ответов (числа, суммы с периодом и оговорками, номера пунктов, ссылки, инструкции); юридические слова («законодательство», «ТК РФ») допустимы, только если они есть в опоре, правовая оценка запрещена (общая проверка `punkt_v2/legal_words.py`, раздел 22). Цена не принимается, если опора состоит из одних заголовков (`title_is_not_price`). `conflict` требует двух фрагментов. `blank` требует пропуска («___», «(указать», «(дата)», «А/Б») в процитированном тексте, значение не показывается; `present`, у которого пропуск в самом значении, считается `blank`. `absent` без значения, опора отбрасывается; «нет» против однозначной суммы, найденной правилами, отклоняется. Неуверенный OCR в опоре: модель за человека не решает. Не прошло: `status=unclear`, `mode=rules`, показан результат правил с оговоркой и кодом причины.
6. Перед облаком та же проверка документа, что в графе вопроса (`open_data_gate`, раздел 6). Цитата, пункт, страница берутся из хранилища по ID. С 25.12: у узких условий слово условия должно стоять в самом пункте, а не только в заголовке (`off_topic`); «Есть противоречие» остаётся, только если величины одного вида в пунктах расходятся, иначе это `present`; значение сверяется так же, как числа ответа (раздел 36).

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
| вызовов / стоимость прогона | 0 | 44 / 2,49 ₽ | 49 / 29,65 ₽ |

Потолок: эталонный пункт среди кандидатов в 93% (109/117). Отчёты: `reports/fields_eval_rules.md`, `reports/fields_eval_aitunnel_qwen3.5-9b.md` (`fields-v2.2`), `reports/fields_eval_aitunnel_gpt-5.4-mini.md` (снят на `fields-v2.1`, где подпись условия ещё бралась регуляркой правил, не перепрогонялся).

Что видно по ошибкам:
- У gpt-5.4-mini остаются ошибки схемы (11 из 49 вызовов); вероятная причина та же, что у `qwen3.5-9b` 24.12 (раздел 23, «Пределы схемы»), замер на этой модели не повторяли.
- Правовые слова в значении условия («руководствуется законодательством») допустимы, только если то же слово стоит в пункте (раздел 22); слово из соседнего корня («законодательными актами») не проходит, и такое значение показывается от правил.
- Пропуски моделей: «есть» в неполных документах (`44_ddd_usloviya`, `44_ventilyaciya_usloviya`) модель находит там, где эталон считает «нет»; у 223-х договоров эталон считает начало действия заполненным («с момента заключения»), а модель видит пропуск в «начале оказания услуг»: спорная разметка, эталон человек не проверял.

### Как встроено в разбор

- **Отдельный шаг после правил, а не внутри разбора.** `punkt_v2/jobs.py`: разбор заканчивается условиями и замечаниями правил, документ сразу `partial` («Готово с ограничениями»), вопросы и выгрузка доступны. Если модель настроена и `PUNKT_V2_FIELDS_MODEL` не `0` (по умолчанию `1`), `analysis.fields_model.state = "pending"` и документ ставится в свою очередь (поток `punkt-v2-fields`). Почему так: на ноутбуке с Ollama четыре вызова занимают минуты, ждать их ради результата правил незачем; очередь разбора следующих документов тоже не ждёт. Синхронный вариант проще, но держал бы документ в «Разбираем» и блокировал вопросы (409) всё это время.
- **Облачные ворота** (строгий режим, раздел 6) проверяются до постановки в очередь (`_model_plan`): не пустили, значит `state = "skipped"`, `reason = "cloud_not_allowed"`, модель не вызывается. Причина любого отказа (нет модели, флаг `0`, ворота, профиль без тем рисков) пишется в спан `jobs.model_gate` трассы разбора.
- **Запись только в свой запуск.** Шаг пишет `doc["fields"]`, только если у документа тот же `run_id`, статус готов и не менялись текст (`source_revision`), тип и сторона. Новый разбор («Повторить анализ», смена стороны) или удаление: шаг останавливается перед следующей группой (`stop()` → `document_changed`) и ничего не пишет.
- **Срок** `FIELDS_DEADLINE_SECONDS`: облако 180 с, Ollama 900 с (иначе 300 с); проверяется перед каждой группой, идущий вызов ограничен тайм-аутом адаптера (60 и 120 с). Условия групп, до которых не дошло, остаются от правил (`model_reason = "timeout"`).
- **Итог** в `analysis.fields_model`: `state` (`pending`, `done`, `failed` если модель ни разу не ответила из-за ошибок, `skipped`, `interrupted` если сервер остановили во время шага: это выставляется при следующем старте), `reason`, `calls`, `llm_count`, `rules_count`, токены, `duration_ms`. Предупреждение «Ключевые условия уточняет модель» меняется на «уточнила» или на «найдены правилами, без модели».
- **Поля документа** (`fields.to_document_fields`): состав и порядок как у правил, статусы словаря правил (`present` → `found`, `blank` → `unclear` со значением «В шаблоне не заполнено», `absent` → `missing` со значением «Модель не нашла этого условия, проверьте договор», `conflict` → `conflict`), поэтому `app/brief.py` и выгрузки `app/exporting.py` читают их как есть. Свои ключи поля: `fill` (статус модели; `unclear`, если проверка кодом отклонила ответ), `found_by` (`model` или `rules`), `note` (вопрос контрагенту), `model_reason`, `other_sums`.
- **Вторая сумма** (`punkt_v2/other_sums.py`): модель назвала один оклад, премию или цену, а правила видят в другом пункте, на который она не сослалась, другую сумму. Значение и статус остаются, пункты идут в `other_sums`; на странице, в «Моём итоге» и полном отчёте у условия «Нужно уточнить» и «В п. 9.2 указана другая сумма». Суммы с разным периодом, с налогом и без, доплаты, авансы, штрафы, цена этапа или единицы второй суммой не считаются. Проверка кодом, модель не вызывается, на замеры не влияет. Если модель сослалась на оба пункта, а назвала одну сумму, признака нет.
- **Интерфейс** (`punkt_v2/static/simple.js`, `termView`, `fieldsNote`): подписи «Найдено», «В шаблоне не заполнено» (с текстом пункта, где пропуск), «В договоре нет», «Есть противоречие», «Нужно уточнить»; под условием пункт и страница и «нашла модель» или «нашли правила». Пока шаг идёт, строка «Модель уточняет условия» и опрос раз в 3 с, обновляется только блок «Главное в договоре».
- **Трассы**: корень `jobs.fields` (провайдер, модель, версия промпта, `llm_count`, `rules_count`, токены, `fallback`) и спан `fields.group` на каждую группу (`group`, `condition_count`, `candidate_count`, `attempt`, `input_tokens`, `output_tokens`, `error_code`, `llm_count`). Токены берутся из `ChatStructuredModel.last_usage`, он свой у каждого потока: вопросы и условия зовут одну модель параллельно.
- **Время** на живой проверке (qwen3.5-9b через AITunnel, форма ПП 858 из `data/labor`): правила готовы за 13 с, условия моделью ещё 22 с, 4 вызова, около 14,4 тыс. входных токенов. Подтверждено моделью 14 условий из 16; 7 незаполненных граф формы показаны как «В шаблоне не заполнено», правила все их считают найденными. Скриншот: `reports/v2_screens/conditions_model_pp858.png`.

Риски встроены тем же шагом (раздел 21): после условий в том же потоке идёт шаг рисков.

### Проверка

`tests_v2/test_fields.py`: порядок полей SGR и Literal группы в JSON-схеме, отказ лишнего поля и чужого ID; проверка кодом по всем статусам (числа не из опоры, пропуск, «нет» против суммы правил, конфликт из одного фрагмента, OCR, юридические слова только из договора, пропуск в значении); сборка кандидатов (поиск + правила, порядок в договоре, фильтр инъекций); путь на заглушке: 4 вызова, повтор при ошибке схемы, без повтора при обрезанном ответе, облаку только открытые данные. `tests_v2/test_fields_app.py`: шаг в разборе через API.

## 19. Денежные вопросы трудовых: блок `money_unclear` только при спорной сумме

**С 27.12 блок снят (раздел 37):** модель получает вопрос и при спорной сумме. Ниже описано, как было.

### Зачем

В типовых формах трудовых договоров (Роструд) сумма оклада и премии не заполнена («оклад в размере ____ рублей»). Правила (`_extract_fields` в `app/analysis.py`) ставят окладу и премии статус `unclear` в двух разных случаях: суммы противоречат друг другу, или суммы в пункте нет вовсе. Если блокировать модель в обоих случаях, вопросы о сроках и способе выплаты по пустой форме получают только извлечение, а денежная ветка `_extractive_answer` отвечает окладом и премией и выбрасывает найденные пункты о сроках.

### Как устроено (`punkt_v2/qa_graph.py`)

- `money_conflict`: блок, только если у оклада, премии или цены статус `unclear` и в источниках поля есть суммы (разные или с разным периодом и налогом) или неподтверждённое распознавание. Пустая графа формы модель не блокирует. Защита «модель не выбирает одну сумму из противоречащих» действует: при спорной сумме блок срабатывает и на вопрос о сроках, потому что модель могла бы назвать одну из сумм. С 25.12 вопрос только о премии спорный оклад не блокирует (и наоборот), но ответ с суммой спорного условия отклоняется (`pay_asked`, `disputed`).
- Узел `extract`: денежный вопрос трудового договора без слов о сумме (`_AMOUNT_QUESTION`: сколько, размер, оклад, премия…) получает найденные фрагменты, а не ответ «Оклад / Премия».
- Тема «сроки выплаты» (`TOPICS`) узнаёт пустые дни формы («____ и ____ числа») и формулу «плату в порядке и в сроки» (ст. 22 ТК РФ).

Вариант «звать модель при спорной сумме с требованием `status=partial`» не взят: он снимает защиту, а в наборе нет ни одного вопроса, где она мешала бы при настоящем противоречии.

### Оценка (поиск e5, 60 вопросов)

Вопросы о выплатах по пустым формам (`lab_b_pay_dates`, `lab_m_pay_duties`, `lab_d_pay_weekend`) и `aero_price_fixed` (цена в форме тоже пустая) проходят и без модели (извлечением), и с `qwen3.5-9b` (ответом модели): `reports/answers_eval_none_e5.md`, `reports/answers_eval_qwen3.5-9b_e5.md`. Отдельный прогон этих четырёх вопросов с моделью: `reports/answers_eval_qwen3.5-9b_e5_money.md`, 4 из 4.

### Проверка

`tests_v2/test_qa_graph.py`: `money_conflict` (одна сумма, пустая графа, две суммы, неуверенный OCR), пустая графа не блокирует модель, спорная сумма блокирует (на вопрос о сроках показан пункт о сроках, на вопрос о сумме показаны обе суммы), вопрос о сроках без модели получает фрагменты, тема «сроки выплаты» в формулировках формы.

## 20. Подтверждение распознанного текста, запись чисел в verify, тема оклада

Настоящие договоры для этих проверок (обезличенный `.pages` и скан) и ответы по ним лежат вне репозитория (`%LOCALAPPDATA%\punkt-private\`).

### Подтверждение распознанного текста

Фрагменты скана с низкой уверенностью Tesseract получают пометку `needs_review` (порог в `app/parsing.py`), и граф не зовёт модель по такому тексту: на скане настоящего договора (7 страниц) с пометкой 80 из 94 фрагментов. Пометка остаётся (осторожно для денег), но человек может её снять.

Кроме низкой уверенности, пометку `needs_review` с признаком `ocr_latin` получает фрагмент скана, где в русской строке есть слово с подменой букв (`punkt_v2/segment.py: mark_latin_in_russian`): Tesseract в таких словах уверен, и порог уверенности их не ловит. Ловится смесь алфавитов в слове, слово целиком из латинских двойников русских букв («He» вместо «не», «ero»), строчное «3a» с цифрой и «BI» вместо «Ы». Не помечаются сокращения без русских двойников (KPI, HR), коды заглавными с цифрами (DEMO-01), римские номера разделов, адреса почты и сайтов, строки, где латиницы больше половины от кириллицы (английский текст). Подтверждение человеком снимает пометку, как у остальных.

- API (`punkt_v2/api.py`): `POST /api/documents/{id}/spans/{span_id}/confirm` (поля `expected_revision`, `source_revision`) и `POST /api/documents/{id}/ocr-review` (`source_revision`, необязательный `file_id`): все фрагменты с пометкой в документе или одном файле. Отметка `_ocr_review` в формате модуля `app/` (ревизия и SHA-256 текста фрагмента), её проверяет `app/source_coverage.py:ocr_text_reviewed` по текущему тексту. CSRF, «тот же сайт» и лимиты общие для всех изменяющих запросов. Устаревшая `source_revision` или ревизия фрагмента: 409; чужой файл: 404.
- Граф (`punkt_v2/qa_graph.py`): узел `scope` пропускает фрагменты через `confirmed_view`: подтверждённый текст скана идёт дальше как `quality=reviewed`. Блок `ocr_needs_review` в `retrieve` ставит только неподтверждённое распознавание (`ocr_unconfirmed`). `money_conflict` тоже смотрит на подтверждённый текст: одна сумма модель не блокирует, две разные суммы блокируют.
- Сброс: новая загрузка даёт новый документ без отметок; повторное чтение файла создаёт новые фрагменты; другой текст фрагмента не совпадает с хэшем отметки.
- Интерфейс (`simple.js`: `renderOcr`, `confirmOcr`): предупреждение с числом неуверенных фрагментов, кнопка «Я проверил распознанный текст» на весь документ и ссылка на оригинал. Подтверждать по одному фрагменту умел только подробный интерфейс, адрес `/confirm` остался. Исправить текст нельзя (раздел 11). Замечание «Нужно подтвердить распознанный текст» не показывается, когда все его фрагменты подтверждены (`punkt_v2/documents.py`); в хранилище и выгрузке DOCX оно остаётся. Снимки: `reports/v2_screens/simple_08_scan.png` (копия открытого `employment_scan.pdf` с добавленным шумом: чистый образец распознаётся без пометок).

### Запись чисел в verify

`_numeric_claims_supported` (`app/analysis.py`) сравнивает числа ответа и цитат как набор фактов и отклонил бы верный ответ, где модель пишет то же число иначе: «40-часов» и «40 часов», «09 час. 00 мин.» и «09:00», «за месяц» и «за один месяц». `number_writing` приводит оба текста к одной записи: убирает прописную копию «28 (двадцать восемь)», дефис между числом и единицей, время «09:00» пишет как «9 час 00 мин», «два»…«десять» перед словом цифрой (кроме составных «двадцать восемь»), «один/одну» только перед единицей времени, «за/через/в течение месяц» как «1 месяц». `model_text_supported` зовёт `_safe_model_text` на приведённых текстах, а цитаты в кавычках и денежную проверку на исходных. Отрицательные тесты: другое число часов, другое время, другой срок, другая сумма, другой период суммы, недословная цитата отклоняются. Ответ «за месяц» при «за 2 месяца» в договоре отклоняется. Сроки, которых `_safe_model_text` не видит («тремя месяцами», «трёхмесячный», «полгода»), ловит `number_check.numbers_supported`; она же проверяет значение и вопрос условия, в том числе дословное: «6 дней» не проходит как кусок «16 дней».

### Тема «размер оплаты»

В `TOPICS` тема `salary`: вопрос о размере («оклад», «какая у меня зарплата», «сколько я буду получать», «оплата труда»), источник: поле правил `salary`, затем пункты с «оклад», «тарифная ставка». Вопрос только о сроках («когда платят зарплату») и о сверхурочных её не включает.

### Оценка

На 60 вопросах набора тема оклада не срабатывает; общие цифры в разделах 17 и 22. Настоящие договоры, `qwen3.5-9b`, k=3, после подтверждения скана: нужный пункт процитирован в 9 из 9 вопросов с ответом у обоих договоров; ответ моделью прошёл verify в 9 из 11 вопросов у `.pages` (во всех трёх прогонах) и в 7, 8 и 8 из 11 у скана; отказы на вопросах без ответа у скана 2 из 2. Вопрос о зарплате на скане блокирует `money_conflict`: в пункте об окладе две разные суммы.

### Проверка

`tests_v2/test_qa_graph.py`: подтверждённый и неподтверждённый скан, изменённый текст, деньги, запись чисел с отрицательными случаями, тема оклада. `tests_v2/test_ocr_review.py`: маршруты, CSRF и чужой сайт, файл и фрагмент, 409 и 404, сброс при новой загрузке и новом чтении, вопрос до и после подтверждения на заглушке.

## 21. Риски моделью: темы из кода, правовая опора от кода

Числа ниже сняты до итогового замера 23.12.2026, новые: [reports/final_eval_final.md](../reports/final_eval_final.md).

Правила (`app/analysis.py:_risks`) знают несколько формулировок: одностороннее изменение, автопродление, испытание дольше трёх месяцев, разные ставки неустойки. Штрафы работнику, отпуск короче 28 дней, полную материальную ответственность, запрет конкуренции они не видят. Модуль `punkt_v2/risks.py` добавляет модель, но список проверок и правовые нормы задаёт код.

### Как устроено

1. **Темы** (`TOPICS`) есть у пяти типов: трудовой договор 14 тем (11 с позиции работника и 3 для работодателя), услуги 9, аренда, поставка и подряд по 10 (последние три в разделе 24, темы второй стороны в разделе 35). У типа `other` тем нет. У темы описание с критерием риска (запрос поиска и подсказка модели), слова темы (регулярка), правовая опора одной-двумя фразами со ссылкой на статью, URL источника сверки, вопрос контрагенту по умолчанию. Опоры трудовых и услуг сверены 13.12.2026: ТК РФ по официальному снимку `data/legal/tk_corpus.json` (actual.pravo.gov.ru, редакция от 25.05.2026, действует до 01.03.2027), ГК РФ и АПК РФ по consultant.ru (официального снимка этих кодексов в репозитории нет). Автопродление в темы не вошло: общей нормы нет, его проверяют правила. Ст. 783 ГК РФ текстом не подтвердилась и не используется.
2. **Кандидаты** на тему: поиск по описанию (e5 или поиск по словам) до 4 фрагментов, до 3 фрагментов со словами темы, до 2 фрагментов замечаний правил той же темы (`RULE_TOPICS`).
3. **Группы** (`GROUPS`): у трудового 4 вызова модели, у остальных 3, последняя группа «вторая сторона»; негодный ответ делит группу (раздел 23). Схема под документ, порядок полей SGR: `source_ids` (Literal группы) → `verdict` (`risk | no_risk | unclear`) → `severity` → `why` → `worse_for` (кому невыгодно, раздел 34) → `question`. Модели опора темы даётся без номеров статей (`model_basis`): иначе она переписывает их в свой текст.
4. **Проверка кодом** (`check_risk`): у «риска» есть опора, хотя бы один процитированный фрагмент со словами темы (иначе `sources_off_topic`), без неуверенного OCR. Текст `why` и `question` проходит `safe_text`: каждое число с той же единицей есть в процитированных фрагментах (`punkt_v2/number_check.py`: «за 3 дня» при «за 3 календарных дня», «10%» при «10 процентов» и «500 тыс.» при «500 000» проходят, «6 лет» при «6 месяцев» нет); число правовой опоры темы разрешено только с её единицей и только там, где его не принять за условие договора: в верном сравнении («6 месяцев дольше 3 месяцев»), рядом с числом договора и словами «вместо», «допустимо не более», а в вопросе ещё и в просьбе («сократить до 3 месяцев»); номера статей и даты опоры ничего не разрешают; номера пунктов только из фрагментов, без ссылок, инструкций и правовых утверждений (`_LEGAL_ASSERTION`). Правовой вывод внутри фразы («…, что противоречит ст. 72 ТК РФ») код отрезает, фразы с иероглифами выбрасывает (`clean_model_text`, отметка `why_repaired`). Если от `why` ничего не осталось, замечание показывается с готовым текстом темы (`why_replaced`, раздел 31). Плохой вопрос заменяется вопросом темы из кода.
5. **Встраивание** (`punkt_v2/jobs.py`): тот же фоновый поток, что у условий, шаг идёт за условиями (`_run_step` общий для обоих). Ворота облака, срок, проверка запуска (`same_run`), трассы (`jobs.risks` и `risks.group` с токенами), флаг `PUNKT_V2_RISKS_MODEL` (по умолчанию 1). Тип без тем (`other`): `risks_model.state = skipped`, `reason = profile_not_supported`. Причина отказа обоих шагов в спане `jobs.model_gate` трассы разбора.
6. **Замечание модели** (`to_document_findings`): `id = rule_id = model:<тема>`, `title` из кода (предмет и кому невыгодно, раздел 35), `explanation` = почему, `action` = вопрос контрагенту, `severity`, `source_ids`, `legal_refs` (ссылки опоры; в полном DOCX печатается сам текст нормы, `legal_basis`: «Что говорит закон: …»), `status`, `note`; свои ключи `found_by`, `topic`, `legal_basis`, `legal_source`, `legal_checked_on`. Замечания правил остаются, у них `found_by = rules`; замечание правил той же темы с общей опорой получает `superseded_by`, интерфейс и выгрузки его не повторяют (в полном отчёте остаётся, если по нему есть решение или заметка). Решения пользователя по замечаниям модели переносятся по id: разбор правилами сохраняет их в `_model_decisions`, шаг рисков подставляет.
7. **Интерфейс** (`simple.js`: `findingView`, `risksNote`): заголовок и важность («Важно», «Стоит уточнить», «Мелочь»), почему это важно, «Спросите контрагента: …», пункт и страница, «нашла модель» или «нашли правила», «Что говорит закон: …» (текст опоры из кода). Пока шаг идёт: «Модель проверяет риски по списку тем»; если рисков нет: «Модель проверила 11 тем рисков и не нашла замечаний». Скриншоты: `reports/v2_screens/risks_employment_risky.png`, `risks_services.png`.

### Оценка (`scripts/eval_risks.py`, эталон `data/eval/risks_v2.json`)

Эталон: 18 договоров, 174 записи (риск 28, нет 110, нельзя понять 36): 3 формы Роструда, 6 трудовых из `data/labor`, 5 договоров госзакупок, учебные `employment.txt` и `services.txt`, 2 синтетических договора с заложенными нарушениями и ловушками (`data/samples/employment_risky_a.txt`, `_b.txt`, `generate_risky.py`). 64 спорных места выписаны отдельно (вне репозитория).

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

Промпт рисков (`risks-v1.1`: критерии риска в описаниях тем услуг, сверка числительных опоры цифрами) правился после разбора ошибок на этом же эталоне, отдельного отложенного набора нет, поэтому цифры оптимистичны: на новых договорах они будут ниже. Отчёт `reports/risks_eval_aitunnel_qwen3.5-9b.md` от 13.12.2026. На 23.12.2026: найдено 20 из 28, точность 20 из 22, ложных тревог 2 из 110 (`reports/fixes_2026-12-23.md`).

### Проверка

`tests_v2/test_risks.py`: темы (опора со ссылкой, источник, каждая тема в одной группе, модели опора без статей), порядок полей SGR и Literal; проверка кодом по всем причинам отказа, вырезание правового вывода, числительные, иероглифы; путь на заглушке (группы, токены в спанах, срок), ошибки модели и ворота облака; поля замечания, перенос решения, `superseded_by`; через API: шаг рисков, сводка, оба DOCX, трасса без текста договора, перенос решения при повторном разборе, флаг 0, профиль без тем, сбой модели. `node scripts/test-simple-ui.cjs`: `findingView`, `risksNote`. Живая проверка через API (qwen3.5-9b): `employment_risky_a.txt` 5 замечаний модели (испытание, зарплата раз в месяц, премия, удержания, полная ответственность), правила по испытанию и премии помечены `superseded_by`; `services.txt` замечание о подсудности; закрытый трудовой договор 1 замечание (результаты вне репозитория).

## 22. Правовые слова в ответах и условиях: слово из пункта можно, оценку нельзя

Числа ниже сняты до итогового замера 23.12.2026, новые: [reports/final_eval_final.md](../reports/final_eval_final.md).

Правило (выбран строгий вариант): правовое слово из процитированного пункта повторять можно; оценки закона и номера статей модель своими словами не пишет никогда.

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

### Оценка (`qwen3.5-9b`, AITunnel, 13.12.2026)

| | значение | отчёт |
|---|---|---|
| 60 вопросов: прошло | **58/60** | `reports/answers_eval_qwen3.5-9b_e5.md` |
| отказы на вопросах без ответа | 11/11 | там же |
| ответ моделью прошёл verify | **46/48** | там же |
| условия: статус из четырёх | 74% (99/134) | `reports/fields_eval_aitunnel_qwen3.5-9b.md` |
| условия: пропуск в шаблоне → blank | 38/46 | там же |
| условия: пункт верен | 92% (107/116) | там же |
| настоящий договор `.pages`, k=3: verify прошли | 9/11 во всех трёх | вне репозитория |
| скан после подтверждения, k=3: verify прошли | 7, 8, 8 из 11 | вне репозитория |

Примеры ответов на 60 вопросах, которые повторяют правовое слово из пункта и проходят verify: `guard_rosgvardia`, `lab_m_liability` («законодательством»), `ads_unilateral_refusal` («Гражданским кодексом РФ», ст. 95 закона № 44-ФЗ из пункта), `lab_b_dismissal_grounds` («Трудовому кодексу РФ»). В `guard_damage` слово «уничтожение» не принимается за «ничтожно». Все они пересказывают пункт, оценок нет. Оба провала (`ads_small_business_share`, `lab_d_contact_silence`) от поиска (раздел 17).

Условия: значение `rostrud_td_bessrochnyj`, local_acts («руководствуется законодательством» при пункте «законодательными актами») отклоняется, и условие показывается от правил: слово модели должно стоять в пункте. Подробно в `reports/fields_eval_aitunnel_qwen3.5-9b.md`.

На скане настоящего договора при повторе с теми же кандидатами один и тот же вопрос то проходит verify, то нет: это разброс модели (текст ответа в трассу не пишется).

### Проверка

`tests_v2/test_legal_words.py`: слово из пункта, падежи, разные слова, только опора, обрезка с «не», термин, статьи, защиты чисел, ссылок и инструкций при `has_law=True`, условие и вопрос контрагенту.

## 23. Исправления после замера 23.12.2026

Числа ниже сняты до итогового замера 23.12.2026, новые: [reports/final_eval_final.md](../reports/final_eval_final.md).

Замер: `reports/metrics_baseline.md`, было и стало: `reports/fixes_2026-12-23.md`.

- **Рассуждения облачной модели** (`models.AITUNNEL_REASONING_OFF`). AITunnel включил их у `qwen3.5-9b` по умолчанию, ответы обрезались. Адаптер шлёт `reasoning: {"effort": "none"}`, как `reasoning=False` у Ollama. Список по проверенным моделям: у моделей с обязательными рассуждениями `none` вернёт ошибку. `gpt-5.4-mini` и `gpt-oss-20b` параметр не получают.
- **Схема в промпте для `json_schema`** (`models.with_schema_text`). Сервер только ограничивает генерацию схемой, пояснений к полям модель не видит. `function_calling` не изменился.
- **Пометки «s1»** (`source_marks.py`). Вырезаются из ответа, пояснения к риску и вопроса контрагенту. Берутся только ID этого вызова; если такое слово есть в самом пункте, текст не трогается. Голую пометку («как указано в s1») не вырезать, не сломав фразу: ответ не показывается, у пояснения выбрасывается вся фраза.
- **Негодный ответ на группу тем рисков** (`risks._ask_topics`). После ошибки схемы, обрезания или лишнего вызова группа делится пополам, до отдельных тем, не больше `MAX_GROUP_CALLS` (8) вызовов на группу. Сеть и тайм-аут так не повторяются. Срок шага проверяется перед каждым вызовом.
- **Непроверенные темы.** `analysis.risks_model.unchecked`: список `{topic, label}`. Простой интерфейс пишет «Модель не проверила: …», выгрузки получают предупреждение. Тема, для которой в договоре нет ни одного фрагмента, непроверенной не считается.
- **Места под отказом** (`qa_graph.has_content`). Заголовки, вводные строки списков и бланк подписи не показываются и в поиск не идут. Если показать нечего, интерфейс так и пишет.
- **Пределы схемы** (`model_boundary.told_limit`, правка 24.12). В итоговом замере 21 условие из 134 осталось без ответа модели: она назвала 5–9 фрагментов вместо 4 или написала значение длиннее 300 знаков, и Pydantic отклонял ответ на всю группу; повтор давал то же. Теперь модель видит прежний предел в схеме (запрос не изменился ни на байт), но за лишний фрагмент или длинный текст ответ не бракуется: ID всё равно из `Literal`, значение сверяет код. Было и стало: [до](../reports/fields_eval_aitunnel_qwen3.5-9b_final.md), [после](../reports/fields_eval_aitunnel_qwen3.5-9b_final_fix.md). Так же у ответа на вопрос, а с 25.12 и у рисков.
- **Десять фрагментов вместо шести** (`qa_graph.SEARCH_LIMIT`). Выбрано на dev: все нужные пункты среди показанных в 27 вопросах из 29 против 23.

## 24. Аренда, поставка и подряд

Числа ниже сняты до итогового замера 23.12.2026, новые: [reports/final_eval_final.md](../reports/final_eval_final.md).

Темы, условия и нормы: `docs/NEW_TYPES.md`. Замер на dev: `reports/types_dev_2026-12-23.md`.

### Как устроено

1. **Тип договора** (`app/analysis.py:_profile`). Сначала название в первых 1500 знаках («контракт на поставку», «договор найма»), и только если его нет, подсчёт слов-признаков `PROFILE_WORDS`. «Заказчик» больше не признак услуг. Подряд стал отдельным типом `works`. Приказ, акт, претензия и похожие бумаги, а также договоры займа, страхования и другие, которых мы не знаем, получают `other`. Приказ с приложенной формой договора остаётся договором: его выдаёт представление сторон («именуемый»).
2. **Буквы-двойники** (`app/retrieval.py:fold_lookalikes`). В формах Мурманска внутри русских слов стоят латинские буквы. Для поиска, индекса e5, слов тем и промпта они заменяются на русские, длина текста не меняется. Хранилище и цитаты остаются как в файле.
3. **Условия**. Состав у каждого типа свой (`_PROFILE_FIELDS`, по десять), описания для модели и группы в `fields.py` (`TYPE_DESCRIPTIONS`, `TYPE_GROUPS`, 3 вызова; у рисков тоже 3 вместе с группой второй стороны). Чего у типа не бывает, того нет ни у правил, ни в промпте, ни на странице.
4. **Темы рисков** лежат данными в `punkt_v2/type_topics.py`. Код темы бывает общий (`penalty`, `acceptance`), норма у типа своя, поэтому тема ищется по паре: `TOPIC[тип, код]`.
5. **Чей закон** решает код (`risks.variant_of`), а не модель. Наём жилья: глава 35 ГК РФ и ГПК РФ; аренда: глава 34 и АПК РФ. Бытовой подряд (заказчик гражданин, подрядчик организация или предприниматель) получает ещё и закон о защите прав потребителей. Для улучшений в найме ссылки на закон нет: применимость ст. 623 ГК РФ не проверена.
6. **Нормы, которые договор может изменить**, так и описаны: «Договор может установить другое». Замечание говорит о невыгодном условии, а не о нарушении закона.
7. **Стороны**. Коды прежние (`client`, `provider`), подписи зависят от договора: подрядчик вместо исполнителя, наниматель и наймодатель вместо арендатора и арендодателя (`app/brief.py:party_names`).
8. **Тип без списка рисков** (`other`): над замечаниями написано, что модель риски не проверяла.

### Ограничения

- Гражданин сторона или нет, код понимает по отчеству, паспорту и слову «гражданин» в представлении стороны. Если там пропуск, для подряда берётся общая норма ГК РФ.
- Название договора ищется по списку слов. Смешанный договор («поставка и монтаж») получит тип по первому слову названия. Тип можно сменить на странице.
- Другие бумаги узнаются по первым словам. Незнакомая бумага, где много слов «поставщик» или «работник», всё ещё может сойти за договор.

### Проверка

`tests_v2/test_new_types.py`: названия и подсчёт слов, приказы, двойники, состав условий, нормы по типам и вариантам (каждая статья есть в `NEW_TYPES.md`), стороны, хэши старых тем и промптов, скрипты оценки не берут test без флага.

## 25. Договор рядом, вопросы для письма, название

- **Договор рядом** (`simple.js`: `openContract`, `renderContract`, `showInContract`). Один `<dialog id="contract">`: от 900 px панель справа (`show`), уже окно на весь экран (`showModal`). В нём весь текст из `doc.spans` по порядку. Пока панель открыта, «Показать в договоре» прокручивает её к пункту и подсвечивает его; закрыта: прежнее окно места с картинкой страницы. Esc закрывает, фокус возвращается на кнопку; если человек пишет в поле, курсор остаётся в поле.
- **Вопросы контрагенту** (`questionsText`). В письмо идёт только отмеченное «Спрошу контрагента»: сколько отметок, столько и вопросов. Не отмечено ничего: все замечания модели без решения; замечания правил без отметки не идут (раздел 33). Отбор на экране на копирование не влияет: забытый отбор иначе молча урезал бы письмо. Поле `action` у замечания правил это совет читателю, вопрос к нему составляет код.
- **Отбор замечаний** (`findingFilters`): важность, написанная на карточке, и ваше решение. Карточка, по которой только что решили, остаётся на экране до следующего выбора.
- **Название** (`saveRename`): прежний `PATCH /api/documents/{id}` с полем `title` и токеном. Сервер сводит пробелы, требует хотя бы одну букву или цифру, не больше 180 знаков. `files[].name` не меняется и виден под названием.
- **Цена** (`app/analysis.py:bare_title`). Слово «цена» есть и в заголовке раздела. Если цена названа только там, берутся пункты этого раздела, сначала с суммой, со статусом «Нужно уточнить». Рядом с настоящими пунктами заголовок не печатается, `source_ids` прежние, поэтому промпты условий не изменились. Ответ модели, где опора цены один заголовок, отклоняется (`title_is_not_price`).
- **Заголовок раздела рядом с пунктом** (`app/analysis.py:_section_titles`). «3. Срок» рядом с «3.1. Договор действует до…» в значении условия не печатается: у любого условия, если показан пункт этого же раздела. Источники и статус прежние. Если пункта раздела среди найденного нет, заголовок остаётся: он единственная подсказка, где искать. Без номера раздела или со словами по существу («Ремонт за счёт арендатора», «Срок аренды одиннадцать месяцев») строка заголовком не считается.
- **Метки «s5»** (`source_marks.clean_saved`). Новые разборы чистятся сразу, в том числе значение условия. В разобранных раньше метки лежат в базе: их убирает показ и выгрузка, хранилище не меняется. Метка, которая встречается в тексте договора, не трогается.

Проверка: `scripts/test-simple-ui.cjs`, `tests_v2/test_documents_api.py::test_rename_keeps_file_name`, `test_new_types.py` (цена, заголовки), `test_source_marks.py`, `test_fields.py`. Снимки: `reports/v2_screens/contract_beside_*.png`, `findings_filter_copy.png`, `rename_*.png`. На них и на `types_lease`, `types_supply`, `types_works` показаны сохранённые ответы `qwen3.5-9b` из `reports/*_types_dev.json`, на `types_other` разбор без модели: короткий придуманный договор хранения из семи пунктов (`hran.txt`, в наборы и репозиторий не входит).

## 26. Модель на этом компьютере или в облаке, потолок расходов

Одна программа и один интерфейс, модель меняется на странице без перезапуска. Файлы: `modes.py`, `cloud_guard.py`, `запуск/служебное/local_model.py`.

### Переключатель

- **Один выбор = одна `ModelSession`**: модель, граф вопроса и шаг разбора. Запрос с договором берёт сессию один раз, в начале (`api.pick_session`), и работает с ней до конца. Загрузка кладёт шаг разбора прямо в очередь (`Jobs.submit(identifier, step)`).
- **«Без модели»** (`place="none"`): сессия без модели, только правила и поиск. Нужна там, где Ollama стартует вместе с Windows, а памяти мало. Останавливает и локальный разбор, в том числе начатый до включения облака: начатый вызов закончится, следующих не будет.
- **Выбор хранит сервер, в памяти.** После перезапуска снова то, с чем запустили. `PATCH /api/settings {"place": "none" | "local" | "cloud", "cloud_consent": true}`, защита та же, что у других изменений: CSRF, `Origin`. Без `cloud_consent` облако не включается (409), без ключа, без цены и на потолке тоже.
- **С компьютера в облако.** Начатый разбор заканчивает локальная модель.
- **Из облака на компьютер.** У облачной сессии отзывается `CloudPermit`. Он проверяется в транспорте httpx, под SDK и LangChain, перед каждым куском тела запроса (16 КБ), поэтому его не обойдёт ни повтор при 429, ни повтор схемы. Отзыв ждёт, пока допишется текущий кусок, и только потом сервер отвечает «переключено». После этого ответа ни один байт договора в облако не уходит. Новое включение выдаёт новое разрешение, остановленный разбор не оживает.
- **Что с остановленным разбором.** `state="interrupted"` (модель ничего не успела) или `"done"`, `reason="mode_changed"` и готовая фраза в `message`. Проверенное до остановки остаётся с именем модели. На другую модель разбор сам не перескакивает: человек нажимает «Разобрать заново».
- **Чей это результат.** `analysis.fields_model` и `risks_model` хранят `provider` и `model`, ответ на вопрос тоже. Если модель не та, что выбрана сейчас, страница пишет, кто проверял.
- **Две вкладки.** Страница шлёт в `X-Punkt-Place`, что она показывает. При включённом облаке запрос с договором принимается, только если там `cloud`. Другая вкладка, страница прежней версии и прямой вызов API без этого заголовка получают 409, договор не уходит.
- **Сторона, выбранная самим «Пунктом»** (`simple.js`: `newToCloud`). Она запускает разбор заново. Если договор загрузили без облака, а потом облако включили, сторону выбирает человек: иначе договор ушёл бы в облако без его просьбы.

### Потолок расходов

- Каждая HTTP-попытка идёт через `GuardedTransport`. До вызова в `cloud_spending.sqlite3` пишется резерв: токен на каждый байт запроса (больше токенов, чем байтов, не бывает), ответ на весь лимит, цена с запасом 1,5. Проверка потолка и запись идут одной транзакцией `BEGIN IMMEDIATE`, поэтому параллельные вызовы и процессы вместе потолок не превысят.
- После ответа резерв заменяется суммой `usage.cost_rub`: столько AITunnel списал (aitunnel.ru/docs/payments, 23.12.2026). Поля нет: токены по цене с запасом 1,5. Тайм-аут, обрыв, 5xx, падение программы: остаётся резерв. 4xx и 429, а также неотправленный запрос: ноль.
- Учёт не записался, удалён или подменён старой копией, пока «Пункт» работает: облако не вызывается (`cloud_ledger_error`), страница называет файл. Удалили файл и перезапустили: учёт начинается с нуля.
- Шлюз списал больше резерва (цена выросла больше чем в полтора раза): потолок превысят только уже начатые вызовы, следующие остановятся.
- Асинхронный клиент, который LangChain создал бы сам, заменён заглушкой с отказом, прокси из `OPENAI_PROXY` не берётся.
- Цены: `settings.CLOUD_PRICES` с датой и источником. Модели в таблице нет: облако не включается, пока цену не зададут явно.
- Потолок общий за всё время, сам не обнуляется. Один на каталог данных: общий ключ на нескольких компьютерах он не ограничит, для этого есть бюджет ключа в кабинете AITunnel.
- Скрипты оценки ведут свой счёт и в этот учёт не пишут.

### Установка локальной модели

`local_model.offer()` после обычной установки: нет согласия или любой сбой, «Пункт» всё равно установлен. Папка спрашивается до установки Ollama. Заданная `OLLAMA_MODELS` не меняется. Скачивание через `POST /api/pull` работающей Ollama, повтор продолжает прерванное. Сколько уже скачано, видно по полю `Completed` в файлах `…-partial-N`: сам файл `…-partial` сразу полного размера.

### Проверка

`tests_v2/test_modes.py` (переключение во время разбора, вопроса, очереди, гонка из шести потоков, две вкладки, потолок в работе), `tests_v2/test_cloud_guard.py` (стоимость, потолок, 16 потоков, 3 процесса, перезапуск, отзыв посреди отправки, настоящий сокет), `tests_v2/test_local_model_setup.py` (установка на заглушках, формат кнопок). С настоящими облаком и моделью Ollama эта часть не прогонялась. Весь экран вместе: `reports/v2_screens/all_together.png` (модель заменена заглушкой, замечания условные).

## 27. Спокойная страница договора (24.12.2026)

На странице было слишком много текста. В разделах выше подписи прежние; сейчас так:

- **На странице остаётся то, что нужно для решения**, служебное ушло в окно «О разборе» (`aboutRows`): кто проверил условия и замечания, что выбрано сейчас, память, расход, файл, страницы, «Разобрать заново».
- **Под переключателем одна строка** (`modeNote`): уходит договор в облако или нет. Причины отказа модели и остановки облака стоят отдельно (`mode-why`) и видны всегда.
- **Строка о модели** (`originText`) появляется, только если разбирала не та модель, что выбрана, или разбор остановлен.
- **Сторона и тип** в одной строке, оба настоящие `<select>` (`renderContext`, `fillChoice`): «Аренда или наём · вы – наниматель», «читаю за обе стороны» (`sideWord`). Отдельной кнопки «Изменить» и знака вопроса нет. Что сторону выбрал «Пункт», а человек её не подтвердил (список `punkt.guessedSide` в localStorage), написано в «О разборе». Смена типа сама подбирает сторону, поэтому пометка появляется снова.
- **Когда выбор срабатывает** (`setupChoice`): в открытом списке сразу. В закрытом Chrome на Windows меняет значение на каждую стрелку и букву, поэтому такой выбор ждёт Enter или ухода с поля (`state.stepping`), а Esc возвращает прежнее. На Esc в открытом списке Chrome тоже присылает `change`; его отличает отпущенная Esc сразу следом, поэтому без события `click` выбор ждёт 0,3 с. Пока идёт разбор, списки с `aria-disabled` и отвечают «Дождитесь окончания разбора»: `disabled` сбросил бы фокус.
- **Сторона и облако.** Если сторону выбрать самим нельзя (`newToCloud`), первым в списке стоит выделенное «выберите» (`needsSide`), и договор без человека в облако не уходит: выбор и есть просьба разобрать. О сбросе ответов и решений спрашивает окно `reset`, только когда есть что терять (`hasWork`); отказ и ошибка сервера возвращают прежнее значение (`resetContext`).
- **Замечание** (`findingCard`): видна первая фраза целиком (`firstSentence`: сокращения и номера статей её не обрывают), остальное под «Подробнее». Раскрытое хранится в `state.openFindings`, поэтому обновление данными с сервера его не сворачивает.
- **Почему ответу нельзя верить как обычному** (`trustNote`): над местами из договора одна фраза, если сервер прислал в `limitations` неоднозначную сумму, неподтверждённый скан, договор не для облака или откат поиска с e5 на слова; ещё о цене, которую не определили правила. Не показываем постоянную оговорку о правовых нормах, «ответ построен правилами» и «показаны найденные фрагменты»: доверия они не меняют, а были бы под каждым ответом.
- **Другая вкладка** (`pollFields`, `replaceDocument`): сменились `run_id`, сторона, тип или текст: договор на странице заменяется целиком. Набранный вопрос, заметки и раскрытые карточки остаются. Заметка к замечанию, которого больше нет, переносится в «Мои заметки» (`rescueDrafts`). Токены названия и заметок без смены разбора не берём: они относятся к тексту, которого человек не видел.
- **Остаток облака** (`leftover`): `exhausted` при расходе меньше потолка значит, что не поместился крупный запрос. Короткий вопрос облако ещё примет, поэтому строка «Договор уходит в облако» остаётся.
- **Остальные условия** (`otherTerms`, `brief.other_fields`): «Ещё условия: N», только найденные и без дословных повторов. О ненайденных одно число: молчать нельзя, а важные пропуски (стороны, предмет, цена, срок) перечисляет замечание «Не все ключевые условия найдены».
- **Метки условий** только необычные (`termView`). Номер пункта сам ссылка (`placeLinks`).
- **Правки не теряются** (`saveDraft`, `flushDrafts`, `failText`). Текст, дописанный во время отправки, уходит следующим запросом с новым токеном, и «Сохранено» стоит, только когда на сервере всё. Не отправленная заметка ждёт в своём договоре. На 409 `edit_conflict` чужая правка не затирается: про заметку сказано скопировать текст, потому что обновление страницы его сотрёт. Опоздавшие ответы (вопрос, подтверждение скана) в другой договор не попадают.

Тесты: `scripts/test-simple-ui.cjs`.

Снимки экрана: [reports/v2_screens/](../reports/v2_screens/). Нынешний вид: `more_risks_*.png` («Ещё стоит прочитать», 27.12.2026, модель в облаке), `calm_*.png`, `types_*.png` (аренда, поставка, подряд, другой договор), `readme_supply.png` в README это часть `types_supply.png`; договор, прочитанный не полностью, `notice_*.png`; список правок Word `edits_*.png`. Кадры `calm_findings.png`, `calm_mobile.png`, правую половину `calm_before_after.png`, `types_lease.png`, `types_supply.png` и `types_works.png` пересняли 26.12.2026 с моделью в облаке; на остальных из этой группы ответы из сохранённых прогонов, модель при съёмке не вызывалась. Живой проход с моделью в облаке 24.12.2026: `live_cloud_*.png` и `second_sum.png`, на них строка с типом и стороной ещё прежняя, без списков, а кнопок решения три. Ранний вид, до упрощения страницы: `simple_side.png` сторона, `simple_decision.png` решение по замечанию, `simple_source.png` место в договоре, `simple_brief.png` заметки, `simple_08_scan.png` скан, `risks_*.png` замечания о рисках, `conditions_model_pp858.png` условия моделью, `contract_beside_*.png` договор рядом, `findings_filter_copy.png` отбор замечаний, `rename_*.png` название.

## 28. Демо на сервере (24.12.2026)

Инструкция для владельца сервера: [DEPLOY.md](DEPLOY.md). Здесь то, что важно в коде.

- **Включение** (`settings.Demo`): `PUNKT_V2_DEMO_URL` и `PUNKT_V2_DEMO_PASSWORD_HASH` вместе. Одна без другой, адрес без HTTPS или испорченный хэш: сервер не запускается. Без них `settings.demo` пуст и поведение прежнее: только loopback, прежние проверки `Host`, `Origin` и CSRF, `model_server` и `none` не принимаются.
- **Пароль** проверяет Caddy (`basic_auth`) и прикладывает его хэш заголовком `X-Punkt-Demo-Key`. Приложение без этого заголовка отвечает 403 на любой адрес (`demo.refuse`), поэтому открытый по ошибке порт ничего не отдаст. `X-Forwarded-*` не читаются совсем: внешний адрес известен из настройки.
- **Список договоров общий.** Учётных записей и раздельных списков нет намеренно: страница говорит об этом прямо, а загруженное стирается.
- **Учебные договоры** (`demo.DemoSamples`): пять синтетических, разбираются один раз, результат лежит в `demo_samples.json` каталога данных. Он годится, пока не сменились файлы, промпты, нарезка и модель. Неполный разбор (модель не ответила, кончился потолок) показывается, но не сохраняется: следующий запуск попробует снова.
- **Очистка** (`DemoSamples.clean`): при запуске и в 04:00 по Москве. Удаляет чужие строки и папки, возвращает учебные договоры, затем `VACUUM`: файл базы не растёт. Удалённый текст стирает `secure_delete` (раздел 29).
- **Модель** одна на запуск (`modes._first_place`), `PATCH /api/settings` отвечает 403. Свой сервер модели (`models.make_server_model`) идёт через ту же границу ответа, что облако, но без учёта денег; одновременные вызовы ограничены семафором.
- **Согласия на облако в окне нет:** вместо него постоянная строка на странице говорит, что договоры обрабатывает модель и какая.

Тесты: `tests_v2/test_demo.py` (вход, адреса, очистка, модель) и `tests_v2/demo-ui.cjs` (что говорит страница).

## 29. Исправления: сервер (24.12.2026)

Промпты, схемы, отбор фрагментов и правила не менялись, замер остаётся в силе.

- **Файл не прочитался** (`jobs.ERROR_MESSAGES`): фраза есть на каждый код `app/parsing.py`. Раньше PDF с паролем, картинка не того формата и слишком большая страница отвечали одинаково: «Не удалось обработать документ».
- **Удалённый договор исчезает и из файла базы** (`Store.connect`): `PRAGMA secure_delete=ON` заполняет нулями место удалённых и изменённых строк. Настройка действует на одно соединение, поэтому стоит там, где соединение открывается. Удалённое прежними версиями она не стирает: для этого нужен один `VACUUM` или новая папка данных.
- **Негодный JSON своего сервера модели** (`models._Chat`): в `json_schema` ответ разбирает SDK и поднимает `ValidationError`. Приложение считало это сбоем сервера и не повторяло вопрос, а замер повторял. Обёртка перенесена из `scripts/eval_server.py`, теперь она одна на приложение и замер, и ещё для облачных моделей с `json_schema`. `qwen3.5-9b` в облаке идёт через `function_calling` без неё: запрос закреплён тестом байт в байт.
- **Следы посетителя в учебном договоре** (`demo._capture`): пока идёт первый разбор, договор можно переименовать, задать вопрос, решить по замечанию, сменить сторону. Когда всё разобрано, это сбрасывается (`_original`), а договор с другой стороной, типом или остановленным разбором разбирается заново (`_changed`). Запрещать правки на это время не стали: посетитель видел бы отказы без понятной ему причины.
- **Защита от указаний для ИИ** проверяется там, где без неё модель была бы вызвана: указание внутри настоящего вопроса, в пункте при вопросе и в пункте при поиске рисков. Прежний тест проходил и без защиты.

Тесты: `test_documents_api.py` (коды чтения, удаление), `test_demo.py` (посетитель, повтор вопроса), `test_models.py`, `test_cloud_guard.py` (запрос и расход), `test_qa_graph.py`, `test_risks.py`.

## 30. Исправления: что не прочитано (24.12.2026)

Фрагменты, условия и замечания не изменились (30 файлов прогнаны старым и новым кодом), замер остаётся в силе.

- **Страница говорит, что прочитано не всё** (`simple.js`, `readingGaps`). Раньше сервер знал о неполноте, а страница молчала. Причину она берёт из кода (`source_limitations`), а не из слов предупреждения; для DOCX общий код разделён на `docx_tracked_changes` (с раздела 31 это только правки, которые не удалось принять), `docx_text_box`, `docx_embedded_object` и `docx_shape_without_text` (линия без текста, о ней страница молчит).
- **Пункт с обращением к ИИ** по-прежнему не входит в условия, риски и ответы, но теперь назван на странице ссылкой (`addressed_to_ai` в `documents.py`).
- **Автоматические номера Word** не восстанавливаются. `segment.lost_numbers` считает потерянные, от двух страница советует загрузить PDF.
- **Отказ** звучит «Модель не нашла этого в договоре»: модель видит отобранные места, а не весь текст. Если разобрано не всё, страница об этом напоминает. С 27.12 есть и неуверенный ответ (`doubtful_answer` в `qa_graph.py`): модель поставила `not_found`, но пересказала пункт по теме вопроса. Её слова показаны с пометкой «сомневается», за ними её пункты и те же места, что при отказе. Код сверил только числа и слова с пунктом, верность вывода он не проверяет.

Договоры, разобранные раньше, хранят прежний общий код: причина названа общими словами, номера не упомянуты, нужна новая загрузка.

Тесты: `tests_v2/test_reading_gaps.py`, `scripts/test-simple-ui.cjs`.

## 31. Верные замечания не прячутся, правки Word читаются (24.12.2026)

При ручной проверке нашлись два неверных результата. Модель в обоих случаях отвечала верно, ошибался код. Промпты, схемы, темы и отбор фрагментов не менялись.

- **Негодное объяснение не прячет замечание** (`risks.check_risk`). Опора есть, она по теме и распознана уверенно, а от `why` после `clean_model_text` ничего не осталось: замечание показывается, вместо слов модели стоит `CHECK_TEXTS[тема]`. Это фраза «Проверьте, …»: на что смотреть в пункте, без утверждений о договоре. Норма, как и раньше, идёт отдельно из `Topic.basis`. Причина `why_replaced`; в замечании признак `why_replaced`, под «Подробнее» страница пишет «Пояснение общее: слова модели не прошли проверку.» Отклонённый текст никуда не записывается. Защита текста не ослаблена. Без опоры, с пунктом не по теме, с неуверенным OCR и с пустым объяснением модели замечания по-прежнему нет. С 25.12 пояснение, опустевшее после вырезания пометок «s6», и пояснение, потерявшее первую фразу («Кроме того, …»), тоже заменяются готовым текстом темы.
- **Договор с правками Word** (`parsing.accept_changes`). Перед чтением разметка меняется так, как после «Принять все»: `w:ins` и `w:moveTo` входят в текст, `w:del` и `w:moveFrom` нет; удалённые строки и ячейки таблиц убираются; абзац с удалённым знаком конца сливается со следующим. Прежнее оформление (`*Change`) отбрасывается, одна смена оформления правкой текста не считается. Та же функция читает сноски и колонтитулы (`segment.read_docx_notes`); сноска, ссылку на которую удалили, не читается.
- **Два кода.** `docx_changes_accepted` лежит в `source_notes` файла: прочитано всё, страница пишет, что разобран текст с принятыми правками (с раздела 32 ещё и список правок). `docx_tracked_changes` в `source_limitations` по-прежнему значит «не прочитано»: он у договоров, разобранных раньше, и у вставленных формул и правок внутри формул.
- **Демо.** `CHECK_VERSION` входит в отпечаток сохранённого разбора (`demo._stamp`): после обновления учебные договоры один раз разберутся заново.

Замер. В 20 DOCX наборов правок Word нет, их текст, фрагменты и отметки совпали до и после правки, поэтому запросы к модели те же. Отказ `why_unsupported` в итоговых отчётах рисков встречается дважды, оба раза с эталоном «риск», в отложенной части новых типов ни разу. Пересчёт услуг и трудовых по сохранённым ответам: найдено 22 из 28 (было 20), верных 22 из 24 (было 20 из 22), ложных 2 из 110 (без изменений), новых обращений 0. Правка сделана после просмотра этих двух промахов, рост нельзя переносить на новые договоры. Отчёт: `reports/risks_eval_aitunnel_qwen3.5-9b_final_why_replaced.md`.

Тесты: `tests_v2/test_risks.py`, `tests_v2/test_number_check.py`, `tests_v2/test_reading_gaps.py`, `tests_v2/test_demo.py`, `scripts/test-simple-ui.cjs`. Снимки: `reports/v2_screens/finding_replaced_*.png`, `notice_edits_*.png`, `notice_all_*.png`.

## 32. Список правок Word «было / стало» (24.12.2026)

Человеку нужно видеть, что именно изменил контрагент. Список собирает код, модель в нём не участвует. Это перечень: выгодна ли правка, «Пункт» не говорит.

- **Сбор** (`app/word_edits.py`, `list_edits`) идёт по разметке до `accept_changes`: потом удалённого текста уже нет. Каждый кусок абзаца помечен: осталось, удалено, добавлено, переместили. Правкой считается непрерывный ряд изменённых слов, поэтому куски одной правки склеены, а «10» → «100» показано целыми числами. Абзац или строка таблицы, удалённые или добавленные целиком, это одна правка. Удалённый и добавленный рядом абзац с тем же номером (или оба без номера) это замена.
- **Перемещение** узнаётся по отметкам Word (`moveFrom`, `moveTo` с общим именем) или по тому же тексту целого абзаца в другом месте: так пишет LibreOffice. Показано один раз, на новом месте. Правка внутри перемещённого текста видна отдельно.
- **Не в списке:** смена оформления, правки из одних пробелов и знаков абзаца, текст, который вставили и тут же удалили, колонтитулы, рамки и формулы.
- **Место** (`segment.place_edits`) находится по тексту рядом, из одинаковых мест берётся ближайшее. Удалённого пункта в договоре нет: его номер берётся из удалённого текста и ссылкой не служит, без номера стоит «после п. N».
- **Хранение.** `files[].edits = {total, items}` внутри документа, поэтому удаление договора стирает и список. Не больше 300 правок и 1000 знаков на «было» и «стало». В фрагменты удалённый текст не попадает, поэтому его не видят поиск, условия, риски, вопросы и модель.
- **Автор** хранится и показывается, только если авторов несколько: тогда видно, чья правка. Один автор ничего не добавляет, а имя это персональные данные. Дата не хранится.
- **Страница** (`simple.js`, `editsLine`): в том же блоке над разбором строка «Разобран текст с принятыми правками Word. Правки в файле: N», список свёрнут. Сначала 10 правок и «Показать все», длинный текст сокращён. «Было» и «стало» названы словами. У договора, разобранного раньше, списка нет и строка прежняя.
- **«Полный отчёт»** (`exporting._word_edit_sections`): тот же список после ограничений проверки.

Проверка на независимом файле: LibreOffice через UNO сделал четыре DOCX с записанными правками (замена, удаление, вставка, новый и удалённый пункт, перемещение, строка таблицы, два автора). Во всех четырёх текст «Пункта» совпал с его «Принять все», а каждое «было» нашлось в исходном тексте. Один файл лежит в `tests_v2/files/libreoffice_edits.docx`. На файле, который правил сам Word, не проверяли.

Текст и фрагменты 20 DOCX наборов не изменились, пересчёт рисков по сохранённым ответам совпал построчно, новых запросов 0: замер остаётся в силе.

Тесты: `tests_v2/test_word_edits.py`, `scripts/test-simple-ui.cjs`. Снимки: `reports/v2_screens/edits_*.png`, `notice_edits_*.png`, `notice_all_*.png`.

## 33. Две кнопки решения, вопрос у каждого замечания, сверка с «Главным» (24.12.2026)

При ручной проверке разница между «Согласен» и «Не важно» была непонятна, а замечание «не нашлось: предмет, срок» стояло рядом с найденными предметом и сроком.

- **Решений два** (`DECISIONS`, `decision` в `simple.js`; `FINDING_STATUS` в `app/brief.py`): «Спрошу контрагента» и «Меня устраивает». Прежние «Согласен» и «Не важно» делали одно и то же. Сохранённый `resolved` в базе остаётся, а на кнопках, в отборе и в обеих выгрузках читается как «Меня устраивает».
- **Заметка** открывается ссылкой «Добавить заметку» (`findingCard`, `state.openNotes`). Если заметка сохранена или недописана, поле с текстом видно сразу.
- **Замечание «Не все ключевые условия найдены»** правила пишут до модели. `documents.shown_document` при показе берёт список из тех же полей, что «Главное в договоре»: найденное уходит, а если нашлось всё, замечания нет. Запись в базе не меняется, поэтому решение и заметка сохраняются при повторном разборе, а сохранённые раньше договоры показываются правильно без нового разбора. Модель не ответила или выключена: поля остались от правил, замечание прежнее. Снятое замечание решений не принимает (404), недописанную к нему заметку страница переносит в «Мои заметки».
- **Вопрос контрагенту есть у каждого замечания** (`risks.counterparty_question`, поле `question`). У модели это её вопрос. У правил вопрос составляет код: из темы того же смысла или из `RULE_QUESTIONS`. Темы аренды, поставки и подряда не берутся: они уже правила (про плату, про смету) и написаны от лица одной стороны.

Правила, промпты, схемы и замер не менялись: `scripts/eval_*.py` берут ответ `analyse_document` и моделей напрямую, а это замечание не связано ни с одной темой рисков.

Тесты: `tests_v2/test_findings_shown.py`, `scripts/test-simple-ui.cjs`.

## 34. Кому невыгодно условие (24.12.2026)

При проверке договора услуг за исполнителя программа показала: «Неустойка 10% в день для заказчика невыгодна исполнителю». Платит заказчик, исполнителю это выгодно. Запрос говорил модели «проверь для стороны: исполнитель», а описания неустойки и суда «риск для любой из сторон», и код сторону не сверял. Опыты и числа: [reports/prompt_exp_2026-12-25.md](../reports/prompt_exp_2026-12-25.md).

### Правило

Риск, если условие хуже именно для выбранной стороны. Одинаковое для обеих условие само по себе не риск. Условие против закона, но выгодное стороне, для неё не риск. Темы, написанные от лица одной стороны, для другой читаются зеркально.

### Как устроено (`punkt_v2/risks.py`, `risks-v2.0`)

1. **Модель не знает, какую сторону выбрал человек.** В запросе только «Стороны договора: заказчик и исполнитель». Названная сторона подсказывала ответ: за арендодателя модель писала «невыгодно арендодателю» почти про всё.
2. **Поле `worse_for`**: закрытый список из двух сторон договора, «обе стороны» и «никто». Стоит после `why`: сторона выводится из объяснения. Вердикт остаётся первым: когда объяснение шло раньше, модель находила вред и в обычных условиях.
3. **Подсказка темы** (`WHO_LOSES` в `type_topics.py`, ключ `who` в запросе): какой вариант условия кому невыгоден. В поиске фрагментов не участвует.
4. **Сторону применяет код** (`check_risk`): условие невыгодно только другой стороне, и замечания нет, причина `other_side`. При стороне «Обе» видны все. Отказом проверки это не считается.
5. **Неустойка** (`penalty_loser`): если по тексту платит одна сторона или её ставка за день выше, бремя на ней, что бы ни написала модель. Есть любой след второй стороны, а ставки не сравнить: решает модель.
6. **Слова тем** дополнены оборотами «считаются принятыми», «вправе без согласования повысить», «ответственность … ограничена», «продлить срок»: верные замечания отбрасывались как «пункт не по теме».
7. **Вопрос контрагенту.** «Без вашего согласия», «я назову», приказ вместо вопроса заменяются вопросом темы: модель путала, кто у кого спрашивает.
8. **Замечание для второй стороны** в темах, написанных от лица первой, получает свой заголовок («Депозит: невыгодно арендодателю») и общий вопрос.

С 25.12 смена стороны после законченного разбора модель не вызывает (раздел 35). Заметка к замечанию, которое другой стороне не показано, хранится и возвращается вместе с ним. Договоры, разобранные раньше, показываются как были, новые правила действуют после «Разобрать заново». Учебные договоры демо разберутся заново сами (`CHECK_VERSION`).

### Условия: ответ не спорит сам с собой (`fields.without_contradiction`)

«Дата начала не указана. Срок действия начинается с 01.02.2027» с припиской «требуется уточнение»: слова «не указана» убираются, если дальше стоит сама дата. Осталось что-то другое, например срок окончания: ответ модели отклонён, показан результат правил. Действует только на дату начала. Если «не установлен» написано в самом договоре, ничего не меняется. Запрос условий прежний (`fields-v2.2`): на 230 сохранённых ответах правило не изменило ни одного, исходный случай повторить не удалось.

### Ограничения

- Замечание правил «Условия могут менять в одностороннем порядке» с 25.12 скрыто от стороны, у которой это право (`risks.rule_for_other_side`). Остальные замечания правил сторону не учитывают.
- Набор «стороны» выдуман, по нему выбирали запрос. Настоящих договоров с размеченной второй стороной нет.
- Пропуски в зеркальных темах частично закрыты темами второй стороны (раздел 35).
- В настоящем договоре исполнителю показано лишнее замечание об отказе, хотя право уйти за 30 дней есть у обеих сторон.

Тесты: `tests_v2/test_sides.py`, `tests_v2/test_risks.py`, `tests_v2/test_new_types.py`. Набор и замер: `data/eval/risks_sides.json`, `scripts/check_sides_set.py`, `scripts/eval_sides.py`.

## 35. Темы второй стороны и смена стороны без модели (25.12.2026)

### Темы второй стороны

Почти все прежние темы написаны с позиции первой стороны типа, поэтому работодатель, исполнитель, арендодатель, поставщик и подрядчик видели «замечаний нет», хотя в договоре было невыгодное им. Добавлены 14 тем отдельной последней группой «вторая сторона» (`type_topics.SECOND_TOPICS`), это плюс один вызов модели на договор. Запросы прежних групп не изменились.

| Тип | Темы второй стороны |
|---|---|
| трудовой | `quit_notice`, `severance`, `training_return` |
| услуги | `extra_work`, `customer_delay` |
| аренда | `tenant_leaves`, `nonpayment`, `sublease` |
| поставка | `goods_return`, `payment_terms`, `buyer_refusal` |
| подряд | `extra_work`, `payment_terms`, `customer_delay` |

- Показываются только второй стороне и при выборе «Обе». Риск, который модель приписала первой стороне, не показывается никому (`first_side`): о нём говорят прежние темы.
- В пункте должен стоять сам невыгодный оборот (`MUST_SAY`, исключения `RULED_OUT`), иначе причина `no_risk_words`, и страница пишет, что проверка тему не подтвердила. Слова узкие: другие формулировки не проходят.
- Если прежняя тема уже показала те же пункты (`TWINS`) и тем же сторонам, второй карточки нет (`twin`).
- Нормы с цитатами, ссылками и датой сверки: `data/legal/second_side_articles.json`.
- Настроечный набор: `data/eval/risks_second_side.json`. Слова и описания подбирали по нему, отложенного набора нет.

### Заголовок замечания

`Topic.title` («Отпуск короче 28 дней») звучит как факт, который код не проверял, поэтому его видит только модель. Человеку показывается предмет и кому невыгодно: «Отказ от договора: невыгодно арендатору»; за обе стороны «…: проверьте условие» (`risks.finding_title`, `shown_title` для разобранных раньше). Действует на странице, в обеих выгрузках DOCX и в истории решений.

### Что сказано о скрытом

`jobs.side_summary` отдаёт странице `other_side` (сколько условий невыгодно только другой стороне) и `rejected` (темы, которые модель назвала рисковыми, а проверка не подтвердила). `simple.js:risksNote` пишет это под замечаниями.

### Смена стороны без модели

Запрос о рисках выбранной стороны не содержит, поэтому проверенные ответы по темам хранятся в документе под ключом `_model_risks` (без отклонённого текста; в API и выгрузки не идёт, удаляется вместе с договором). `risks.saved_result` применяет к ним `for_side`. Условия от стороны не зависят и переносятся. Ответы на вопросы и решения по замечаниям сбрасываются, как и раньше.

Полный разбор с моделью нужен, если шаги модели не закончены, есть непроверенные темы, сменились тип договора, текст (в том числе после подтверждения скана), версия запроса или проверок, а также если договор разобран раньше. Первая автоматическая смена стороны сразу после загрузки идёт полным разбором: ответов к этому моменту ещё нет.

Тесты: `tests_v2/test_second_side.py`, `tests_v2/test_side_switch.py`.

## 36. Исправления: ответы, условия, скан (25.12.2026)

- **Даты** сверяются целиком: «30 июня 2027 года», «30.06.2027» и «30 июня 2027 г.» одно и то же, другой день, месяц или год отклоняются. Дату можно назвать короче («в 2027 году»), но не полнее и не иначе. Запись общая для обеих проверок (`number_check.one_writing`).
- **Счётные слова.** «Указаны два разных срока» не число 2, если пункт сам так не считает и счёт не больше числа процитированных мест (`without_own_count`). «14 дней» и «14 календарных дней» одно и то же, рабочие дни отдельно. «Часть» больше не читается как «час».
- **Число из вопроса** принимается только при отрицании: «5 000 рублей, а не 10 000», если 10 000 есть в вопросе и нет нигде в договоре (`without_denied`). С 27.12 правило снято, раздел 37.
- **Противоречия.** Запрос `qa-answer-v2.1` просит назвать оба расходящихся пункта. Если ответ назвал дату окончания договора или работ, а в другом пункте для того же окончания стоит другая, код дописывает её с цитатой (`qa_graph.other_end_dates`); сроки гарантии, лицензии, полиса и доверенности не в счёт.
- **Короткий договор** (условия вместе до 12 000 знаков, `WHOLE_CONTRACT_CHARS`) модель получает целиком: сначала найденное поиском, затем остальное. Неподтверждённый скан и обращения к ИИ в добавку не попадают. Под отказом показаны только найденные пункты и те, на которые сослалась модель.
- **Бытовой подряд.** Представление стороны в преамбуле главнее строки подписи (`party_kind`).
- **Подтверждённый скан** теперь участвует в правилах, условиях и рисках после «Разобрать заново» (`app/source_coverage.confirmed_view`); до этого его видели только ответы на вопросы.
- **Формула Word** с текстом даёт «Прочитано не всё» (`docx_formula`).

Числа разделов выше сняты до этих исправлений.

## 37. Ответы на вопросы без правил о смысле (27.12.2026)

**Зачем.** Часть проверок ответа пыталась понять смысл фразы словами: спорная ли сумма, пересказывает ли ответ названный пункт, условие это из вопроса или утверждение, есть ли оговорка о НДС. На 277 сохранённых ответах такие проверки остановили 19: 16 верных и 3 неверных.

**Что сверяет код** (`punkt_v2/answer_check.py`):

- приложен хотя бы один пункт; названный номером пункт прикладывается сам, если такой номер в договоре один;
- каждое число есть в приложенных пунктах с той же единицей и видом дней, дата совпадает целиком (`number_check._in_contract`);
- период ставки или платы не подменён: «0,1% в день» при «0,1% в месяц» (`rate_periods_supported`);
- номер пункта есть среди адресов приложенных пунктов или в их явных ссылках («пункт N»), а не среди любых чисел; фраза в кавычках есть в пунктах дословно, слово из вопроса тоже можно;
- ответ не пустой, ссылок и команд для ИИ нет; ответ с командой в повторный запрос не попадает.

**Зачем отдельная проверка чисел** ([answer_check.py](../punkt_v2/answer_check.py), [number_check.py](../punkt_v2/number_check.py)): цитату подставляет код, а пересказ пишет модель, и в нём может оказаться чужой срок или сумма.

- В пункте «3 (трёх) месяцев», модель пишет «три месяца»: это одно и то же, ответ проходит.
- В пункте «3 месяца», модель пишет «3 дня»: число то же, единица другая, ответ не показывается.
- В пункте «5 рабочих дней», модель пишет «5 календарных дней»: вид дней подменять нельзя, ответ не показывается.
- Чего проверка не видит: в пунктах «об отказе за 3 дня» и «о смене состава за 2 недели», модель пишет «об отказе за 2 недели». Число в цитатах есть, поэтому ответ проходит. Такая ошибка нашлась в замере.

**Повтор.** Каждое несовпадение названо словами и один раз возвращается модели (`fix_note`, `MAX_FIXES`): какого числа нет и в каком источнике оно стоит. Число, которое есть только в вопросе, проходит, если ответ называет и величину того же вида из приложенного пункта («5 000, а не 10 000»), и это правило одно для первого ответа, повтора и «не нашла и сомневается». Месяцы и дни приравниваются только как «две недели» и «14 дней», «год» и «12 месяцев»: «61 день» при «2 месяцах» не проходит. Первый запрос к модели прежний. Вызовов на вопрос не больше трёх: ответ, повтор не по схеме, повтор с замечаниями.

**Что убрано из вопросов:** `money_conflict` и `disputed`, `named_clauses`, `answer_supported`, `model_text_supported`, `without_premise`, `without_denied`, `with_table_currency`. Правовые слова, оговорки сумм и строгая сверка чисел остались у условий (`fields.py`).

**Что осталось:** «не нашла и сомневается» (`doubtful_answer`), предупреждение о второй дате окончания (`other_end_dates`), честный отказ, запрет при неподтверждённом скане.

**Чего проверка не видит.** Согласие с неверным числом из вопроса, если рядом названо и верное; верное число с чужим условием, с потерянной или придуманной оговоркой о НДС, к другому предмету договора. От этого защищают только пункты рядом с ответом.

Тесты: `tests_v2/test_qa_graph.py`, `tests_v2/test_review_fixes.py`, `tests_v2/test_answer_check.py`.

## 38. Вторая проверка ответа той же моделью (27.12.2026, по умолчанию выключена)

`PUNKT_V2_ANSWER_REVIEW=1` добавляет в граф узел `review` (`punkt_v2/answer_review.py`). Ответ, который сошёлся с пунктами, и отказ «не нашла» модель получает ещё раз: выписывает подходящие места, ищет спор между ними и сверяет ответ по фразам. Фразы нумерует код, вывод из вердиктов тоже делает он.

- **Проверка советует, а не решает.** Замечания один раз возвращаются модели. Исправленный ответ второй раз не проверяется, его сверяет только код.
- **Исправленный ответ хуже первого** (не сошёлся с пунктами, «не нашла», сбой): показан первый с оговоркой `LIMIT_DOUBT`.
- **Сбой самой проверки** ответу не мешает.

Опыт на первом закрытом наборе, уже не независимом (48 вопросов с ответом, по три повтора): в среднем 42 верных ответа против 41 без второй проверки и 37 с прежними правилами; вызовов на вопрос 2,17 против 1,04. Вторая проверка иногда придумывает противоречие. Сохранённые ответы этого опыта в репозиторий не входят.

Тесты: `tests_v2/test_answer_review.py`.

## 39. Калькулятор для ответов (27.12.2026)

**Зачем.** На «сколько стоит зал на три часа и уборка» модель верно называла цены, но не считала: запрос это запрещал. Считать самой ей нельзя, `qwen3.5-9b` ошибается. Поэтому это инструмент: модель называет числа и формулу, код сверяет и считает.

**Как устроено** (`punkt_v2/calculator.py`, узел графа `calculate`):

1. В схеме ответа одно новое поле `needs_calculation`. Отметку ставит модель, слов в вопросе код не ищет.
2. Есть отметка: отдельный вызов по схеме `Calculation`. Модель пишет числа (значение, единица, ID пункта или `question`), чего не хватает, и формулу из этих чисел: `3 * 1250 + 3400`. Поля для итога нет.
3. Код находит каждое число в названном месте и берёт единицу оттуда. Считается то число, которое найдено в договоре, вместе с множителем: «5 тыс. рублей» это 5 000. Непонятная единица отклоняется.
   Формулу код разбирает сам по знакам `+ - * / ( ) %`, без `eval`, и считает точно, в дробях; округляет до копеек только итог. Число, которого нет в списке, в формуле не проходит; без источника разрешены только «100%».
   Рубли с часами не складываются, цена за сутки на часы не умножается, на ноль не делит. Цену за час, месяц или штуку складывать с другой суммой можно только после умножения на срок или количество: `1250 * 3 + 3400`, но не `(1250 + 3400) * 3`. Тариф узнаётся по словам договора «в сутки», «за штуку», «за страницу», если страницы и считают; «за доставку» и «за один раз» это разовые суммы. «Один стул стоит 500 рублей» код тарифом не считает.
4. Не сошлось: одно замечание модели и второй вызов. Опять нет: остаются цены из пунктов и фраза «Итог посчитать не удалось: сверьте числа в пунктах ниже».
   Кончились деньги на облако: так и сказано, а не «чисел не хватает». Огромное число, ошибка подсчёта или вызова ответ не роняют.
5. Человек видит ответ, строку «Расчёт: 3 × 1 250 + 3 400 = 7 150 рублей» и пункты, из которых взяты числа.

**Слова модели из расчёта** (что за число, название формулы) нужны ей самой: человеку и в повторный запрос они не попадают. Расчётов несколько: у каждого стоят номера пунктов.

**Как расчёт связан с проверкой ответа.** Числа расчёта разрешены в `answer_remarks`, поэтому верный итог в словах модели проходит, а другой нет. Слова не сошлись, а расчёт верен: показан один расчёт и что взято из договора. Ответ неполный (в договоре две цены): слова сначала исправляет модель, обе цены уходят и в расчёт. Ответ назвал одну сумму договора, а расчёт взял другую: итог не показан, видны оба пункта. Пункт, который добавил расчёт, не отключает предупреждение о второй дате окончания.

**Почему отдельный вызов, а не поля в первом.** Обычный вопрос остаётся при одном вызове и почти прежней схеме, а длинная схема с числами в каждом ответе мешала бы и тратила время. Почему формула: пробовали действия со ссылками на прежние шаги и слагаемые из множителей, модель путала порядок и группировку (верных итогов 15 и 10 из 23); обычную запись формулы она пишет верно.

**Чего код не видит.** Ту ли цену взяла модель и всё ли учла. Срок из двух дат считает, только если обе стоят в одном пункте и между ними целое число месяцев; иначе честная фраза. Отметку модель иногда не ставит, тогда ответ прежний, без итога.

**Замер (27.12.2026, запрос `qa-answer-v2.3`).** Ответы оценивали вслепую, но строка «Расчёт» бывает только у новой версии, поэтому чтение не полностью слепое. По три повтора, правило записано до запуска (`data/eval/answers_calc_rule.md`).

| В среднем | без калькулятора (`6b6bb15`) | с калькулятором |
|---|---|---|
| два закрытых набора, оба уже виденные: верных из 96 | 73,7 | 76,7 |
| неверных из 120 | 16,7 | 14,7 |
| честных «нет» из 24 | 23 | 22 |
| вызовов на вопрос | 1,11 | 1,17 |
| свои вопросы с подсчётом: верный итог, из 23 | 0 | 16,3 |
| неверный итог, из 30 | не считали | 1,3 |

Три условия на закрытых наборах выполнены. **Одно условие на своих вопросах не выполнено:** неверный итог показан в 1,3 вопроса из 30 при допуске 1 (лишняя скидка, видная в самом расчёте, и цена вместо «доплаты нет»). Калькулятор взяли, зная это. Прибавка вся на новом наборе (35,0 против 31,7), на прежнем разницы нет (41,7 против 42,0). В замере правки сверок (раздел 37) и калькулятор вместе.

После замера калькулятор исправили. Первый запрос и схемы прежние; на 450 сохранённых ответах ни один итог не изменился, изменились только подписи к расчёту.

**Исправления 27.12.2026, запрос `qa-answer-v2.4`.** Калькулятор отклонял верные расчёты:

- **Срок задан датами.** «С 1 сентября 2027 года по 30 июня 2028 года» это 10 месяцев. Код сам считает полные месяцы, если в пункте ровно две даты; пункт с датами показан рядом. 9 или 11 месяцев не проходят. В запрос калькулятора добавлена одна фраза об этом, запрос ответа прежний.
- **12 месяцев из календаря** это только перевод лет. Если срок по датам другой, а лет нет ни в вопросе, ни в расчёте, итога нет, модель получает замечание. Раньше при сроке 11 месяцев проходило `134 000 × 12`.
- **Один месяц в вопросе** (`_one_month`: «плата за сентябрь и залог», «за первый месяц и залог»): `10 000 + 13 500 × 1`. Без множителя цена за месяц с залогом по-прежнему не складывается. Если код отклонил именно такое сложение, повторный запрос подсказывает умножить на 1. Единица не проходит при двух месяцах, при «за весь срок» и когда месяц в вопросе не назван («первый платёж»).
- **Ответ исправлен, а новый расчёт не сошёлся** (`same_numbers`): остаётся прежний проверенный расчёт, если исправленный ответ не назвал другой цены, срока или процента из договора. Иначе итога нет.
- **Плата равна залогу** (`_evaluated`): 42 000 рублей в месяц и депозит 42 000 рублей в формуле записаны одинаково. Код пробует, где какое число: `42 000 × 1 + 42 000` проходит, `42 000 + 42 000` нет. Прочтения с разными итогами, например 2 рубля и 2 тыс. рублей, отклоняются.
- **Последнее число в ряду таблицы** (`number_check._ends_row`): «Кружка, 180, 140», дальше «Тарелка». Число 140 не признавалось суммой, потому что следующая строка начинается со слова. Теперь признаётся, если в соседнем ряду столько же чисел, а видимая графа над ним в рублях. Если заголовок таблицы в приложенный пункт не попал, последняя графа с количеством от графы с ценой не отличается, как и раньше у средних граф.

- **Два разных итога рядом** (`other_total`). Модель называла 732 000 (30 × 24 400, эта сумма есть в спецификации), а в расчёт брала 15 штук и получала 366 000. Если ответ умножил цену из расчёта на другое количество и такая сумма в договоре стоит, расчёт не показан, остаётся «Итог посчитать не удалось» и пункты. Если слова называют только количество, а расчёт берёт другое, код этого не видит.

**Замер на `qa-answer-v2.4` (27.12.2026).** Свои вопросы, три повтора, поиск e5, договор любой, как на странице (`scripts/compare_answers.py`). Верный итог: число эталона есть в показанном ответе. Неверный: показана строка «Расчёт», а нужного итога в ней нет, итога быть не должно или из двух спорных назван один. Считает код.

| | верных из 23, по повторам | в среднем | неверных из 30, по повторам | в среднем |
|---|---|---|---|---|
| v2.3, первый замер | 16, 16, 17 | 16,3 | 2, 1, 1 | 1,3 |
| v2.3, повторный замер | 15, 17, 18 | 16,7 | 3, 2, 0 | 1,7 |
| v2.4 | 17, 16, 16 | 16,3 | 1, 2, 2 | 1,7 |
| v2.4, итоговый код, 28.12.2026 | 16, 17, 16 | 16,3 | 1, 0, 1 | 0,7 |

На этом наборе правки ничего не изменили: разница между строками не больше разброса между повторами. В допуск по неверным (1 из 30) уложился только последний прогон, поэтому выполненным его считать рано. Вопросов, ради которых делали правку, в наборе почти нет.

Новый закрытый набор, 14 вопросов с расчётом, новые ответы модели, главный итог эталона, по три повтора: верных 13 из 42 на v2.3 и 14 из 42 на v2.4, неверных расчётов 2 и 1. На сохранённых первых ответах верных 12 и 12, неполных расчётов 0 и 3 (вопрос про кружки и вазы: обе части верны, общей суммы нет). Вслепую ответы v2.4 не оценивали.

**Ollama.** Те же вызовы через `json_schema`, схема без вложенных необязательных полей. На живой Ollama не проверено.

Свои вопросы с подсчётом: `data/eval/questions_calc.json` (30, по ним настраивали), правило приёмки `data/eval/answers_calc_rule.md`. Тесты: `tests_v2/test_calculator.py`.

## 40. Ещё стоит прочитать: модель ищет без списка тем (27.12.2026)

Темы рисков заданы кодом, поэтому невыгодное вне списка «Пункт» пропускал. Кнопка «Поискать ещё» даёт найти его самой модели. Обычный разбор, темы и их запросы не изменились. Опыт и числа: [reports/free_risks_2026-12-27.md](../reports/free_risks_2026-12-27.md).

### Как идёт поиск (`punkt_v2/more_risks.py`, `more-v2`)

1. **Поиск.** Один вопрос на договор сразу за обе стороны (`find_prompt`). До вывода модель пишет пересказ и что условие значит для каждой стороны, затем кому оно хуже и обычное ли оно. Обычные условия и условия без проигравшего дальше не идут.
2. **Место** (`place_of`). Код ищет цитату в названном пункте и его подпунктах, затем во всём куске: номер, страница и текст берутся из хранилища, а не из ответа. Цитаты дословно нет, но в названном пункте по порядку стоят не меньше 85% её слов и все её числа (`same_words`): место узнано, показывается весь текст пункта. Так не теряется место, где модель изменила одно слово. На сохранённых ответах опыта это вернуло 3 места из 9 потерянных и не дало ни одного неверного.
3. **Перепроверка.** Каждое место отдельным вызовом (`check_prompt`). Модель видит договор, номер пункта и цитату, но не свой первый вывод и не сторону. Место остаётся за той стороной, которую назвали оба раза. Если стороны в договоре названы необычно, запрос говорит их словами (раздел 41).
4. **Показ** (`view`). Места выбранной стороны, которых нет среди видимых замечаний: общий фрагмент договора считается повтором. Замечания о чтении файла и комплекте (`NOT_ABOUT_TERMS`) место не занимают. Карточка темы с общей фразой вместо пояснения модели (`why_replaced`) тоже: о вреде она не говорит, и человек видит и её, и находку.

Правил по словам нет намеренно: смысл судит модель, и подпись блока (`CAPTION`) говорит это человеку. Код проверяет только точное: цитату, пункт, команды для ИИ (в договоре и в ответе), повтор. Место в неподтверждённом тексте скана не показывается, об этом есть строка.

### Длинный договор и сбои

- Договор длиннее 18 000 знаков (`WINDOW_CHARS`) делится на куски по границам пунктов. Запрос с таким куском и полный ответ (`FIND_OUTPUT_TOKENS`, 8000) помещаются в окно локальной модели 16 384 токена. Место перепроверяется по своему куску.
- Кусок с негодным ответом спрашивается ещё раз, затем делится пополам, до 4000 знаков. Ответ, упёршийся в предел длины, не повторяется, кусок делится сразу. Что не прочитано, названо номерами пунктов, а места без перепроверки посчитаны, но не показаны (`notes`).
- Длинный ответ даёт та же модель: `ChatStructuredModel.with_limit`. Ворота облака берут резерв по пределу из самого запроса (`cloud_guard`).

### Очередь, хранение, доступ

- Своя очередь и свой поток (`jobs.start_more`, `cancel_more`), разбор и вопросы его не ждут. На своём компьютере генерация одна (`_OLLAMA_LOCK`), поэтому ответ на вопрос приходит позже, и страница об этом говорит.
- Состояние и итог лежат в документе под ключом `_more_risks`: схема базы прежняя, прежние договоры открываются. Наружу идёт только поле `more_risks` из `view`. Удаляется вместе с договором.
- Полный разбор останавливает поиск и стирает итог. Смена стороны не трогает ни то ни другое. Итог другой версии запроса или сверки, другого типа или текста не показывается.
- Остановка видна сразу: начатый вызов закончится, но его ответ не запишется (`token`). После перезапуска поиск отмечен как прерванный.
- Адреса: `POST /api/documents/{id}/more-risks` и `…/more-risks/cancel`. Место модели, согласие на облако, строгий режим и потолок расходов проверяются так же, как у разбора; в демо на сервере работает так же, ночная очистка стирает и найденное.
- Журнал: корень `jobs.more_risks` (вызовы, токены, время, сколько найдено и показано, причина остановки), спаны `more.find` и `more.check` на каждый вопрос.

### Ограничения

- Нарушения, видные только по закону, поиск не находит: для них остаются темы.
- Противоречие между пунктами из разных кусков длинного договора не заметит.
- Тип «другой» без названных сторон не ищется.
- Не измерены: локальная модель, договоры длиннее 18 000 знаков, настоящие договоры.

Тесты: `tests_v2/test_more_risks.py`, страница в `scripts/test-simple-ui.cjs`.

## 41. Тип договора и названия сторон от модели (28.12.2026)

В названии «Договор на обучение вождению» нет слов, по которым код узнаёт тип. Договор становился «другим», и риски модель не проверяла. А в перепроверке «Поискать ещё» модель путала заказчика с исполнителем, когда договор называет их «Ученица» и «Автошкола». Оба вопроса задаёт `punkt_v2/kind.py`.

### Тип

- Название узнал код, в комплекте только приказы и акты или тип выбрал человек: модель не спрашивают (`app.analysis.titled_profile`, `kind.unknown`). Иначе один вызов по первым 3000 знаков: пять типов или «другой».
- Вызов стоит в разборе до правил (`jobs._ask_kind`, стадия «Определяем тип договора»), поэтому условия, замечания и темы сразу строятся для верного типа. Он идёт в своём потоке: кнопка «Остановить» и срок (облако 45 секунд, свой компьютер 3 минуты) действуют сразу.
- Нет модели, облако не разрешено или остановлено, скан не подтверждён, ответ негоден: остаётся тип по подсчёту слов. Следующий разбор спросит снова.
- В документе хранится `_kind`: кто назвал тип, модель или подсчёт слов. Ответ модели при повторном разборе не переспрашивается. Человек сменил тип: запись стирается, и модель его больше не трогает.
- Если повторный разбор меняет тип, решения и вопросы уходят в историю, как при ручной смене, а сторона чужого типа заменяется первой стороной нового (`jobs.context_changed`, `kind.side_for`).
- Кто определил тип, сказано в окне «О разборе». Журнал: спан `jobs.kind`.

### Названия сторон

Спрашиваются при нажатии «Поискать ещё», только если хотя бы одной стороны нет под обычным для типа названием (`usual_names`). Название принимается, если оно дословно есть в договоре и стороны названы по-разному; иначе остаются обычные. Поиск не изменился. Перепроверка получает эти названия и спрашивает сторону после объяснения (`named_schema`). В договорах с обычными названиями запрос прежний. Журнал: спан `more.names`.

Спросить тип и названия одним вызовом не вышло: из шести договоров с необычными названиями в двух модель поменяла стороны местами, в одном вернула «заказчик» и «исполнитель», которых в тексте нет. Отдельный вопрос дал верные названия во всех шести.

### Замер (`qwen3.5-9b`, AITunnel)

| Тип, договоры с известным типом | код | с моделью |
|---|---|---|
| как есть | 128 из 129 | 129 из 129, спрошена один раз |
| название стёрто | 116 из 120 | 116 из 120: четыре исправила, в четырёх ошиблась |

Три из этих четырёх ошибок: типовой контракт, перед которым стоит приказ о его утверждении. Модель называет его «другим». С настоящим названием такой контракт узнаёт код.

| «Поискать ещё» вместе с темами, второй набор, два повтора | найдено из 58 | неверных у кнопки |
|---|---|---|
| прежняя перепроверка | 40 / 38 | 3 / 4 |
| новая для всех договоров | 44 / 42 | 6 / 9 |
| новая только при необычных названиях (так в приложении) | 43 / 41 | 4 / 5 |

Числа посчитаны до правки, после которой карточка с общей фразой не прячет находку (раздел 40): с ней во всех строках найдено ещё на 3 больше, неверных столько же. Последняя строка собрана из ответов первых двух, и вариант выбран по этим же числам, поэтому на новых договорах прибавка может быть другой. Ответы поиска взяты сохранённые. Стороны названы необычно в четырёх договорах из десяти.

### Ограничения

- Агентский договор без названия модель в одном повторе из трёх назвала услугами. Займ, перевозка, хранение, страхование и безвозмездное пользование без названия все три раза остались «другими».
- Локальная модель и настоящие договоры не измерены.

Тесты: `tests_v2/test_kind.py`.
