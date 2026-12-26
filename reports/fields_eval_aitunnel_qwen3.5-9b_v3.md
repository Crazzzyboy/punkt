# Условия моделью: `aitunnel:qwen3.5-9b`, поиск `e5`

Создано `scripts/eval_fields.py --model`. Модуль `punkt_v2/fields.py` (structured output + SGR, проверка кодом). Эталон `data/eval/fields_v2.json` (134 записей, 11 документов) написал ИИ, человек его не проверял. Версия промпта и схемы `fields-v2.2`. Время прогона 25.1 с, из них модель 0.6 с.

## Итог

| метрика | модель | правила |
|---|---|---|
| статус из четырёх (present/blank/absent/conflict) верен | 75% (101/134) | не различают |
| «есть / нет» верно (что видит пользователь; unclear = результат правил) | 93% (125/134) | 93% (125/134) |
| из условий «нет» показано «нет» | 47% (8/17) | 53% (9/17) |
| из «в шаблоне пропуск» статус blank | 78% (36/46) | 0 (не различают) |
| пункт верен (оба нашли, хотя бы один источник в эталонном пункте) | 91% (106/117) | 88% (102/116) |
| все пункты-источники модели в эталоне (строже, только ответы модели) | 61% (67/109) | - |
| значение совпало (present у обоих, эталон со значением) | 81% (22/27) | не сравнивается |
| потолок: эталонный пункт среди кандидатов | 93% (109/117) | - |
| ответ модели принят проверкой кодом | 94% (126/134) | - |
| ответа модели не было (негодный ответ: обрезан или не по схеме) | 0% (0/134) | - |

Вызовов модели 44 (на договор 4–4, в среднем 4.0), токенов на входе 129264, на выходе 8698, стоимость 2.98 ₽ (цена 21/31 ₽ за 1 млн токенов вход/выход). Промпт на договор в среднем 25220 знаков.

Как читать. «Статус из четырёх» строгий: unclear всегда ошибка. «Есть / нет» сравним с базовой линией правил (столбец «правила», те же договоры и тот же код): там unclear правил считался «найдено», здесь unclear модуля показывает результат правил. Значение совпало: все числа эталона есть в значении модели и не меньше половины слов эталона (по первым 5 буквам). Потолок: нашёл ли поиск (e5 по описанию условия + фрагменты правил) эталонный пункт вообще.

## Матрица статусов (строки эталон, столбцы модуль)

| эталон | present | blank | absent | conflict | unclear |
|---|---|---|---|---|---|
| present (71) | 57 | 7 | 0 | 0 | 7 |
| blank (46) | 9 | 36 | 0 | 0 | 1 |
| absent (17) | 5 | 4 | 8 | 0 | 0 |
| conflict (0) | 0 | 0 | 0 | 0 | 0 |

Причины unclear: present_without_value 1, value_unsupported 7.

## По ключам

| ключ | записей | статус из 4 | есть/нет | пункт | значение | потолок | принято |
|---|---|---|---|---|---|---|---|
| parties | 11 | 64% (7/11) | 82% (9/11) | 89% (8/9) | - | 89% (8/9) | 11 |
| subject | 11 | 82% (9/11) | 100% (11/11) | 91% (10/11) | 83% (5/6) | 82% (9/11) | 11 |
| price | 7 | 100% (7/7) | 100% (7/7) | 100% (5/5) | 100% (1/1) | 100% (5/5) | 7 |
| payments | 11 | 73% (8/11) | 82% (9/11) | 100% (9/9) | 67% (2/3) | 100% (9/9) | 10 |
| start_date | 11 | 64% (7/11) | 82% (9/11) | 89% (8/9) | 75% (3/4) | 89% (8/9) | 11 |
| term | 11 | 73% (8/11) | 91% (10/11) | 100% (9/9) | 100% (1/1) | 100% (9/9) | 10 |
| obligations | 11 | 100% (11/11) | 100% (11/11) | 73% (8/11) | 100% (1/1) | 91% (10/11) | 11 |
| liability | 11 | 55% (6/11) | 91% (10/11) | 60% (6/10) | - | 80% (8/10) | 9 |
| termination | 11 | 55% (6/11) | 91% (10/11) | 100% (9/9) | 0% (0/1) | 100% (9/9) | 9 |
| jurisdiction | 11 | 82% (9/11) | 100% (11/11) | 100% (7/7) | 100% (3/3) | 100% (7/7) | 11 |
| salary | 4 | 100% (4/4) | 100% (4/4) | 100% (4/4) | 0% (0/1) | 100% (4/4) | 4 |
| bonus | 4 | 75% (3/4) | 100% (4/4) | 100% (4/4) | 100% (1/1) | 100% (4/4) | 3 |
| job_title | 4 | 100% (4/4) | 100% (4/4) | 100% (4/4) | 100% (1/1) | 100% (4/4) | 4 |
| workplace | 4 | 75% (3/4) | 100% (4/4) | 100% (4/4) | 100% (1/1) | 100% (4/4) | 4 |
| probation | 4 | 75% (3/4) | 100% (4/4) | 100% (4/4) | 100% (1/1) | 100% (4/4) | 4 |
| work_schedule | 4 | 75% (3/4) | 100% (4/4) | 100% (4/4) | 100% (2/2) | 100% (4/4) | 4 |
| local_acts | 4 | 75% (3/4) | 100% (4/4) | 75% (3/4) | - | 75% (3/4) | 3 |

## По типам

| тип | записей | статус из 4 | есть/нет | пункт | значение | потолок | принято |
|---|---|---|---|---|---|---|---|
| services | 70 | 70% (49/70) | 89% (62/70) | 82% (46/56) | 80% (12/15) | 88% (49/56) | 67 |
| employment | 64 | 81% (52/64) | 98% (63/64) | 98% (60/61) | 83% (10/12) | 98% (60/61) | 59 |

## По документам

| документ | вызовов | промпт, знаков | время, с | ошибки модели |
|---|---|---|---|---|
| 223_aerodinamika | 4 | 24680 | 1.2 | - |
| 223_ohrana | 4 | 24968 | 1.1 | - |
| 44_reklama_v4 | 4 | 26959 | 1.4 | - |
| fed_obuchenie_ot | 4 | 26630 | 1.3 | - |
| 44_ddd_usloviya | 4 | 16659 | 0.9 | - |
| 44_ventilyaciya_usloviya | 4 | 24148 | 0.9 | - |
| employment | 4 | 16747 | 1.6 | - |
| services | 4 | 15100 | 1.0 | - |
| rostrud_td_bessrochnyj | 4 | 29596 | 1.5 | - |
| rostrud_td_mikropredpriyatie_pp858 | 4 | 46125 | 1.3 | - |
| rostrud_td_distancionnyj | 4 | 25813 | 1.2 | - |

## Статус не совпал: 33

| документ | ключ | эталон | модуль | причина | пункты эталона | пункты модуля |
|---|---|---|---|---|---|---|
| 223_aerodinamika | start_date | present | blank | - | 11.1, 1.3 | 1.3, 1.3 |
| 223_aerodinamika | liability | blank | present | - | 2.4.17, 2.1.5 | 6 |
| 223_aerodinamika | jurisdiction | present | blank | - | 8.4, 8.1 | 8, 8.1, 8.2, 8.3, 8.4 |
| 223_ohrana | parties | blank | present | - | преамбула | - |
| 223_ohrana | payments | blank | unclear (модель: conflict) | present_without_value | 3.7, 3.6 | 3.6, 3.7 |
| 223_ohrana | start_date | present | blank | - | 12.1, 1.3 | 1.3, 1.3 |
| 44_reklama_v4 | liability | blank | present | - | 13.1 | 2.2.3, 2.4.6.5, 7.6, 10.3 |
| 44_reklama_v4 | termination | present | blank | - | 11.2, 11.3 | 2.2.2, 11.2, 11.3, 11.4 |
| 44_reklama_v4 | jurisdiction | present | blank | - | 10.5, 10.1 | 10, 10.1, 10.4, 10.5 |
| fed_obuchenie_ot | subject | present | blank | - | 1.1 | , , 1.1 |
| fed_obuchenie_ot | termination | present | blank | - | 10.2 | 10.1, 10.2 |
| 44_ddd_usloviya | parties | absent | present | - | - | - |
| 44_ddd_usloviya | payments | absent | present | - | - | , 4.1, 1.2, 4 |
| 44_ddd_usloviya | start_date | absent | present | - | - | 2.3, 4.2 |
| 44_ventilyaciya_usloviya | parties | absent | present | - | - | 2.1.1, 2.2.4, 2.3.2, 2.4 |
| 44_ventilyaciya_usloviya | payments | absent | blank | - | - | 1, 1.5, 2, 2.2.1 |
| 44_ventilyaciya_usloviya | start_date | absent | blank | - | - | 1.5 |
| 44_ventilyaciya_usloviya | term | absent | blank | - | - | 1.5 |
| 44_ventilyaciya_usloviya | termination | absent | blank | - | - | 2.4.18 |
| employment | bonus | present | unclear (модель: conflict) | value_unsupported | 3.2 | 3.2 |
| services | term | present | unclear (модель: present) | value_unsupported | 3.1, 6.1 | 3.1, 6.1, 7.1 |
| services | liability | present | unclear (модель: present) | value_unsupported | 4.1, 4.2 | 4.1, 4.2 |
| rostrud_td_bessrochnyj | parties | blank | present | - | преамбула | - |
| rostrud_td_bessrochnyj | liability | absent | present | - | - | 6.3.11 |
| rostrud_td_bessrochnyj | local_acts | present | unclear (модель: present) | value_unsupported | 2.3, 3.3 | 1, 2.3, 3.1, 3.3 |
| rostrud_td_mikropredpriyatie_pp858 | subject | blank | present | - | 1, 11 | 1, 11 |
| rostrud_td_mikropredpriyatie_pp858 | term | blank | present | - | 6 | 6 |
| rostrud_td_mikropredpriyatie_pp858 | termination | present | unclear (модель: present) | value_unsupported | 12, 10 | 10, 34 |
| rostrud_td_mikropredpriyatie_pp858 | workplace | blank | present | - | 2 | 2, 3 |
| rostrud_td_mikropredpriyatie_pp858 | probation | blank | present | - | 7 | 7 |
| rostrud_td_mikropredpriyatie_pp858 | work_schedule | blank | present | - | 18, 19 | 18 |
| rostrud_td_distancionnyj | liability | present | unclear (модель: present) | value_unsupported | 6.1, 6.3.2 | 1.9, 3.1.6, 6, 6.1 |
| rostrud_td_distancionnyj | termination | present | unclear (модель: present) | value_unsupported | 7.2, 7.3.1 | 1.9, 2.1.1, 7, 7.2 |
