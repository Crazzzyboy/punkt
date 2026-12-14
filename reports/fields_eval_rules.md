# Базовая линия «условия»: правила без модели против эталона

Создано `scripts/eval_fields.py`. Эталон `data/eval/fields_v2.json` написал ИИ-исполнитель по тексту договоров, человек его не проверял (`checked_by_human: false`). Правила: `app.analysis.analyse_document(..., llm=None)`, профиль auto; разбор `app.parsing.parse_file` и нарезка `punkt_v2.segment.segment_parsed` (как в приложении без модели). Время прогона 72.1 с.

Документов 11, записей 134. Статус верен в 93% (125/134); из 117 условий, которые есть в договоре, найдено 99% (116/117); из 17 условий, которых нет, правильно «не найдено» в 53% (9/17); пункт совпал у 88% (102/116) из случаев, где условие нашли обе стороны.

Как читать: «статус верен» это совпадение «условие есть / нет» у эталона и у правил; эталонные `present`, `blank`, `conflict` считаются «есть». «Пункт верен» значит, что хотя бы один источник правил лежит в эталонном пункте (или в его родителе или потомке). Правила отдают найденное как фрагменты исходного текста, а не как значение, поэтому значения (суммы, сроки) здесь не сравниваются. Проверка пункта мягкая: у правил на ключ приходится до четырёх источников, засчитывается любой. Точность по источникам (сколько из них лишние) не считается. Условий «нет» в эталоне всего 17, из них 14 в двух неполных документах (`44_ddd_usloviya`, `44_ventilyaciya_usloviya`), поэтому долю «верно не найдено» читать осторожно.

## Профиль документа

| Документ | эталон | правила |
|---|---|---|
| 223_aerodinamika | services | services |
| 223_ohrana | services | services |
| 44_reklama_v4 | services | services |
| fed_obuchenie_ot | services | services |
| 44_ddd_usloviya | services | services |
| 44_ventilyaciya_usloviya | services | services |
| employment | employment | employment |
| services | services | services |
| rostrud_td_bessrochnyj | employment | employment |
| rostrud_td_mikropredpriyatie_pp858 | employment | employment |
| rostrud_td_distancionnyj | employment | employment |

### По ключам

| ключ | записей | статус верен | условие есть: найдено | условия нет: не найдено | пункт верен (оба нашли) |
|---|---|---|---|---|---|
| parties | 11 | 82% (9/11) | 100% (9/9) | 0% (0/2) | 89% (8/9) |
| subject | 11 | 91% (10/11) | 91% (10/11) | - | 70% (7/10) |
| price | 7 | 100% (7/7) | 100% (5/5) | 100% (2/2) | 80% (4/5) |
| payments | 11 | 82% (9/11) | 100% (9/9) | 0% (0/2) | 100% (9/9) |
| start_date | 11 | 82% (9/11) | 100% (9/9) | 0% (0/2) | 100% (9/9) |
| term | 11 | 82% (9/11) | 100% (9/9) | 0% (0/2) | 89% (8/9) |
| obligations | 11 | 100% (11/11) | 100% (11/11) | - | 73% (8/11) |
| liability | 11 | 100% (11/11) | 100% (10/10) | 100% (1/1) | 80% (8/10) |
| termination | 11 | 100% (11/11) | 100% (9/9) | 100% (2/2) | 100% (9/9) |
| jurisdiction | 11 | 100% (11/11) | 100% (7/7) | 100% (4/4) | 100% (7/7) |
| salary | 4 | 100% (4/4) | 100% (4/4) | - | 100% (4/4) |
| bonus | 4 | 100% (4/4) | 100% (4/4) | - | 100% (4/4) |
| job_title | 4 | 100% (4/4) | 100% (4/4) | - | 100% (4/4) |
| workplace | 4 | 100% (4/4) | 100% (4/4) | - | 100% (4/4) |
| probation | 4 | 100% (4/4) | 100% (4/4) | - | 100% (4/4) |
| work_schedule | 4 | 100% (4/4) | 100% (4/4) | - | 75% (3/4) |
| local_acts | 4 | 100% (4/4) | 100% (4/4) | - | 50% (2/4) |

### По типам

| тип | записей | статус верен | условие есть: найдено | условия нет: не найдено | пункт верен (оба нашли) |
|---|---|---|---|---|---|
| services | 70 | 87% (61/70) | 98% (55/56) | 43% (6/14) | 89% (49/55) |
| employment | 64 | 100% (64/64) | 100% (61/61) | 100% (3/3) | 87% (53/61) |

### По документам

| документ | записей | статус верен | условие есть: найдено | условия нет: не найдено | пункт верен (оба нашли) |
|---|---|---|---|---|---|
| 223_aerodinamika | 10 | 100% (10/10) | 100% (10/10) | - | 100% (10/10) |
| 223_ohrana | 10 | 100% (10/10) | 100% (10/10) | - | 100% (10/10) |
| 44_reklama_v4 | 10 | 100% (10/10) | 100% (10/10) | - | 60% (6/10) |
| fed_obuchenie_ot | 10 | 100% (10/10) | 100% (10/10) | - | 90% (9/10) |
| 44_ddd_usloviya | 10 | 50% (5/10) | 67% (2/3) | 43% (3/7) | 100% (2/2) |
| 44_ventilyaciya_usloviya | 10 | 60% (6/10) | 100% (3/3) | 43% (3/7) | 67% (2/3) |
| employment | 16 | 100% (16/16) | 100% (16/16) | - | 100% (16/16) |
| services | 10 | 100% (10/10) | 100% (10/10) | - | 100% (10/10) |
| rostrud_td_bessrochnyj | 16 | 100% (16/16) | 100% (14/14) | 100% (2/2) | 86% (12/14) |
| rostrud_td_mikropredpriyatie_pp858 | 16 | 100% (16/16) | 100% (15/15) | 100% (1/1) | 67% (10/15) |
| rostrud_td_distancionnyj | 16 | 100% (16/16) | 100% (16/16) | - | 94% (15/16) |

## Статусы правил против эталона

| статус эталона | found | missing | needs_attachment | unclear |
|---|---|---|---|---|
| present (71) | 65 | 1 | 3 | 2 |
| blank (46) | 38 | 0 | 0 | 8 |
| conflict (0) | 0 | 0 | 0 | 0 |
| absent (17) | 8 | 9 | 0 | 0 |

## Ложные находки (эталон: условия нет): 8

| документ | ключ | эталон | пункты эталона | правила | пункты правил |
|---|---|---|---|---|---|
| 44_ddd_usloviya | parties | absent | - | found | 2.16 |
| 44_ddd_usloviya | payments | absent | - | found | 1.2, 4.1 |
| 44_ddd_usloviya | start_date | absent | - | found | 2.3, 2.8, 4.2 |
| 44_ddd_usloviya | term | absent | - | found | 1.2, 2.13, 2.2, 3.2 |
| 44_ventilyaciya_usloviya | parties | absent | - | found | 2.2.4, 2.4.11 |
| 44_ventilyaciya_usloviya | payments | absent | - | found | 1.5, 2.2.1, 2.3.3 |
| 44_ventilyaciya_usloviya | start_date | absent | - | found | 1.3, 1.4, 1.5 |
| 44_ventilyaciya_usloviya | term | absent | - | found | 1.1, 2.1.3, 2.2.5, 2.3.3 |

## Пропуски (эталон: условие есть): 1

| документ | ключ | эталон | пункты эталона | правила | пункты правил |
|---|---|---|---|---|---|
| 44_ddd_usloviya | subject | present | 2.5 | missing | - |

## Найдено, но не тот пункт: 14

| документ | ключ | эталон | пункты эталона | правила | пункты правил |
|---|---|---|---|---|---|
| 44_reklama_v4 | parties | blank | преамбула | found | 2.4.7, 3, 3.4 |
| 44_reklama_v4 | price | blank | 3.1, 3.2 | unclear | 2.4.5 |
| 44_reklama_v4 | term | blank | 13.1, 4.2 | found | 2.2.2, 2.4.2, 2.4.6.1, 2.4.6.3 |
| 44_reklama_v4 | liability | blank | 13.1 | found | 2.2.3, 2.4.1, 2.4.6.5, 7.5 |
| fed_obuchenie_ot | subject | present | 1.1 | found | 3.1.13 |
| 44_ventilyaciya_usloviya | obligations | present | 2.4.4, 2.2.1 | found | 1.1, 1.2, 1.4, 1.7 |
| rostrud_td_bessrochnyj | subject | blank | 1.1 | found | 4.1 |
| rostrud_td_bessrochnyj | obligations | present | 6.3, 6.5 | found | 1.1, 3.3, 4.3, 5.2 |
| rostrud_td_mikropredpriyatie_pp858 | subject | blank | 1, 11 | found | 2, 29 |
| rostrud_td_mikropredpriyatie_pp858 | obligations | present | 11, 13 | found | 1, 10, 4, II |
| rostrud_td_mikropredpriyatie_pp858 | liability | present | 30 | found | 11, 12, IX |
| rostrud_td_mikropredpriyatie_pp858 | work_schedule | blank | 18, 19 | found | 10, 11, 13, 14в |
| rostrud_td_mikropredpriyatie_pp858 | local_acts | present | 11, 34 | found | 12, 3, I, X |
| rostrud_td_distancionnyj | local_acts | present | 2.2.3, 8.4 | needs_attachment | 1, 1.2, 2.1.8, 2.2.1 |

