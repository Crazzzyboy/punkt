# Наборы для оценки

В наборах есть открытые и выдуманные договоры. Разметку сделал ИИ, юрист не проверял (`checked_by_human: false`). Результаты относятся к этим договорам. По ним нельзя судить о юридической точности.

| Файл | Что внутри | Чем считается | Отчёт |
|---|---|---|---|
| `retrieval_v2.json` | 42 вопроса по договорам услуг, госзакупок и синтетике: ожидаемые пункты и дословные цитаты; dev 25, test 17; 7 без ответа | `scripts/eval_answers.py`, `scripts/retrieval_exp.py` | `reports/answers_eval_*.md`, `reports/retrieval_exp_v2.md` |
| `retrieval_labor.json` | 18 вопросов по трём трудовым шаблонам Роструда, 4 без ответа | те же | те же |
| `retrieval_labor_2.json` | 32 вопроса по шести трудовым договорам из `data/labor/txt`, 4 без ответа | `scripts/eval_labor_2.py` | `reports/labor_2_eval.md` |
| `answers_v2.json` | эталонные ответы на 60 вопросов первых двух наборов (связь по `id`) | `scripts/eval_answers.py` | `reports/answers_eval_*.md` |
| `fields_v2.json` | ключевые условия 11 документов: 134 записи со статусом (`present`, `blank`, `absent`, `conflict`), пунктом и цитатой | `scripts/eval_fields.py` | `reports/fields_eval_*.md` |
| `review/meaning_review.md` | 40 пар «вопрос, ответ, цитаты» для человека: по ним сверяется модель-судья | `scripts/meaning_review.py` | `reports/meaning_judge_vs_people.md` (заполнен 26.12.2026 одним человеком) |
| `risks_v2.json` | риски 18 договоров: 174 записи (риск, нет риска, нельзя понять) по темам `punkt_v2/risks.py` | `scripts/eval_risks.py` | `reports/risks_eval_*.md` |
| `fields_types.json` | ключевые условия 19 договоров аренды, поставки и подряда: 190 записей | `scripts/eval_fields.py --set types` | `reports/fields_eval_*_types_dev.md` |
| `risks_types.json` | риски тех же 19 договоров: 133 записи по темам из `docs/NEW_TYPES.md` | `scripts/eval_risks.py --set types` | `reports/risks_eval_*_types_dev.md` |
| `risks_sides.json` | «стороны»: 10 выдуманных договоров из `data/sides`, одно условие оценено за каждую сторону (142 записи), и 24 условия; весь набор настроечный | `scripts/eval_sides.py` | `reports/sides_eval_*_risks_sides_*.md` |
| `risks_sides_test.json` | закрытый набор «чья сторона»: 10 договоров из `data/sides_test`, 74 условия, каждое оценено для двух сторон (148 записей), и 60 ключевых условий. Размечал ИИ в два прохода, юрист не проверял | проверка `scripts/check_sides_test.py`; замеры 24.12 и 26.12 | открыт, 26.12 второй раз |
| `risks_second_side.json` | темы второй стороны (`docs/V2_DESIGN.md`, раздел 35): риски за работодателя, исполнителя, арендодателя, поставщика и подрядчика по договорам `data/second_side`, `data/sides` и коротким своим; весь набор настроечный, слова проверки подбирали по нему | `scripts/eval_risks.py` | `reports/sides_eval_aitunnel_qwen3.5-9b_risks_second_side_audit_fix.*` |
| `holdout_2_questions.json`, `holdout_2_risks.json` | 10 новых выдуманных договоров, 60 вопросов, 142 условия с указанием стороны, из них 58 вредных | [Описание](../holdout_final/second/README.md), проверка `scripts/check_holdout_2.py`, сравнение ответов `scripts/compare_answers.py` | Открыт 27.12. [Отчёт](../../reports/holdout_2_2026-12-27.md), [ответы](../../reports/holdout_2_answers.json), [риски](../../reports/holdout_2_risks.json) |
| `holdout_3_questions.json`, `holdout_3_risks.json` | 10 обычных выдуманных договоров, 50 вопросов, 67 условий с указанием стороны, из них 34 вредных | [Описание](../holdout_final/third/README.md), проверка `scripts/check_holdout_3.py` | `reports/ordinary_2026-12-28.md` |
| `holdout_risks.json`, `holdout_questions.json`, `holdout_fields.json` | прежний закрытый набор: 10 новых выдуманных договоров из `data/holdout_final`, 212 записей о рисках и 39 условий без темы, 60 вопросов, 112 условий. Размечал ИИ в два прохода, юрист не проверял | `scripts/final_eval.py run --parts holdout --open-test`, один раз; проверка `scripts/check_holdout.py` | открыт 26.12, повторно 27.12 для проверки ответов и «Поискать ещё» ([отчёт](../../reports/free_risks_2026-12-27.md)) |
| `questions_types.json` | 30 вопросов по ним, по 10 на тип, 6 без ответа; эталонный ответ лежит в той же записи | `scripts/eval_answers.py --set types` | `reports/answers_eval_*_types_dev.md` |

Закрытый набор `risks_sides_test.json` уже открыт: если после этого что-то поменяли по его ошибкам, честной проверкой он больше не считается. 27.12 по шести его выдуманным договорам (`vyd_*`) подбирали запросы «Поискать ещё» (`scripts/exp_free_risks.py`). Правила разметки: [data/sides_test/README.md](../sides_test/README.md).

## Прежние и новые ответы на вопросы

На наборе 27.12 до открытия сравнили старые правила и вариант без правил о смысле. Тогда же проверили риски за обе стороны до правки темы «суд». Ответы с калькулятором оценивали уже после открытия. В сводный замер `final_eval.py` этот набор не входит.

`scripts/compare_answers.py run` задаёт одни и те же вопросы нескольким версиям и складывает разные ответы в один лист без имён версий; `decide` считает итог по правилу [answers_choice_rule.md](answers_choice_rule.md), которое записано до запуска. Для калькулятора свои вопросы `questions_calc.json` (30: подсчёт, спор двух цен, нехватка данных; договоры из `data/calc`, `data/sides` и других открытых наборов) и правило [answers_calc_rule.md](answers_calc_rule.md).

## Аренда, поставка и подряд: dev и test

Наборы `*_types.json` размечены до того, как под эти типы написали код и промпты. Каждый договор целиком отнесён к одной части, поле `split`.

| Тип | dev | test |
|---|---|---|
| Аренда и наём | 4 договора: Мурманск (жильё и нежилое), Белогорск, `lease_risky_a` | 3: Провидения, Астрахань, `lease_risky_b` |
| Поставка | 4: `44_postavka_tovarov_v4`, `223_postavka_produktov`, `fed_postavka_medizdeliy`, `supply_risky_a` | 2: `fed_postavka_ptp`, `supply_risky_b` |
| Подряд | 4: `44_tek_remont_v4`, `44_kap_remont_v2`, `fed_restavraciya`, `works_risky_a` | 2: `fed_montazh_pb`, `works_risky_b` |

**Часть test при настройке не смотрят.** Промпты, описания тем, слова для поиска и пороги подбирают только по dev. Test запускают один раз на готовой версии и записывают результат как есть. Если после этого что-то поменяли по ошибкам test, эта часть больше не честная проверка, и об этом нужно написать в отчёте.

24.12 test открыли второй раз: запросы о рисках поменяли, чтобы модель не путала стороны. Меняли не по ошибкам test, но эта часть уже не вполне независима.

Скрипты берут dev, если не указать `--split test`. Договор из test без этого флага не возьмётся, даже если назвать его по имени. Целостность наборов проверяет `scripts/check_types_set.py`. Итог замера на dev: [reports/types_dev_2026-12-23.md](../../reports/types_dev_2026-12-23.md).

Исправление эталона 23.12.2026, часть dev: в `fed_postavka_medizdeliy` пункт о спорах есть (17.3), на месте суда пропуск. Раньше было записано, что такого пункта нет. Ошибку заметили по ответам модели и проверили по тексту.

## Стороны: кому невыгодно условие

Запись: тема, сторона `party`, вердикт для неё, `bears` (кого условие обременяет, код стороны или `both`), пункт, цитата. Риск, если условие хуже именно для этой стороны; одинаковое для обеих само по себе не риск; условие против закона, но выгодное стороне, для неё не риск. Целостность: `python scripts/check_sides_set.py [файл]`.

```
python scripts/eval_sides.py --model aitunnel:qwen3.5-9b --cache .runtime/eval/cache --max-rub 5
python scripts/eval_sides.py --file data/eval/risks_sides_test.json --open-test --model aitunnel:qwen3.5-9b   # отложенный набор, один раз
```

Договоры с `split: test` без `--open-test` не берутся. Итог считается по всем записям и без тех, где разметчик сомневался (непустое `doubt`). Условия, которых программа у этого типа не показывает, пропускаются и названы в отчёте.

## Итоговый замер одной командой

`scripts/final_eval.py` запускает все части по важности, следит за общим потолком расходов и собирает сводку `reports/final_eval_<метка>.md`.

```
python scripts/final_eval.py plan                            # что войдёт и сколько стоит, без сети
python scripts/final_eval.py balance                         # баланс AITunnel, бесплатно
python scripts/final_eval.py probe --max-rub 25              # один вопрос модели и судье, около 0,4 ₽
python scripts/final_eval.py run --max-rub 85 --open-test --tag review --run-dir .runtime/review    # весь замер; 85 ₽ это верхняя оценка
```

- **Метка `--tag`** попадает в имена отчётов. Без неё это `final`, и новый замер затрёт сохранённые отчёты.

- **Прервали:** запустите ту же команду. Готовые ответы лежат в папке `--run-dir` (без неё в `.runtime/final_eval/`) и второй раз не оплачиваются.
- **Потолок** общий на пробу, прогон и повторы. Он отдельный от потолка приложения. Если на часть по верхней оценке не хватает, она не начинается, и в сводке это видно.
- **Баланс** читается до первого платного вопроса и после замера. В сводке стоят обе суммы: списанная по балансу и записанная в учёте.
- **Сбой сети или облака** не считается ошибкой модели: такие записи стоят в столбце «не измерено» и в доли не входят. Обрезанный ответ и ответ не по схеме считаются ошибкой модели.
- **Без `--open-test`** часть test новых типов не запускается.
- **Закрытый набор 25.12** в этот замер не входит: его части называют явно, `--parts holdout`, и тоже с `--open-test`. Метка, кэш и учёт расходов у него свои. Команда: [data/holdout_final/README.md](../holdout_final/README.md).

На своём компьютере, через Ollama (без денег, но долго):

```
python scripts/final_eval.py probe --provider ollama
python scripts/final_eval.py run --provider ollama --parts answers_types_dev,answers_old_dev --max-hours 8
```

Проба задаёт один вопрос, печатает скорость, прогноз по частям и хватит ли приложению предела ожидания (`PUNKT_V2_OLLAMA_TIMEOUT`, обычно 120 секунд).

О цифрах:

- Договоры, темы и эталон составил один и тот же ИИ, и он видел test. Слова-признаки типа из `docs/NEW_TYPES.md` проверены на всех договорах сразу.
- Больше половины рисков поставки и подряда заложено в синтетические договоры: в официальных формах условия ровные, а числа не заполнены.
- В test мало записей (по 14 записей о рисках у поставки и подряда), поэтому одна ошибка заметно меняет проценты.
- Спорные места: [review/types_review.md](review/types_review.md).

## Чужая модель на своём сервере

Модель любого OpenAI-совместимого сервера (llama-server, vLLM, SGLang) меряется теми же скриптами. В приложение она не добавляется. Адрес, имя и ключ задают в `.env` или в окружении:

```
PUNKT_EVAL_BASE_URL=https://сервер/v1
PUNKT_EVAL_MODEL=имя модели, как его отдаёт сервер
PUNKT_EVAL_API_KEY=ключ, если нужен
```

```
python scripts/final_eval.py probe --provider server                 # минуты
python scripts/final_eval.py run --provider server --workers 4       # настроечные договоры, прервали: та же команда продолжит
python scripts/compare_models.py reports/final_eval_final.json reports/final_eval_server_<модель>_final.json
```

- **Проба** проверяет связь, ключ, имя модели и длину контекста, подбирает, как выключить рассуждения и каким способом просить ответ по схеме (`function_calling` или `json_schema`), измеряет скорость. Выбор запоминается в папке замера.
- **На сервер уходят только открытые договоры**: действует та же проверка, что у облака в строгом режиме.
- **Отложенные договоры (test) закрыты**, пока нет флага `--open-test`: модели сравнивают на настроечных.
- **Денег нет**, вместо потолка часы (`--max-hours`). `--workers` задаёт, сколько запросов идёт одновременно, не больше.
- **Судьи смысла** в этом замере нет: он работает в платном облаке.
- **Сменили модель под тем же именем** (другое квантование): задайте новую папку `--run-dir` и метку `--tag`, иначе ответы возьмутся из кэша.

Если сервер доступен только с компьютера сокомандника, он запускает `python scripts/team_check.py --provider server --long --workers 4` у себя и присылает один файл `Результат_проверки_server_<модель>.json`: `compare_models.py` принимает его вместо сводки.

Архив для сокомандника без отчётов и вердиктов судьи собирает `python scripts/make_team_archive.py <файл.zip>`.

## Остальное

Смысл ответов оценивает модель-судья: `scripts/eval_meaning.py`, отчёт `reports/meaning_eval_*.md`. Тип договора сверяется с полем `contract_type` в `data/goszakupki/processed`: `scripts/eval_profile.py`, отчёт `reports/profile_eval.md`. Итоговые цифры версии 24.12 (до исправлений 25.12): [reports/final_eval_v2.md](../../reports/final_eval_v2.md), с прежними запросами о рисках [reports/final_eval_final.md](../../reports/final_eval_final.md).

Как составлены наборы, поля записей и проверки целостности (`scripts/check_retrieval_set.py`, `check_answers_set.py`, `check_fields_set.py`): [RETRIEVAL_V2.md](RETRIEVAL_V2.md).

Происхождение, SHA-256 и лицензия синтетических текстов записаны в `../samples/provenance.json`. Реальные заключённые договоры и персональные данные в наборы не входят.
