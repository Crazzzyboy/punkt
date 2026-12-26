# Условия моделью: `aitunnel:qwen3.5-9b`, поиск `e5`

Создано `scripts/eval_fields.py --model`. Модуль `punkt_v2/fields.py` (structured output + SGR, проверка кодом). Эталон `data/eval/fields_types.json` (100 записей, 10 документов) написал ИИ, человек его не проверял. Версия промпта и схемы `fields-v2.2`. Время прогона 94.0 с, из них модель 0.1 с.

## Итог

| метрика | модель | правила |
|---|---|---|
| статус из четырёх (present/blank/absent/conflict) верен | 78% (78/100) | не различают |
| «есть / нет» верно (что видит пользователь; unclear = результат правил) | 98% (98/100) | 96% (96/100) |
| из условий «нет» показано «нет» | 60% (3/5) | 60% (3/5) |
| из «в шаблоне пропуск» статус blank | 86% (30/35) | 0 (не различают) |
| пункт верен (оба нашли, хотя бы один источник в эталонном пункте) | 95% (90/95) | 85% (79/93) |
| все пункты-источники модели в эталоне (строже, только ответы модели) | 54% (44/81) | - |
| значение совпало (present у обоих, эталон со значением) | 89% (39/44) | не сравнивается |
| потолок: эталонный пункт среди кандидатов | 97% (92/95) | - |
| ответ модели принят проверкой кодом | 84% (84/100) | - |
| ответа модели не было (сбой вызова) | 10% (10/100) | - |

Вызовов модели 30 (на договор 3–3, в среднем 3.0), токенов на входе 102975, на выходе 18977, стоимость 2.23 ₽ (цена 17/25 ₽ за 1 млн токенов вход/выход). Промпт на договор в среднем 22346 знаков.

Как читать. «Статус из четырёх» строгий: unclear всегда ошибка. «Есть / нет» сравним с базовой линией правил (`fields_eval_rules_types_dev.md`): там unclear правил считался «найдено», здесь unclear модуля показывает результат правил. Значение совпало: все числа эталона есть в значении модели и не меньше половины слов эталона (по первым 5 буквам). Потолок: нашёл ли поиск (e5 по описанию условия + фрагменты правил) эталонный пункт вообще.

## Матрица статусов (строки эталон, столбцы модуль)

| эталон | present | blank | absent | conflict | unclear |
|---|---|---|---|---|---|
| present (60) | 45 | 3 | 0 | 2 | 10 |
| blank (35) | 1 | 30 | 0 | 0 | 4 |
| absent (5) | 0 | 0 | 3 | 0 | 2 |
| conflict (0) | 0 | 0 | 0 | 0 | 0 |

Причины unclear: blank_without_gap 1, model_error:model_output_truncated 10, value_unsupported 5.

## По ключам

| ключ | записей | статус из 4 | есть/нет | пункт | значение | потолок | принято |
|---|---|---|---|---|---|---|---|
| parties | 10 | 90% (9/10) | 100% (10/10) | 90% (9/10) | 100% (3/3) | 90% (9/10) | 10 |
| subject | 10 | 90% (9/10) | 100% (10/10) | 100% (10/10) | 100% (4/4) | 100% (10/10) | 9 |
| price | 10 | 100% (10/10) | 100% (10/10) | 100% (10/10) | 100% (3/3) | 100% (10/10) | 10 |
| payments | 10 | 80% (8/10) | 100% (10/10) | 90% (9/10) | 100% (5/5) | 90% (9/10) | 9 |
| term | 4 | 75% (3/4) | 100% (4/4) | 100% (4/4) | 100% (1/1) | 100% (4/4) | 3 |
| deposit | 4 | 100% (4/4) | 100% (4/4) | 100% (1/1) | 100% (1/1) | 100% (1/1) | 4 |
| repairs | 4 | 100% (4/4) | 100% (4/4) | 100% (4/4) | 100% (4/4) | 100% (4/4) | 4 |
| rent_change | 4 | 100% (4/4) | 100% (4/4) | 100% (4/4) | 100% (4/4) | 100% (4/4) | 4 |
| termination | 10 | 40% (4/10) | 100% (10/10) | 100% (10/10) | 100% (4/4) | 100% (10/10) | 5 |
| jurisdiction | 7 | 71% (5/7) | 100% (7/7) | 100% (7/7) | 100% (4/4) | 100% (7/7) | 6 |
| deadline | 6 | 67% (4/6) | 100% (6/6) | 100% (6/6) | 100% (2/2) | 100% (6/6) | 4 |
| acceptance | 6 | 67% (4/6) | 100% (6/6) | 100% (6/6) | 100% (2/2) | 100% (6/6) | 4 |
| warranty | 6 | 50% (3/6) | 83% (5/6) | 100% (5/5) | 100% (1/1) | 100% (5/5) | 4 |
| liability | 6 | 83% (5/6) | 100% (6/6) | 50% (3/6) | 0% (0/4) | 83% (5/6) | 6 |
| materials | 3 | 67% (2/3) | 67% (2/3) | 100% (2/2) | 50% (1/2) | 100% (2/2) | 2 |

## По типам

| тип | записей | статус из 4 | есть/нет | пункт | значение | потолок | принято |
|---|---|---|---|---|---|---|---|
| lease | 40 | 85% (34/40) | 100% (40/40) | 100% (37/37) | 100% (21/21) | 100% (37/37) | 35 |
| supply | 30 | 73% (22/30) | 100% (30/30) | 90% (27/30) | 82% (9/11) | 97% (29/30) | 24 |
| works | 30 | 73% (22/30) | 93% (28/30) | 93% (26/28) | 75% (9/12) | 93% (26/28) | 25 |

## По документам

| документ | вызовов | промпт, знаков | время, с | ошибки модели |
|---|---|---|---|---|
| murmansk_arenda_zhilogo_2025 | 3 | 18789 | 0.2 | model_output_truncated |
| murmansk_arenda_nezhilogo_2024 | 3 | 23660 | 0.3 | - |
| belogorsk_kommercheskij_najm_2025 | 3 | 20768 | 0.3 | - |
| lease_risky_a | 3 | 12459 | 0.2 | - |
| 223_postavka_produktov | 3 | 36071 | 0.4 | model_output_truncated |
| fed_postavka_medizdeliy | 3 | 30632 | 0.5 | - |
| supply_risky_a | 3 | 11716 | 0.3 | - |
| 44_tek_remont_v4 | 3 | 28281 | 0.4 | - |
| fed_restavraciya | 3 | 28602 | 0.4 | model_output_truncated |
| works_risky_a | 3 | 12491 | 0.2 | - |

## Статус не совпал: 22

| документ | ключ | эталон | модуль | причина | пункты эталона | пункты модуля |
|---|---|---|---|---|---|---|
| murmansk_arenda_zhilogo_2025 | term | blank | unclear | model_error:model_output_truncated | 1.3 | 1.3, 2.1.1, 2.2.7, 2.2.8 |
| murmansk_arenda_zhilogo_2025 | termination | present | unclear | model_error:model_output_truncated | 6.3, 5.1 | 2.2.4, 2.2.9, 5, 5.1 |
| murmansk_arenda_zhilogo_2025 | jurisdiction | present | unclear | model_error:model_output_truncated | 7.1 | 4.4, 5.1, 7.1 |
| belogorsk_kommercheskij_najm_2025 | parties | blank | present | - | преамбула | , 8 |
| belogorsk_kommercheskij_najm_2025 | payments | present | unclear (модель: present) | value_unsupported | 3.1 | 2.2.5, 3.1, 3.5, 5.2.3 |
| lease_risky_a | termination | present | unclear (модель: present) | value_unsupported | 5.1, 5.2 | 5.2 |
| 223_postavka_produktov | deadline | blank | unclear | model_error:model_output_truncated | 2.1 | 1.3, 12.10.1, 2, 2.1 |
| 223_postavka_produktov | acceptance | blank | unclear | model_error:model_output_truncated | 5.2 | 4.1.10, 5.2, 5.6.4.3, 5.9 |
| 223_postavka_produktov | warranty | present | unclear | model_error:model_output_truncated | 7.5 | 5.6.4, 5.6.4.3, 5.7, 7.5 |
| 223_postavka_produktov | liability | present | blank | - | 4.2.2 | 9, 6, 7 |
| 223_postavka_produktov | termination | present | unclear (модель: present) | value_unsupported | 12.8 | 10.2, 12, 4.1.9, 5.6.4.3 |
| 223_postavka_produktov | jurisdiction | present | blank | - | 11.4 | 11, 11.1, 11.2, 11.3 |
| fed_postavka_medizdeliy | subject | blank | unclear (модель: blank) | blank_without_gap | 1.1 | 1, 2.5, 3.1.6, 3.1.7 |
| fed_postavka_medizdeliy | termination | present | unclear (модель: present) | value_unsupported | 12.3 | 12, 12.3, 12.4, 12.5 |
| 44_tek_remont_v4 | termination | present | unclear (модель: present) | value_unsupported | 12.2 | 10.2, 12, 12.2, 12.3 |
| fed_restavraciya | payments | present | blank | - | 2.4 | 2.4, 3.1.9, 4.1, 4.7 |
| fed_restavraciya | deadline | present | unclear | model_error:model_output_truncated | 1.3 | 1.3, 10.3, 11.4, 3.1.4 |
| fed_restavraciya | acceptance | present | unclear | model_error:model_output_truncated | 4.2, 4.3 | 2.4, 4.2, 4.3, 4.7 |
| fed_restavraciya | warranty | absent | unclear | model_error:model_output_truncated | - | 3.4.1, 4.4 |
| fed_restavraciya | materials | absent | unclear | model_error:model_output_truncated | - | 3.1.2 |
| works_risky_a | warranty | present | conflict | - | 6.1 | 6.1, 6.2 |
| works_risky_a | termination | present | conflict | - | 8.1 | 8.1, 2.1, 3.3 |
