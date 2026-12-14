# Наборы для оценки

Все наборы составлены по открытым договорам репозитория (`data/goszakupki`, `data/labor`, `data/samples`). Разметку делали ИИ-исполнители по тексту договоров, юрист её не проверял (в записях `checked_by_human: false`). Поэтому цифры оценки показывают качество на этих наборах, а не юридическую точность.

| Файл | Что внутри | Чем считается | Отчёт |
|---|---|---|---|
| `retrieval_v2.json` | 42 вопроса по договорам услуг, госзакупок и синтетике: ожидаемые пункты и дословные цитаты; dev 25, test 17; 7 без ответа | `scripts/eval_answers.py`, `scripts/retrieval_exp.py` | `reports/answers_eval_*.md`, `reports/retrieval_exp_v2.md` |
| `retrieval_labor.json` | 18 вопросов по трём трудовым шаблонам Роструда, 4 без ответа | те же | те же |
| `retrieval_labor_2.json` | 32 вопроса по шести трудовым договорам из `data/labor/txt`, 4 без ответа | `scripts/eval_labor_2.py` | `reports/labor_2_eval.md` |
| `answers_v2.json` | эталонные ответы на 60 вопросов первых двух наборов (связь по `id`) | `scripts/eval_answers.py` | `reports/answers_eval_*.md` |
| `fields_v2.json` | ключевые условия 11 документов: 134 записи со статусом (`present`, `blank`, `absent`, `conflict`), пунктом и цитатой | `scripts/eval_fields.py` | `reports/fields_eval_*.md` |
| `risks_v2.json` | риски 18 договоров: 174 записи (риск, нет риска, нельзя понять) по темам `punkt_v2/risks.py` | `scripts/eval_risks.py` | `reports/risks_eval_*.md` |

Как составлены наборы, поля записей и проверки целостности (`scripts/check_retrieval_set.py`, `check_answers_set.py`, `check_fields_set.py`): [RETRIEVAL_V2.md](RETRIEVAL_V2.md).

Происхождение, SHA-256 и лицензия синтетических текстов записаны в `../samples/provenance.json`. Реальные заключённые договоры и персональные данные в наборы не входят.
