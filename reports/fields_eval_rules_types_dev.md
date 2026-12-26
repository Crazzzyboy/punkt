# Базовая линия «условия»: правила без модели против эталона

Создано `scripts/eval_fields.py`. Эталон `data/eval/fields_types.json` написал ИИ по тексту договоров, человек его не проверял (`checked_by_human: false`). Правила: `app.analysis.analyse_document(..., llm=None)`, профиль auto; разбор `app.parsing.parse_file` и нарезка `punkt_v2.segment.segment_parsed` (как в приложении без модели). Время прогона 64.7 с.

Документов 12, записей 120. Статус верен в 97% (116/120); из 115 условий, которые есть в договоре, найдено 98% (113/115); из 5 условий, которых нет, правильно «не найдено» в 60% (3/5); пункт совпал у 81% (91/113) из случаев, где условие нашли обе стороны.

Как читать: «статус верен» это совпадение «условие есть / нет» у эталона и у правил; эталонные `present`, `blank`, `conflict` считаются «есть». «Пункт верен» значит, что хотя бы один источник правил лежит в эталонном пункте (или в его родителе или потомке). Правила отдают найденное как фрагменты исходного текста, а не как значение, поэтому значения (суммы, сроки) здесь не сравниваются. Проверка пункта мягкая: у правил на ключ приходится до четырёх источников, засчитывается любой. Точность по источникам (сколько из них лишние) не считается.

## Профиль документа

| Документ | эталон | правила |
|---|---|---|
| murmansk_arenda_zhilogo_2025 | lease | lease |
| murmansk_arenda_nezhilogo_2024 | lease | lease |
| belogorsk_kommercheskij_najm_2025 | lease | lease |
| lease_risky_a | lease | lease |
| 44_postavka_tovarov_v4 | supply | supply |
| 223_postavka_produktov | supply | supply |
| fed_postavka_medizdeliy | supply | supply |
| supply_risky_a | supply | supply |
| 44_tek_remont_v4 | works | works |
| 44_kap_remont_v2 | works | works |
| fed_restavraciya | works | works |
| works_risky_a | works | works |

### По ключам

| ключ | записей | статус верен | условие есть: найдено | условия нет: не найдено | пункт верен (оба нашли) |
|---|---|---|---|---|---|
| parties | 12 | 100% (12/12) | 100% (12/12) | - | 83% (10/12) |
| subject | 12 | 100% (12/12) | 100% (12/12) | - | 92% (11/12) |
| price | 12 | 100% (12/12) | 100% (12/12) | - | 58% (7/12) |
| payments | 12 | 100% (12/12) | 100% (12/12) | - | 83% (10/12) |
| term | 4 | 100% (4/4) | 100% (4/4) | - | 75% (3/4) |
| deposit | 4 | 100% (4/4) | 100% (1/1) | 100% (3/3) | 100% (1/1) |
| repairs | 4 | 100% (4/4) | 100% (4/4) | - | 100% (4/4) |
| rent_change | 4 | 100% (4/4) | 100% (4/4) | - | 100% (4/4) |
| termination | 12 | 92% (11/12) | 92% (11/12) | - | 91% (10/11) |
| jurisdiction | 8 | 100% (8/8) | 100% (8/8) | - | 88% (7/8) |
| deadline | 8 | 100% (8/8) | 100% (8/8) | - | 75% (6/8) |
| acceptance | 8 | 100% (8/8) | 100% (8/8) | - | 62% (5/8) |
| warranty | 8 | 88% (7/8) | 100% (7/7) | 0% (0/1) | 57% (4/7) |
| liability | 8 | 88% (7/8) | 88% (7/8) | - | 86% (6/7) |
| materials | 4 | 75% (3/4) | 100% (3/3) | 0% (0/1) | 100% (3/3) |

### По типам

| тип | записей | статус верен | условие есть: найдено | условия нет: не найдено | пункт верен (оба нашли) |
|---|---|---|---|---|---|
| lease | 40 | 100% (40/40) | 100% (37/37) | 100% (3/3) | 86% (32/37) |
| supply | 40 | 95% (38/40) | 95% (38/40) | - | 82% (31/38) |
| works | 40 | 95% (38/40) | 100% (38/38) | 0% (0/2) | 74% (28/38) |

### По документам

| документ | записей | статус верен | условие есть: найдено | условия нет: не найдено | пункт верен (оба нашли) |
|---|---|---|---|---|---|
| murmansk_arenda_zhilogo_2025 | 10 | 100% (10/10) | 100% (9/9) | 100% (1/1) | 100% (9/9) |
| murmansk_arenda_nezhilogo_2024 | 10 | 100% (10/10) | 100% (9/9) | 100% (1/1) | 89% (8/9) |
| belogorsk_kommercheskij_najm_2025 | 10 | 100% (10/10) | 100% (9/9) | 100% (1/1) | 78% (7/9) |
| lease_risky_a | 10 | 100% (10/10) | 100% (10/10) | - | 80% (8/10) |
| 44_postavka_tovarov_v4 | 10 | 100% (10/10) | 100% (10/10) | - | 60% (6/10) |
| 223_postavka_produktov | 10 | 100% (10/10) | 100% (10/10) | - | 100% (10/10) |
| fed_postavka_medizdeliy | 10 | 100% (10/10) | 100% (10/10) | - | 70% (7/10) |
| supply_risky_a | 10 | 80% (8/10) | 80% (8/10) | - | 100% (8/8) |
| 44_tek_remont_v4 | 10 | 100% (10/10) | 100% (10/10) | - | 60% (6/10) |
| 44_kap_remont_v2 | 10 | 100% (10/10) | 100% (10/10) | - | 60% (6/10) |
| fed_restavraciya | 10 | 80% (8/10) | 100% (8/8) | 0% (0/2) | 75% (6/8) |
| works_risky_a | 10 | 100% (10/10) | 100% (10/10) | - | 100% (10/10) |

## Статусы правил против эталона

| статус эталона | found | missing | unclear |
|---|---|---|---|
| present (66) | 64 | 2 | 0 |
| blank (49) | 40 | 0 | 9 |
| conflict (0) | 0 | 0 | 0 |
| absent (5) | 2 | 3 | 0 |

## Ложные находки (эталон: условия нет): 2

| документ | ключ | эталон | пункты эталона | правила | пункты правил |
|---|---|---|---|---|---|
| fed_restavraciya | warranty | absent | - | found | 3.4.1, 4.4 |
| fed_restavraciya | materials | absent | - | found | 3.1.2 |

## Пропуски (эталон: условие есть): 2

| документ | ключ | эталон | пункты эталона | правила | пункты правил |
|---|---|---|---|---|---|
| supply_risky_a | liability | present | 6.1 | missing | - |
| supply_risky_a | termination | present | 7.1 | missing | - |

## Найдено, но не тот пункт: 22

| документ | ключ | эталон | пункты эталона | правила | пункты правил |
|---|---|---|---|---|---|
| murmansk_arenda_nezhilogo_2024 | termination | present | 9.4, 7.1 | found | 3.1, 4.1, 5.1.2, 5.2.5 |
| belogorsk_kommercheskij_najm_2025 | price | blank | 3.1 | unclear | 2.2.6, 3.2, 3.3, 3.4 |
| belogorsk_kommercheskij_najm_2025 | jurisdiction | present | 7.2 | found | 4.4 |
| lease_risky_a | payments | present | 2.2 | found | 2.4, 3.1, 4.2 |
| lease_risky_a | term | present | 1.3 | found | 1.4, 3.2, 4.3, 5.1 |
| 44_postavka_tovarov_v4 | price | blank | 3.1 | unclear | 15, 2.4.5, 3.3 |
| 44_postavka_tovarov_v4 | deadline | blank | 4.2 | found | 1.1, 1.3, 2.3.3, 2.4.1 |
| 44_postavka_tovarov_v4 | acceptance | blank | 5.2 | found | 5.7, 6.1, 6.2, 6.3 |
| 44_postavka_tovarov_v4 | warranty | blank | 7.2.1 | found | 4.5, 5.6.7, 5.6.8, 7.2.7 |
| fed_postavka_medizdeliy | price | blank | 2.2 | unclear | 11.16, 11.17, 11.7, 3.1.11 |
| fed_postavka_medizdeliy | payments | blank | 9.5 | found | 3.1.12.3, 3.1.12.3б, 3.1.12.4, 9.2 |
| fed_postavka_medizdeliy | deadline | blank | 5.1 | found | 3.4.4 |
| 44_tek_remont_v4 | parties | blank | преамбула | found | 2.4.13, 3, 3.3 |
| 44_tek_remont_v4 | price | blank | 3.1 | unclear | 2.4.5 |
| 44_tek_remont_v4 | acceptance | blank | 4.6 | found | 4.9, 6.1, 6.2, 6.3 |
| 44_tek_remont_v4 | warranty | blank | 7.2 | found | 4.9, 5.3, 7.1, 7.6 |
| 44_kap_remont_v2 | parties | blank | преамбула | found | 2.4.13, 3, 3.3 |
| 44_kap_remont_v2 | price | blank | 3.1 | unclear | 2.4.5 |
| 44_kap_remont_v2 | acceptance | blank | 4.6 | found | 4.9, 6.1, 6.2, 6.3 |
| 44_kap_remont_v2 | warranty | blank | 7.2 | found | 4.9, 5.3, 7.1, 7.6 |
| fed_restavraciya | subject | present | 1.1 | found | 3.1, 3.1.8, 5.1, I |
| fed_restavraciya | liability | present | 6.7, 6.9 | found | 2.2, 3.1.10, 3.3.1, 5.3 |

