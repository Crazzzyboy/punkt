# Условия моделью: `aitunnel:qwen3.5-9b`, поиск `e5`

Создано `scripts/eval_fields.py --model`. Модуль `punkt_v2/fields.py` (structured output + SGR, проверка кодом). Эталон `data/eval/fields_v2.json` (134 записей, 11 документов) написал ИИ, человек его не проверял. Версия промпта и схемы `fields-v2.2`. Время прогона 131.8 с, из них модель 169.9 с.

## Итог

| метрика | модель | правила |
|---|---|---|
| статус из четырёх (present/blank/absent/conflict) верен | 63% (84/134) | не различают |
| «есть / нет» верно (что видит пользователь; unclear = результат правил) | 93% (125/134) | 93% (125/134) |
| из условий «нет» показано «нет» | 47% (8/17) | 53% (9/17) |
| из «в шаблоне пропуск» статус blank | 72% (33/46) | 0 (не различают) |
| пункт верен (оба нашли, хотя бы один источник в эталонном пункте) | 91% (107/117) | 88% (102/116) |
| все пункты-источники модели в эталоне (строже, только ответы модели) | 68% (62/91) | - |
| значение совпало (present у обоих, эталон со значением) | 83% (19/23) | не сравнивается |
| потолок: эталонный пункт среди кандидатов | 93% (109/117) | - |
| ответ модели принят проверкой кодом | 78% (105/134) | - |
| ответа модели не было (негодный ответ: обрезан или не по схеме) | 16% (21/134) | - |

Вызовов модели 52 (на договор 4–6, в среднем 4.7), токенов на входе 156388, на выходе 11069, стоимость 2.94 ₽ (цена 17/25 ₽ за 1 млн токенов вход/выход). Промпт на договор в среднем 30507 знаков.

Как читать. «Статус из четырёх» строгий: unclear всегда ошибка. «Есть / нет» сравним с базовой линией правил (столбец «правила», те же договоры и тот же код): там unclear правил считался «найдено», здесь unclear модуля показывает результат правил. Значение совпало: все числа эталона есть в значении модели и не меньше половины слов эталона (по первым 5 буквам). Потолок: нашёл ли поиск (e5 по описанию условия + фрагменты правил) эталонный пункт вообще.

## Матрица статусов (строки эталон, столбцы модуль)

| эталон | present | blank | absent | conflict | unclear |
|---|---|---|---|---|---|
| present (71) | 45 | 5 | 0 | 1 | 20 |
| blank (46) | 7 | 33 | 0 | 0 | 6 |
| absent (17) | 4 | 4 | 6 | 0 | 3 |
| conflict (0) | 0 | 0 | 0 | 0 | 0 |

Причины unclear: model_error:model_schema_invalid 21, value_unsupported 8.

## По ключам

| ключ | записей | статус из 4 | есть/нет | пункт | значение | потолок | принято |
|---|---|---|---|---|---|---|---|
| parties | 11 | 45% (5/11) | 82% (9/11) | 89% (8/9) | - | 89% (8/9) | 7 |
| subject | 11 | 55% (6/11) | 100% (11/11) | 82% (9/11) | 100% (4/4) | 82% (9/11) | 7 |
| price | 7 | 100% (7/7) | 100% (7/7) | 100% (5/5) | 100% (1/1) | 100% (5/5) | 7 |
| payments | 11 | 82% (9/11) | 82% (9/11) | 100% (9/9) | 67% (2/3) | 100% (9/9) | 11 |
| start_date | 11 | 55% (6/11) | 82% (9/11) | 89% (8/9) | 67% (2/3) | 89% (8/9) | 11 |
| term | 11 | 64% (7/11) | 82% (9/11) | 100% (9/9) | 100% (1/1) | 100% (9/9) | 10 |
| obligations | 11 | 55% (6/11) | 100% (11/11) | 82% (9/11) | 100% (1/1) | 91% (10/11) | 6 |
| liability | 11 | 64% (7/11) | 100% (11/11) | 70% (7/10) | 0% (0/1) | 80% (8/10) | 8 |
| termination | 11 | 27% (3/11) | 91% (10/11) | 100% (9/9) | - | 100% (9/9) | 6 |
| jurisdiction | 11 | 64% (7/11) | 100% (11/11) | 100% (7/7) | 100% (2/2) | 100% (7/7) | 8 |
| salary | 4 | 100% (4/4) | 100% (4/4) | 100% (4/4) | 0% (0/1) | 100% (4/4) | 4 |
| bonus | 4 | 75% (3/4) | 100% (4/4) | 100% (4/4) | 100% (1/1) | 100% (4/4) | 3 |
| job_title | 4 | 75% (3/4) | 100% (4/4) | 100% (4/4) | 100% (1/1) | 100% (4/4) | 3 |
| workplace | 4 | 50% (2/4) | 100% (4/4) | 100% (4/4) | 100% (1/1) | 100% (4/4) | 3 |
| probation | 4 | 75% (3/4) | 100% (4/4) | 100% (4/4) | 100% (1/1) | 100% (4/4) | 4 |
| work_schedule | 4 | 75% (3/4) | 100% (4/4) | 100% (4/4) | 100% (2/2) | 100% (4/4) | 4 |
| local_acts | 4 | 75% (3/4) | 100% (4/4) | 75% (3/4) | - | 75% (3/4) | 3 |

## По типам

| тип | записей | статус из 4 | есть/нет | пункт | значение | потолок | принято |
|---|---|---|---|---|---|---|---|
| services | 70 | 56% (39/70) | 87% (61/70) | 84% (47/56) | 82% (9/11) | 88% (49/56) | 54 |
| employment | 64 | 70% (45/64) | 100% (64/64) | 98% (60/61) | 83% (10/12) | 98% (60/61) | 51 |

## По документам

| документ | вызовов | промпт, знаков | время, с | ошибки модели |
|---|---|---|---|---|
| 223_aerodinamika | 6 | 39529 | 22.2 | model_schema_invalid, model_schema_invalid, model_schema_invalid, model_schema_invalid |
| 223_ohrana | 4 | 25008 | 15.2 | - |
| 44_reklama_v4 | 4 | 26999 | 16.1 | - |
| fed_obuchenie_ot | 5 | 35343 | 18.7 | model_schema_invalid, model_schema_invalid |
| 44_ddd_usloviya | 4 | 16699 | 11.1 | - |
| 44_ventilyaciya_usloviya | 6 | 37461 | 19.9 | model_schema_invalid, model_schema_invalid, model_schema_invalid |
| employment | 4 | 16787 | 10.6 | - |
| services | 4 | 15140 | 12.2 | - |
| rostrud_td_bessrochnyj | 5 | 37377 | 19.6 | model_schema_invalid, model_schema_invalid |
| rostrud_td_mikropredpriyatie_pp858 | 4 | 46165 | 12.9 | - |
| rostrud_td_distancionnyj | 6 | 39077 | 21.3 | model_schema_invalid, model_schema_invalid, model_schema_invalid |

## Статус не совпал: 50

| документ | ключ | эталон | модуль | причина | пункты эталона | пункты модуля |
|---|---|---|---|---|---|---|
| 223_aerodinamika | parties | blank | unclear | model_error:model_schema_invalid | преамбула | , 2.2.4, 2.4.22, 3.4 |
| 223_aerodinamika | subject | present | unclear | model_error:model_schema_invalid | 1.1 | 1 |
| 223_aerodinamika | start_date | present | blank | - | 11.1, 1.3 | 1.3, 1.3 |
| 223_aerodinamika | obligations | present | unclear | model_error:model_schema_invalid | 2.4.5, 2.2.1 | 1.1, 2, 2.1.1 |
| 223_aerodinamika | liability | blank | unclear | model_error:model_schema_invalid | 2.4.17, 2.1.5 | 2.1.5, 2.3.1, 2.4.17, 2.4.3 |
| 223_aerodinamika | termination | present | unclear | model_error:model_schema_invalid | 7.4, 4.2 | 4.2, 7.2, 9 |
| 223_aerodinamika | jurisdiction | present | unclear | model_error:model_schema_invalid | 8.4, 8.1 | 8, 8.1, 8.4 |
| 223_ohrana | start_date | present | blank | - | 12.1, 1.3 | 1.3, 1.3 |
| 44_reklama_v4 | obligations | present | unclear (модель: present) | value_unsupported | 2.4.1, 2.2.1 | 1.1, 2, 2.1.2 |
| 44_reklama_v4 | liability | blank | present | - | 13.1 | 2.2.3, 2.4.6.5, 7.6, 10.3 |
| 44_reklama_v4 | termination | present | blank | - | 11.2, 11.3 | 2.2.2, 11.2, 11.3, 11.4 |
| 44_reklama_v4 | jurisdiction | present | blank | - | 10.5, 10.1 | 10, 10.1, 10.4, 10.5 |
| fed_obuchenie_ot | parties | blank | unclear | model_error:model_schema_invalid | преамбула | , 2.4, 5.5 |
| fed_obuchenie_ot | subject | present | unclear | model_error:model_schema_invalid | 1.1 | 3.1.13 |
| fed_obuchenie_ot | start_date | present | conflict | - | 1.5 | 1.5, 4.7 |
| fed_obuchenie_ot | obligations | present | unclear | model_error:model_schema_invalid | 3.1.2, 3.3.2 | 1.1, 2.4, 2.8, 3.1 |
| fed_obuchenie_ot | termination | present | blank | - | 10.2 | 10.1, 10.2 |
| 44_ddd_usloviya | parties | absent | present | - | - | - |
| 44_ddd_usloviya | payments | absent | present | - | - | , 4.1, 1.2, 4 |
| 44_ddd_usloviya | start_date | absent | present | - | - | 2.3, 4.2 |
| 44_ddd_usloviya | term | absent | blank | - | - | 2.13 |
| 44_ventilyaciya_usloviya | parties | absent | unclear | model_error:model_schema_invalid | - | 2.2.4, 2.4.11 |
| 44_ventilyaciya_usloviya | subject | present | unclear | model_error:model_schema_invalid | 1.1 | 1.1 |
| 44_ventilyaciya_usloviya | payments | absent | present | - | - | 2.2.1, 2.3.3 |
| 44_ventilyaciya_usloviya | start_date | absent | blank | - | - | 1.5 |
| 44_ventilyaciya_usloviya | term | absent | blank | - | - | 1.5 |
| 44_ventilyaciya_usloviya | obligations | present | unclear | model_error:model_schema_invalid | 2.4.4, 2.2.1 | 1.1, 1.2, 1.4, 1.7 |
| 44_ventilyaciya_usloviya | termination | absent | blank | - | - | 2.4.18 |
| employment | bonus | present | unclear (модель: conflict) | value_unsupported | 3.2 | 3.2 |
| services | term | present | unclear (модель: present) | value_unsupported | 3.1, 6.1 | 3.1, 6.1, 7.1 |
| services | termination | present | unclear (модель: present) | value_unsupported | 5.1, 5.2 | 5.1, 5.2 |
| services | jurisdiction | present | unclear (модель: present) | value_unsupported | 7.1 | 7.1 |
| rostrud_td_bessrochnyj | parties | blank | present | - | преамбула | - |
| rostrud_td_bessrochnyj | liability | absent | unclear | model_error:model_schema_invalid | - | - |
| rostrud_td_bessrochnyj | termination | present | unclear | model_error:model_schema_invalid | 5.2 | 5, 5.2, 5.3 |
| rostrud_td_bessrochnyj | jurisdiction | absent | unclear | model_error:model_schema_invalid | - | - |
| rostrud_td_bessrochnyj | local_acts | present | unclear | model_error:model_schema_invalid | 2.3, 3.3 | 1, 2.3, 3.1, 3.3 |
| rostrud_td_mikropredpriyatie_pp858 | subject | blank | present | - | 1, 11 | 1, 11 |
| rostrud_td_mikropredpriyatie_pp858 | term | blank | present | - | 6 | 6 |
| rostrud_td_mikropredpriyatie_pp858 | termination | present | unclear (модель: present) | value_unsupported | 12, 10 | 10, 34 |
| rostrud_td_mikropredpriyatie_pp858 | workplace | blank | present | - | 2 | 2, 3 |
| rostrud_td_mikropredpriyatie_pp858 | probation | blank | present | - | 7 | 7 |
| rostrud_td_mikropredpriyatie_pp858 | work_schedule | blank | present | - | 18, 19 | 18 |
| rostrud_td_distancionnyj | parties | blank | unclear | model_error:model_schema_invalid | преамбула | - |
| rostrud_td_distancionnyj | subject | present | unclear | model_error:model_schema_invalid | 1.2, 2.2.1 | 1, 1.1, 1.2, 1.3 |
| rostrud_td_distancionnyj | obligations | present | unclear | model_error:model_schema_invalid | 2.2.1, 3.2.2 | 1.10, 2, 2.1.3, 2.2 |
| rostrud_td_distancionnyj | liability | present | unclear (модель: present) | value_unsupported | 6.1, 6.3.2 | 1.9, 3.1.6, 6, 6.1 |
| rostrud_td_distancionnyj | termination | present | unclear (модель: present) | value_unsupported | 7.2, 7.3.1 | 1.9, 2.1.1, 7, 7.2 |
| rostrud_td_distancionnyj | job_title | blank | unclear | model_error:model_schema_invalid | 1.1 | , 1.1, 1.2, 1.3 |
| rostrud_td_distancionnyj | workplace | blank | unclear | model_error:model_schema_invalid | 1.4 | , 1.2, 1.3, 1.4 |
