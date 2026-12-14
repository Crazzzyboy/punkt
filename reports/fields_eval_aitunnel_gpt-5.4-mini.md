# Условия моделью: `aitunnel:gpt-5.4-mini`, поиск `e5`

Создано `scripts/eval_fields.py --model`. Модуль `punkt_v2/fields.py` (structured output + SGR, проверка кодом). Эталон `data/eval/fields_v2.json` (134 записи, 11 документов) написал ИИ-исполнитель, человек его не проверял. Версия промпта и схемы `fields-v2.1`. Время прогона 263.7 с, из них модель 93.9 с.

## Итог

| метрика | модель | правила |
|---|---|---|
| статус из четырёх (present/blank/absent/conflict) верен | 63% (84/134) | не различают |
| «есть / нет» верно (что видит пользователь; unclear = результат правил) | 93% (125/134) | 93% (125/134) |
| из условий «нет» показано «нет» | 59% (10/17) | 53% (9/17) |
| из «в шаблоне пропуск» статус blank | 43% (20/46) | 0 (не различают) |
| пункт верен (оба нашли, хотя бы один источник в эталонном пункте) | 95% (109/115) | 88% (102/116) |
| все пункты-источники модели в эталоне (строже, только ответы модели) | 53% (55/103) | - |
| значение совпало (present у обоих, эталон со значением) | 78% (21/27) | не сравнивается |
| потолок: эталонный пункт среди кандидатов | 93% (109/117) | - |
| ответ модели принят проверкой кодом | 90% (120/134) | - |

Вызовов модели 49 (на договор 4–5, в среднем 4.5), токенов на входе 146257, на выходе 8570, стоимость 9.91 ₽ (цена 15/900 ₽ за 1 млн токенов вход/выход). Промпт на договор в среднем 30224 знаков.

Как читать. «Статус из четырёх» строгий: unclear всегда ошибка. «Есть / нет» сравним с базовой линией правил (`fields_eval_rules.md`): там unclear правил считался «найдено», здесь unclear модуля показывает результат правил. Значение совпало: все числа эталона есть в значении модели и не меньше половины слов эталона (по первым 5 буквам). Потолок: нашёл ли поиск (e5 по описанию условия + фрагменты правил) эталонный пункт вообще.

## Матрица статусов (строки эталон, столбцы модуль)

| эталон | present | blank | absent | conflict | unclear |
|---|---|---|---|---|---|
| present (71) | 54 | 5 | 1 | 1 | 10 |
| blank (46) | 18 | 20 | 0 | 5 | 3 |
| absent (17) | 4 | 2 | 10 | 0 | 1 |
| conflict (0) | 0 | 0 | 0 | 0 | 0 |

Причины unclear: model_error:model_schema_invalid 11, value_unsupported 3.

## По ключам

| ключ | записей | статус из 4 | есть/нет | пункт | значение | потолок | принято |
|---|---|---|---|---|---|---|---|
| parties | 11 | 36% (4/11) | 91% (10/11) | 89% (8/9) | - | 89% (8/9) | 9 |
| subject | 11 | 64% (7/11) | 91% (10/11) | 100% (10/10) | 83% (5/6) | 82% (9/11) | 9 |
| price | 7 | 71% (5/7) | 100% (7/7) | 100% (5/5) | 100% (1/1) | 100% (5/5) | 7 |
| payments | 11 | 64% (7/11) | 82% (9/11) | 100% (9/9) | 100% (2/2) | 100% (9/9) | 11 |
| start_date | 11 | 64% (7/11) | 82% (9/11) | 100% (8/8) | 100% (3/3) | 89% (8/9) | 11 |
| term | 11 | 45% (5/11) | 82% (9/11) | 100% (9/9) | 50% (1/2) | 100% (9/9) | 11 |
| obligations | 11 | 73% (8/11) | 100% (11/11) | 82% (9/11) | 100% (1/1) | 91% (10/11) | 8 |
| liability | 11 | 64% (7/11) | 91% (10/11) | 80% (8/10) | 0% (0/1) | 80% (8/10) | 10 |
| termination | 11 | 73% (8/11) | 100% (11/11) | 100% (9/9) | 100% (1/1) | 100% (9/9) | 8 |
| jurisdiction | 11 | 73% (8/11) | 100% (11/11) | 100% (7/7) | 50% (1/2) | 100% (7/7) | 10 |
| salary | 4 | 75% (3/4) | 100% (4/4) | 100% (4/4) | 0% (0/1) | 100% (4/4) | 4 |
| bonus | 4 | 50% (2/4) | 100% (4/4) | 100% (4/4) | 50% (1/2) | 100% (4/4) | 4 |
| job_title | 4 | 75% (3/4) | 100% (4/4) | 100% (4/4) | 100% (1/1) | 100% (4/4) | 3 |
| workplace | 4 | 50% (2/4) | 100% (4/4) | 100% (4/4) | 100% (1/1) | 100% (4/4) | 3 |
| probation | 4 | 50% (2/4) | 100% (4/4) | 100% (4/4) | 100% (1/1) | 100% (4/4) | 4 |
| work_schedule | 4 | 50% (2/4) | 100% (4/4) | 100% (4/4) | 100% (2/2) | 100% (4/4) | 4 |
| local_acts | 4 | 100% (4/4) | 100% (4/4) | 75% (3/4) | - | 75% (3/4) | 4 |

## По типам

| тип | записей | статус из 4 | есть/нет | пункт | значение | потолок | принято |
|---|---|---|---|---|---|---|---|
| services | 70 | 64% (45/70) | 89% (62/70) | 91% (49/54) | 73% (11/15) | 88% (49/56) | 64 |
| employment | 64 | 61% (39/64) | 98% (63/64) | 98% (60/61) | 83% (10/12) | 98% (60/61) | 56 |

## По документам

| документ | вызовов | промпт, знаков | время, с | ошибки модели |
|---|---|---|---|---|
| 223_aerodinamika | 4 | 25727 | 13.9 | - |
| 223_ohrana | 5 | 33778 | 9.9 | model_schema_invalid, model_schema_invalid |
| 44_reklama_v4 | 5 | 35688 | 9.6 | model_schema_invalid |
| fed_obuchenie_ot | 4 | 28598 | 7.5 | - |
| 44_ddd_usloviya | 5 | 23111 | 10.5 | model_schema_invalid, model_schema_invalid |
| 44_ventilyaciya_usloviya | 4 | 24875 | 7.5 | - |
| employment | 4 | 18199 | 9.5 | - |
| services | 4 | 16265 | 10.8 | - |
| rostrud_td_bessrochnyj | 4 | 30615 | 11.1 | - |
| rostrud_td_mikropredpriyatie_pp858 | 5 | 59085 | 11.9 | model_schema_invalid |
| rostrud_td_distancionnyj | 5 | 36532 | 12.2 | model_schema_invalid, model_schema_invalid |

## Статус не совпал: 50

| документ | ключ | эталон | модуль | причина | пункты эталона | пункты модуля |
|---|---|---|---|---|---|---|
| 223_aerodinamika | start_date | present | blank | - | 11.1, 1.3 | 1.3, 1.3, 2.4.7 |
| 223_aerodinamika | liability | blank | present | - | 2.4.17, 2.1.5 | 2.1.5, 2.3.1, 2.4.3, 2.4.23 |
| 223_aerodinamika | jurisdiction | present | blank | - | 8.4, 8.1 | 8.1, 8.2, 8.3, 8.4 |
| 223_ohrana | parties | blank | present | - | преамбула | - |
| 223_ohrana | start_date | present | blank | - | 12.1, 1.3 | 1.3, 1.3 |
| 223_ohrana | liability | present | unclear | model_error:model_schema_invalid | 5.1 | 2.1.5, 2.3.1, 2.4.3, 5.1 |
| 223_ohrana | termination | present | unclear | model_error:model_schema_invalid | 8.4, 4.2 | 10, 4.2, 8.2 |
| 223_ohrana | jurisdiction | present | unclear | model_error:model_schema_invalid | 9.4, 9.1 | 5.8, 9, 9.1, 9.4 |
| 44_reklama_v4 | parties | blank | present | - | преамбула | 3, 3 |
| 44_reklama_v4 | price | blank | present | - | 3.1, 3.2 | 3.1, 3.2, 3.3 |
| 44_reklama_v4 | start_date | present | absent | - | 13.1 | - |
| 44_reklama_v4 | term | blank | present | - | 13.1, 4.2 | 4, 4.2,  |
| 44_reklama_v4 | liability | blank | present | - | 13.1 | 2.2.3, 2.4.6.5, 7.6, 10.3 |
| 44_reklama_v4 | jurisdiction | present | blank | - | 10.5, 10.1 | 10.1, 10.4, 10.5 |
| fed_obuchenie_ot | parties | blank | present | - | преамбула | , , 13 |
| fed_obuchenie_ot | price | blank | conflict | - | 2.2, 2.3 | 2.2,  |
| fed_obuchenie_ot | payments | blank | conflict | - | 2.6, 2.7 | 2.5, 2.6, 2.7, 2.10 |
| 44_ddd_usloviya | parties | absent | unclear | model_error:model_schema_invalid | - | 2.16 |
| 44_ddd_usloviya | subject | present | unclear | model_error:model_schema_invalid | 2.5 | - |
| 44_ddd_usloviya | payments | absent | present | - | - | 4.1, 1.2 |
| 44_ddd_usloviya | term | absent | blank | - | - | 1.2, 2.2, 2.13 |
| 44_ddd_usloviya | obligations | present | unclear | model_error:model_schema_invalid | 2, 4 | , 2, 2.1, 2.2 |
| 44_ventilyaciya_usloviya | payments | absent | present | - | - | 2.2.1, 2.3.3 |
| 44_ventilyaciya_usloviya | start_date | absent | present | - | - | 1.1, 1.2, 1.4, 1.5 |
| 44_ventilyaciya_usloviya | term | absent | blank | - | - | 2.4.9, 2.1.3, 2.2.5 |
| employment | obligations | present | unclear (модель: present) | value_unsupported | 4.2 | 4.2 |
| rostrud_td_bessrochnyj | parties | blank | present | - | преамбула | - |
| rostrud_td_bessrochnyj | subject | blank | present | - | 1.1 | 1.1 |
| rostrud_td_bessrochnyj | term | blank | present | - | 1.7 | 1.7 |
| rostrud_td_bessrochnyj | liability | absent | present | - | - | 6.3.11 |
| rostrud_td_bessrochnyj | bonus | present | blank | - | 3.3 | 3.3, 3.1 |
| rostrud_td_bessrochnyj | work_schedule | blank | present | - | 2.1, 2.3 | 2.3, 2.2, 2.1, 2.4 |
| rostrud_td_mikropredpriyatie_pp858 | parties | blank | present | - | преамбула | , ,  |
| rostrud_td_mikropredpriyatie_pp858 | subject | blank | present | - | 1, 11 | 1, 11 |
| rostrud_td_mikropredpriyatie_pp858 | term | blank | present | - | 6 | 6 |
| rostrud_td_mikropredpriyatie_pp858 | termination | present | unclear (модель: present) | value_unsupported | 12, 10 | 10, 34 |
| rostrud_td_mikropredpriyatie_pp858 | workplace | blank | present | - | 2 | 2, 3, 9 |
| rostrud_td_mikropredpriyatie_pp858 | probation | blank | present | - | 7 | 7 |
| rostrud_td_mikropredpriyatie_pp858 | work_schedule | blank | present | - | 18, 19 | 18 |
| rostrud_td_distancionnyj | parties | blank | unclear | model_error:model_schema_invalid | преамбула | , 8.4 |
| rostrud_td_distancionnyj | subject | present | unclear | model_error:model_schema_invalid | 1.2, 2.2.1 | 1, 1.1, 1.2, 1.3 |
| rostrud_td_distancionnyj | payments | present | conflict | - | 5.4 | 5.4, 5.2 |
| rostrud_td_distancionnyj | term | blank | conflict | - | 1.6 | 1.6, 1.3 |
| rostrud_td_distancionnyj | obligations | present | unclear | model_error:model_schema_invalid | 2.2.1, 3.2.2 | 1.10, 2, 2.1.3, 2.2 |
| rostrud_td_distancionnyj | termination | present | unclear (модель: present) | value_unsupported | 7.2, 7.3.1 | 1.9, 2.1.1, 7, 7.2 |
| rostrud_td_distancionnyj | salary | blank | conflict | - | 5.2 | 5.2, 5.1, 5.2 |
| rostrud_td_distancionnyj | bonus | blank | present | - | 5.3 | 3.1.3, 5.3 |
| rostrud_td_distancionnyj | job_title | blank | unclear | model_error:model_schema_invalid | 1.1 | , 1.1, 1.2, 1.3 |
| rostrud_td_distancionnyj | workplace | blank | unclear | model_error:model_schema_invalid | 1.4 | , 1.2, 1.3, 1.4 |
| rostrud_td_distancionnyj | probation | blank | conflict | - | 1.8 | 1.8, 1.8 |
