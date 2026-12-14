# Риски моделью: `stub`, поиск `legacy`

Создано `scripts/eval_risks.py`. Модуль `punkt_v2/risks.py` (темы из кода, structured output + SGR, проверка кодом), версия промпта `risks-v1.0`. Эталон `data/eval/risks_v2.json`: 18 договоров, 174 записей; разметку сделали ИИ-исполнители, человек не проверял (`checked_by_human: false`), спорные места в `data/eval/review/risks_review.md`. Время прогона 48.1 с, из них модель 0.8 с.

## Итог (первый прогон)

| метрика | модель | правила |
|---|---|---|
| найдено рисков (эталон risk → замечание показано) | 0% (0/28) | 32% (9/28) |
| точность: из показанных замечаний эталон risk | – | 100% (9/9) |
| ложные тревоги: эталон no_risk, замечание показано | 0% (0/110) | 0% (0/110) |
| ложные тревоги на официальных формах | 0% (0/88) | 0% (0/88) |
| верный пункт у найденного риска | – | 100% (9/9) |
| найдено рисков без сомнений в разметке | 0% (0/18) | 44% (8/18) |
| эталон unclear, замечание показано (не ошибка, справочно) | 0% (0/36) | 11% (4/36) |
| вердикт модели до проверки совпал с эталоном | 63% (110/174) | – |
| «риск» модели отклонён проверкой кодом | – | – |
| показано с вырезанным текстом (правовой вывод, иероглифы) | – | – |

Вызовов модели 48, токенов на входе 0, на выходе 0. Ошибки модели: 0 (нет).

## По типам договоров

| | модель: найдено | модель: точность | модель: ложные | правила: найдено | правила: ложные |
|---|---|---|---|---|---|
| трудовые (взгляд работника) | 0% (0/16) | – | 0% (0/97) | 38% (6/16) | 0% (0/97) |
| услуги (обе стороны) | 0% (0/12) | – | 0% (0/13) | 25% (3/12) | 0% (0/13) |

## Ошибки модели (первый прогон)

| договор | тема | эталон | вердикт модели | показано | причина | пункты |
|---|---|---|---|---|---|---|
| employment | probation | risk | no_risk | нет |  |  |
| employment | bonus_discretion | risk | no_risk | нет |  |  |
| employment | unilateral_change | risk | no_risk | нет |  |  |
| employment_risky_a | probation | risk | no_risk | нет |  |  |
| employment_risky_a | vacation | risk | no_risk | нет |  |  |
| employment_risky_a | pay_schedule | risk | no_risk | нет |  |  |
| employment_risky_a | bonus_discretion | risk | no_risk | нет |  |  |
| employment_risky_a | deductions | risk | no_risk | нет |  |  |
| employment_risky_a | fines | risk | no_risk | нет |  |  |
| employment_risky_a | full_liability | risk | no_risk | нет |  |  |
| employment_risky_b | irregular_day | risk | no_risk | нет |  |  |
| employment_risky_b | training_costs | risk | no_risk | нет |  |  |
| employment_risky_b | non_compete | risk | no_risk | нет |  |  |
| employment_risky_b | unilateral_change | risk | no_risk | нет |  |  |
| services | unilateral_refusal | risk | no_risk | нет |  |  |
| services | jurisdiction | risk | no_risk | нет |  |  |
| services | penalty | risk | no_risk | нет |  |  |
| services | acceptance | risk (спорно) | no_risk | нет |  |  |
| rostrud_td_mikropredpriyatie_pp858 | bonus_discretion | risk (спорно) | no_risk | нет |  |  |
| git27_obrazec_td_habarovsk | bonus_discretion | risk | no_risk | нет |  |  |
| 223_aerodinamika | jurisdiction | risk (спорно) | no_risk | нет |  |  |
| 223_ohrana | jurisdiction | risk (спорно) | no_risk | нет |  |  |
| 223_ohrana | liability_cap | risk (спорно) | no_risk | нет |  |  |
| 44_reklama_v4 | unilateral_refusal | risk (спорно) | no_risk | нет |  |  |
| 44_reklama_v4 | jurisdiction | risk (спорно) | no_risk | нет |  |  |
| fed_obuchenie_ot | unilateral_refusal | risk (спорно) | no_risk | нет |  |  |
| fed_obuchenie_ot | unilateral_change_services | risk (спорно) | no_risk | нет |  |  |
| fed_obuchenie_ot | liability_cap | risk (спорно) | no_risk | нет |  |  |

## Показанные замечания модели (первый прогон)


Как читать. Точность и ложные тревоги считаются только по записям с вердиктом эталона risk или no_risk. Официальные формы (Роструд, Минтруд, Минобрнауки, госзакупки) без заложенных нарушений: ложная тревога на них прямо означает шум для пользователя. У правил есть проверки только для пяти тем (испытание, премия, одностороннее изменение, односторонний отказ, неустойка), поэтому их «найдено» ограничено.

