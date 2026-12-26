# Условия моделью: `aitunnel:qwen3.5-9b`, поиск `e5`

Создано `scripts/eval_fields.py --model`. Модуль `punkt_v2/fields.py` (structured output + SGR, проверка кодом). Эталон `data/eval/fields_v2.json` (126 записей, 11 документов) написал ИИ, человек его не проверял. Версия промпта и схемы `fields-v2.2`. Время прогона 48.6 с, из них модель 0.2 с.

**Не измерено 8 из 134 записей: ответ не получен из-за сети или облака (model_failed).** В столбце «модель» их нет, это не ошибки модели.

## Итог

| метрика | модель | правила |
|---|---|---|
| статус из четырёх (present/blank/absent/conflict) верен | 77% (97/126) | не различают |
| «есть / нет» верно (что видит пользователь; unclear = результат правил) | 93% (117/126) | 93% (125/134) |
| из условий «нет» показано «нет» | 44% (7/16) | 53% (9/17) |
| из «в шаблоне пропуск» статус blank | 83% (35/42) | 0 (не различают) |
| пункт верен (оба нашли, хотя бы один источник в эталонном пункте) | 93% (102/110) | 88% (102/116) |
| все пункты-источники модели в эталоне (строже, только ответы модели) | 66% (68/103) | - |
| значение совпало (present у обоих, эталон со значением) | 76% (22/29) | не сравнивается |
| потолок: эталонный пункт среди кандидатов | 94% (103/110) | - |
| ответ модели принят проверкой кодом | 94% (119/126) | - |
| ответа модели не было (негодный ответ: обрезан или не по схеме) | 0% (0/126) | - |

Вызовов модели 44 (на договор 4–4, в среднем 4.0), токенов на входе 120101, на выходе 8336, стоимость 2.25 ₽ (цена 17/25 ₽ за 1 млн токенов вход/выход). Промпт на договор в среднем 25220 знаков.

Как читать. «Статус из четырёх» строгий: unclear всегда ошибка. «Есть / нет» сравним с базовой линией правил (столбец «правила», те же договоры и тот же код): там unclear правил считался «найдено», здесь unclear модуля показывает результат правил. Значение совпало: все числа эталона есть в значении модели и не меньше половины слов эталона (по первым 5 буквам). Потолок: нашёл ли поиск (e5 по описанию условия + фрагменты правил) эталонный пункт вообще.

## Матрица статусов (строки эталон, столбцы модуль)

| эталон | present | blank | absent | conflict | unclear |
|---|---|---|---|---|---|
| present (68) | 55 | 6 | 0 | 0 | 7 |
| blank (42) | 7 | 35 | 0 | 0 | 0 |
| absent (16) | 4 | 5 | 7 | 0 | 0 |
| conflict (0) | 0 | 0 | 0 | 0 | 0 |

Причины unclear: present_without_value 1, value_unsupported 6.

## По ключам

| ключ | записей | статус из 4 | есть/нет | пункт | значение | потолок | принято |
|---|---|---|---|---|---|---|---|
| parties | 11 | 64% (7/11) | 91% (10/11) | 89% (8/9) | - | 89% (8/9) | 11 |
| subject | 11 | 82% (9/11) | 100% (11/11) | 91% (10/11) | 83% (5/6) | 82% (9/11) | 11 |
| price | 7 | 100% (7/7) | 100% (7/7) | 100% (5/5) | 100% (1/1) | 100% (5/5) | 7 |
| payments | 11 | 82% (9/11) | 82% (9/11) | 100% (9/9) | 67% (2/3) | 100% (9/9) | 11 |
| start_date | 10 | 60% (6/10) | 80% (8/10) | 88% (7/8) | 75% (3/4) | 88% (7/8) | 10 |
| term | 10 | 70% (7/10) | 80% (8/10) | 100% (8/8) | 100% (1/1) | 100% (8/8) | 9 |
| obligations | 11 | 82% (9/11) | 100% (11/11) | 91% (10/11) | 100% (1/1) | 91% (10/11) | 9 |
| liability | 10 | 60% (6/10) | 90% (9/10) | 67% (6/9) | 0% (0/1) | 78% (7/9) | 9 |
| termination | 10 | 60% (6/10) | 90% (9/10) | 100% (8/8) | 0% (0/1) | 100% (8/8) | 9 |
| jurisdiction | 10 | 90% (9/10) | 100% (10/10) | 100% (7/7) | 100% (4/4) | 100% (7/7) | 10 |
| salary | 4 | 100% (4/4) | 100% (4/4) | 100% (4/4) | 0% (0/1) | 100% (4/4) | 4 |
| bonus | 4 | 75% (3/4) | 100% (4/4) | 100% (4/4) | 100% (1/1) | 100% (4/4) | 3 |
| job_title | 4 | 100% (4/4) | 100% (4/4) | 100% (4/4) | 100% (1/1) | 100% (4/4) | 4 |
| workplace | 4 | 75% (3/4) | 100% (4/4) | 100% (4/4) | 100% (1/1) | 100% (4/4) | 4 |
| probation | 3 | 100% (3/3) | 100% (3/3) | 100% (3/3) | 100% (1/1) | 100% (3/3) | 3 |
| work_schedule | 3 | 100% (3/3) | 100% (3/3) | 100% (3/3) | 50% (1/2) | 100% (3/3) | 3 |
| local_acts | 3 | 67% (2/3) | 100% (3/3) | 67% (2/3) | - | 100% (3/3) | 2 |

## По типам

| тип | записей | статус из 4 | есть/нет | пункт | значение | потолок | принято |
|---|---|---|---|---|---|---|---|
| services | 70 | 71% (50/70) | 89% (62/70) | 88% (49/56) | 76% (13/17) | 88% (49/56) | 67 |
| employment | 56 | 84% (47/56) | 98% (55/56) | 98% (53/54) | 75% (9/12) | 100% (54/54) | 52 |

## По документам

| документ | вызовов | промпт, знаков | время, с | ошибки модели |
|---|---|---|---|---|
| 223_aerodinamika | 4 | 24680 | 0.3 | - |
| 223_ohrana | 4 | 24968 | 0.3 | - |
| 44_reklama_v4 | 4 | 26959 | 0.3 | - |
| fed_obuchenie_ot | 4 | 26630 | 0.3 | - |
| 44_ddd_usloviya | 4 | 16659 | 0.2 | - |
| 44_ventilyaciya_usloviya | 4 | 24148 | 0.2 | - |
| employment | 4 | 16747 | 0.2 | - |
| services | 4 | 15100 | 0.2 | - |
| rostrud_td_bessrochnyj | 4 | 29596 | 0.3 | - |
| rostrud_td_mikropredpriyatie_pp858 | 4 | 46125 | 0.4 | model_failed, model_failed |
| rostrud_td_distancionnyj | 4 | 25813 | 0.3 | - |

## Статус не совпал: 29

| документ | ключ | эталон | модуль | причина | пункты эталона | пункты модуля |
|---|---|---|---|---|---|---|
| 223_aerodinamika | start_date | present | blank | - | 11.1, 1.3 | 1.3, 1.3 |
| 223_aerodinamika | liability | blank | present | - | 2.4.17, 2.1.5 | 6, 2.1.5 |
| 223_ohrana | parties | blank | present | - | преамбула | - |
| 223_ohrana | start_date | present | blank | - | 12.1, 1.3 | 1.3, 1.3 |
| 44_reklama_v4 | obligations | present | unclear (модель: present) | value_unsupported | 2.4.1, 2.2.1 | 1.1, 2, 2.1.2 |
| 44_reklama_v4 | liability | blank | present | - | 13.1 | 2.2.3, 2.4.6.5, 7.6, 10.3 |
| 44_reklama_v4 | termination | present | blank | - | 11.2, 11.3 | 2.2.2, 11.2, 11.3, 11.4 |
| 44_reklama_v4 | jurisdiction | present | blank | - | 10.5, 10.1 | 10, 10.1, 10.4, 10.5 |
| fed_obuchenie_ot | subject | present | blank | - | 1.1 | , , 1.1 |
| fed_obuchenie_ot | obligations | present | unclear (модель: present) | present_without_value | 3.1.2, 3.3.2 | 1.1, 2.4, 2.8, 3.1 |
| fed_obuchenie_ot | termination | present | blank | - | 10.2 | 10.1, 10.2 |
| 44_ddd_usloviya | parties | absent | present | - | - | - |
| 44_ddd_usloviya | payments | absent | present | - | - | , 4.1, 1.2, 4 |
| 44_ddd_usloviya | start_date | absent | present | - | - | 2.3, 4.2 |
| 44_ddd_usloviya | term | absent | blank | - | - | 2.13 |
| 44_ventilyaciya_usloviya | payments | absent | blank | - | - | 1, 1.5, 2, 2.2.1 |
| 44_ventilyaciya_usloviya | start_date | absent | blank | - | - | 1.5 |
| 44_ventilyaciya_usloviya | term | absent | blank | - | - | 1.5 |
| 44_ventilyaciya_usloviya | termination | absent | blank | - | - | 2.4.18 |
| employment | bonus | present | unclear (модель: conflict) | value_unsupported | 3.2 | 3.2 |
| services | term | present | unclear (модель: present) | value_unsupported | 3.1, 6.1 | 3.1, 6.1, 7.1 |
| rostrud_td_bessrochnyj | parties | blank | present | - | преамбула | - |
| rostrud_td_bessrochnyj | liability | absent | present | - | - | 6.3.11 |
| rostrud_td_bessrochnyj | local_acts | present | unclear (модель: present) | value_unsupported | 2.3, 3.3 | 1, 2.3, 3.1, 3.3 |
| rostrud_td_mikropredpriyatie_pp858 | parties | blank | present | - | преамбула | ,  |
| rostrud_td_mikropredpriyatie_pp858 | subject | blank | present | - | 1, 11 | 1, 11 |
| rostrud_td_mikropredpriyatie_pp858 | workplace | blank | present | - | 2 | 2, 3 |
| rostrud_td_distancionnyj | liability | present | unclear (модель: present) | value_unsupported | 6.1, 6.3.2 | 1.9, 3.1.6, 6, 6.1 |
| rostrud_td_distancionnyj | termination | present | unclear (модель: present) | value_unsupported | 7.2, 7.3.1 | 1.9, 2.1.1, 7, 7.2 |
