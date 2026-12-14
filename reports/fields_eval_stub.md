# Условия моделью: `stub`, поиск `e5`

Создано `scripts/eval_fields.py --model`. Модуль `punkt_v2/fields.py` (structured output + SGR, проверка кодом). Эталон `data/eval/fields_v2.json` (134 записи, 11 документов) написал ИИ-исполнитель, человек его не проверял. Версия промпта и схемы `fields-v2.1`. Время прогона 140.6 с, из них модель 0.0 с.

## Итог

| метрика | модель | правила |
|---|---|---|
| статус из четырёх (present/blank/absent/conflict) верен | 58% (78/134) | не различают |
| «есть / нет» верно (что видит пользователь; unclear = результат правил) | 87% (117/134) | 93% (125/134) |
| из условий «нет» показано «нет» | 0% (0/17) | 53% (9/17) |
| из «в шаблоне пропуск» статус blank | 28% (13/46) | 0 (не различают) |
| пункт верен (оба нашли, хотя бы один источник в эталонном пункте) | 31% (36/117) | 88% (102/116) |
| все пункты-источники модели в эталоне (строже, только ответы модели) | 31% (36/117) | - |
| значение совпало (present у обоих, эталон со значением) | 9% (3/33) | не сравнивается |
| потолок: эталонный пункт среди кандидатов | 93% (109/117) | - |
| ответ модели принят проверкой кодом | 100% (134/134) | - |

Вызовов модели 44 (на договор 4–4, в среднем 4.0), токенов на входе 0, на выходе 0. Промпт на договор в среднем 26460 знаков.

Как читать. «Статус из четырёх» строгий: unclear всегда ошибка. «Есть / нет» сравним с базовой линией правил (`fields_eval_rules.md`): там unclear правил считался «найдено», здесь unclear модуля показывает результат правил. Значение совпало: все числа эталона есть в значении модели и не меньше половины слов эталона (по первым 5 буквам). Потолок: нашёл ли поиск (e5 по описанию условия + фрагменты правил) эталонный пункт вообще.

## Матрица статусов (строки эталон, столбцы модуль)

| эталон | present | blank | absent | conflict | unclear |
|---|---|---|---|---|---|
| present (71) | 65 | 6 | 0 | 0 | 0 |
| blank (46) | 33 | 13 | 0 | 0 | 0 |
| absent (17) | 17 | 0 | 0 | 0 | 0 |
| conflict (0) | 0 | 0 | 0 | 0 | 0 |

Причины unclear: нет.

## По ключам

| ключ | записей | статус из 4 | есть/нет | пункт | значение | потолок | принято |
|---|---|---|---|---|---|---|---|
| parties | 11 | 45% (5/11) | 82% (9/11) | 78% (7/9) | - | 89% (8/9) | 11 |
| subject | 11 | 82% (9/11) | 100% (11/11) | 64% (7/11) | 14% (1/7) | 82% (9/11) | 11 |
| price | 7 | 14% (1/7) | 71% (5/7) | 0% (0/5) | 0% (0/1) | 100% (5/5) | 7 |
| payments | 11 | 27% (3/11) | 82% (9/11) | 22% (2/9) | 0% (0/3) | 100% (9/9) | 11 |
| start_date | 11 | 55% (6/11) | 82% (9/11) | 56% (5/9) | 25% (1/4) | 89% (8/9) | 11 |
| term | 11 | 45% (5/11) | 82% (9/11) | 56% (5/9) | 0% (0/2) | 100% (9/9) | 11 |
| obligations | 11 | 100% (11/11) | 100% (11/11) | 0% (0/11) | 0% (0/1) | 91% (10/11) | 11 |
| liability | 11 | 73% (8/11) | 91% (10/11) | 20% (2/10) | 0% (0/1) | 80% (8/10) | 11 |
| termination | 11 | 55% (6/11) | 82% (9/11) | 11% (1/9) | 0% (0/1) | 100% (9/9) | 11 |
| jurisdiction | 11 | 64% (7/11) | 64% (7/11) | 29% (2/7) | 0% (0/5) | 100% (7/7) | 11 |
| salary | 4 | 25% (1/4) | 100% (4/4) | 25% (1/4) | 0% (0/1) | 100% (4/4) | 4 |
| bonus | 4 | 75% (3/4) | 100% (4/4) | 25% (1/4) | 0% (0/2) | 100% (4/4) | 4 |
| job_title | 4 | 75% (3/4) | 100% (4/4) | 25% (1/4) | 100% (1/1) | 100% (4/4) | 4 |
| workplace | 4 | 50% (2/4) | 100% (4/4) | 25% (1/4) | 0% (0/1) | 100% (4/4) | 4 |
| probation | 4 | 75% (3/4) | 100% (4/4) | 0% (0/4) | 0% (0/1) | 100% (4/4) | 4 |
| work_schedule | 4 | 50% (2/4) | 100% (4/4) | 25% (1/4) | 0% (0/2) | 100% (4/4) | 4 |
| local_acts | 4 | 75% (3/4) | 100% (4/4) | 0% (0/4) | - | 75% (3/4) | 4 |

## По типам

| тип | записей | статус из 4 | есть/нет | пункт | значение | потолок | принято |
|---|---|---|---|---|---|---|---|
| services | 70 | 54% (38/70) | 80% (56/70) | 36% (20/56) | 5% (1/20) | 88% (49/56) | 70 |
| employment | 64 | 62% (40/64) | 95% (61/64) | 26% (16/61) | 15% (2/13) | 98% (60/61) | 64 |

## По документам

| документ | вызовов | промпт, знаков | время, с | ошибки модели |
|---|---|---|---|---|
| 223_aerodinamika | 4 | 25727 | 3.8 | - |
| 223_ohrana | 4 | 25718 | 0.6 | - |
| 44_reklama_v4 | 4 | 27761 | 2.2 | - |
| fed_obuchenie_ot | 4 | 28598 | 0.5 | - |
| 44_ddd_usloviya | 4 | 17974 | 1.2 | - |
| 44_ventilyaciya_usloviya | 4 | 24875 | 2.1 | - |
| employment | 4 | 18199 | 2.2 | - |
| services | 4 | 16265 | 0.4 | - |
| rostrud_td_bessrochnyj | 4 | 30615 | 0.8 | - |
| rostrud_td_mikropredpriyatie_pp858 | 4 | 47205 | 0.8 | - |
| rostrud_td_distancionnyj | 4 | 28132 | 0.7 | - |

## Статус не совпал: 56

| документ | ключ | эталон | модуль | причина | пункты эталона | пункты модуля |
|---|---|---|---|---|---|---|
| 223_aerodinamika | price | blank | present | - | 3.1 | 2.3.5 |
| 223_aerodinamika | payments | blank | present | - | 3.7 | 2.2.1 |
| 223_aerodinamika | start_date | present | blank | - | 11.1, 1.3 | 1.3 |
| 223_aerodinamika | term | blank | present | - | 1.3, 11.1 | 1.2 |
| 223_aerodinamika | liability | blank | present | - | 2.4.17, 2.1.5 | 2.1.5 |
| 223_aerodinamika | termination | present | blank | - | 7.4, 4.2 | - |
| 223_ohrana | price | blank | present | - | 3.1 | 2.3.5 |
| 223_ohrana | payments | blank | present | - | 3.7, 3.6 | 3 |
| 223_ohrana | start_date | present | blank | - | 12.1, 1.3 | 1.3 |
| 223_ohrana | termination | present | blank | - | 8.4, 4.2 | - |
| 44_reklama_v4 | price | blank | present | - | 3.1, 3.2 | 2.4.5 |
| 44_reklama_v4 | payments | blank | present | - | 3.7 | 2.4.6.4 |
| 44_reklama_v4 | term | blank | present | - | 13.1, 4.2 | 2.2.2 |
| 44_reklama_v4 | liability | blank | present | - | 13.1 | 2.2.3 |
| fed_obuchenie_ot | parties | blank | present | - | преамбула | - |
| fed_obuchenie_ot | price | blank | present | - | 2.2, 2.3 | 2.1 |
| fed_obuchenie_ot | payments | blank | present | - | 2.6, 2.7 | 2 |
| fed_obuchenie_ot | term | blank | present | - | 1.5, 10.1 | 1.5 |
| 44_ddd_usloviya | parties | absent | present | - | - | - |
| 44_ddd_usloviya | price | absent | present | - | - | - |
| 44_ddd_usloviya | payments | absent | present | - | - | - |
| 44_ddd_usloviya | start_date | absent | present | - | - | - |
| 44_ddd_usloviya | term | absent | present | - | - | - |
| 44_ddd_usloviya | termination | absent | present | - | - | - |
| 44_ddd_usloviya | jurisdiction | absent | present | - | - | - |
| 44_ventilyaciya_usloviya | parties | absent | present | - | - | 2.1.1 |
| 44_ventilyaciya_usloviya | price | absent | present | - | - | - |
| 44_ventilyaciya_usloviya | payments | absent | present | - | - | 1 |
| 44_ventilyaciya_usloviya | start_date | absent | present | - | - | 1 |
| 44_ventilyaciya_usloviya | term | absent | present | - | - | - |
| 44_ventilyaciya_usloviya | termination | absent | present | - | - | - |
| 44_ventilyaciya_usloviya | jurisdiction | absent | present | - | - | - |
| rostrud_td_bessrochnyj | parties | blank | present | - | преамбула | - |
| rostrud_td_bessrochnyj | subject | blank | present | - | 1.1 | 1.1 |
| rostrud_td_bessrochnyj | payments | blank | present | - | 3.2 | 2.6 |
| rostrud_td_bessrochnyj | term | blank | present | - | 1.7 | 1.7 |
| rostrud_td_bessrochnyj | liability | absent | present | - | - | 5 |
| rostrud_td_bessrochnyj | jurisdiction | absent | present | - | - | 1 |
| rostrud_td_bessrochnyj | salary | blank | present | - | 3.1 | 2.6 |
| rostrud_td_bessrochnyj | job_title | blank | present | - | 1.1 | - |
| rostrud_td_bessrochnyj | probation | blank | present | - | 4.2 | 2.2 |
| rostrud_td_bessrochnyj | work_schedule | blank | present | - | 2.1, 2.3 | 2 |
| rostrud_td_mikropredpriyatie_pp858 | parties | blank | present | - | преамбула | - |
| rostrud_td_mikropredpriyatie_pp858 | subject | blank | present | - | 1, 11 | 1 |
| rostrud_td_mikropredpriyatie_pp858 | payments | blank | present | - | 17, 16 | 11 |
| rostrud_td_mikropredpriyatie_pp858 | termination | present | blank | - | 12, 10 | - |
| rostrud_td_mikropredpriyatie_pp858 | jurisdiction | absent | present | - | - | III |
| rostrud_td_mikropredpriyatie_pp858 | salary | blank | present | - | 14 | IV |
| rostrud_td_mikropredpriyatie_pp858 | workplace | blank | present | - | 2 | 1 |
| rostrud_td_mikropredpriyatie_pp858 | work_schedule | blank | present | - | 18, 19 | 10 |
| rostrud_td_mikropredpriyatie_pp858 | local_acts | present | blank | - | 11, 34 | - |
| rostrud_td_distancionnyj | parties | blank | present | - | преамбула | - |
| rostrud_td_distancionnyj | start_date | blank | present | - | 1.7 | - |
| rostrud_td_distancionnyj | salary | blank | present | - | 5.2 | 5.1 |
| rostrud_td_distancionnyj | bonus | blank | present | - | 5.3 | 3 |
| rostrud_td_distancionnyj | workplace | blank | present | - | 1.4 | - |
