# Прогон открытых договоров через разбор v2 (Windows, без модели)

Дата: 2026-12-08. Сервер: v2 2.0.0.dev0, режим rules, Python 3.12.10. Скрипт: `scripts/smoke_v2_documents.py`, данные прогона вне репозитория. Время прогона: 14.4 мин.

## Итог

- Всего случаев: 106 (файлы, PDF из zip и txt-двойники). Отклонено при загрузке: 3 (из них 415 «формат не поддерживается»: 3). Ошибка разбора: 11. Не уложились во время: 0.
- Разобралось (статус partial, фрагменты есть): 92, из них договоров: 89.
- С предупреждением «часть исходника не прочитана»: 28 из 92; с предупреждением о потере автонумерации Word: 41.
- Фрагментов всего 20008, без номера пункта 2193 (11%); только по договорам: 2190 из 19910 (11%).
- Вопрос задан по 92 документам; в ответе цитата с номером пункта у 92.
- Доля текста исходника в фрагментах (по знакам без пробелов), договоры: минимум 1.0, медиана 1.0.
- Время чтения (`jobs.read`): медиана 6.0 с, максимум 9.1 с, всего 514 с; прогон всего 14.4 мин.
- Фрагменты договоров без номера, перед которыми в файле уже был пронумерованный: 1878 из 2190; без номера остались бы 312 (начало документа).
- Текст сносок и колонтитулов, не вошедший в фрагменты: 67406 знаков в 11 DOCX.
- Первая цитата ответа говорит об оплате или зарплате у 22 из 92, хотя бы одна цитата у 69.

## Группы проблем по причине

| Причина | Случаев | Файлы |
|---|---|---|
| первая цитата ответа не про оплату или зарплату (поиск без модели) | 67 | services.docx, services.pdf, services.txt, 223_aerodinamika.docx, 223_ddd.doc, 223_ddd.txt (txt) и ещё 61 |
| автонумерация Word не восстановлена | 41 | rostrud_td_distancionnyj.docx, rostrud_td_distancionnyj.rtf, rostrud_td_mikropredpriyatie_pp858.docx, rostrud_td_mikropredpriyatie_pp858.rtf, 223_aerodinamika.docx, 223_ddd.doc и ещё 35 |
| часть исходника не прочитана: alternate_docx_content | 27 | 44_gotovye_blyuda_v1.odt, 44_gotovye_blyuda_v2.odt, 44_gotovye_blyuda_v3.odt, 44_gotovye_blyuda_v4.odt, 44_kap_remont_v1.odt, 44_kap_remont_v2.odt и ещё 21 |
| часть исходника не прочитана: unsupported_docx_content | 27 | 44_gotovye_blyuda_v1.odt, 44_gotovye_blyuda_v2.odt, 44_gotovye_blyuda_v3.odt, 44_gotovye_blyuda_v4.odt, 44_kap_remont_v1.odt, 44_kap_remont_v2.odt и ещё 21 |
| нужен OCR (PDF без текстового слоя) | 10 | pp858_2016_publication_pravo_gov_ru.pdf, Типовой контракт (Приложение № 1 к приказу МЧС России от 12 октября 2020 г. № 756).pdf, Информационная карта (Приложение № 2 к приказу МЧС России от 12 октября 2020 г. № 756).pdf, Приказ МЧС России от 12.10.2020 № 756.pdf, Типовой контракт (Приложение № 5 к приказу МЧС России от 12 октября 2020 г. № 756).pdf, Информационная карта (Приложение № 6 к приказу МЧС России от 12 октября 2020 г. № 756).pdf и ещё 4 |
| в фрагментах больше 110% текста исходника (дубли) | 7 | 223_ohrana.docx, 223_to_medizdeliy.docx, 223_to_sps.docx, 223_ventilyaciya.docx, fed_obuchenie_ot.docx, fed_postavka_tsr.docx и ещё 1 |
| формат не принимает v2 (415) | 3 | fed_montazh_pb.zip, fed_postavka_ptp.zip, fed_to_pb.zip |
| ошибка разбора: ocr_unavailable | 1 | fed_niokr.doc |
| часть исходника не прочитана: headers_footnotes_excluded | 1 | fed_postavka_medizdeliy.rtf |

## Таблица по файлам

Столбцы: формат; статус (rej = отклонён при загрузке, err = ошибка разбора); чтение и весь прогон по трассам `jobs.read` и `jobs.run`; фрагменты всего / с номером пункта; «внутр.» = фрагменты, где номер пункта стоит внутри текста, а в поле пункта пусто; доля текста исходника в фрагментах; «неполно» = коды `source_limitations`; тип договора, найденный разбором; условия найдено/всего; замечания; цитата с номером пункта в ответе на вопрос.

| Файл | Фмт | Статус | Чтение, с | Прогон, с | Фрагм. | С № | Внутр. | Текст | Неполно | Тип | Условия | Замеч. | Цитата с № |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| employment.docx | docx | partial | 0.7 | 0.8 | 17 | 15 | 0 | 1.0 | – | employment | 14/16 | 5 | да |
| employment.pdf | pdf | partial | 0.9 | 1.0 | 17 | 15 | 0 | 1.0 | – | employment | 14/16 | 5 | да |
| employment.txt | txt | partial | 0.5 | 0.5 | 16 | 15 | 0 | 1.0 | – | employment | 14/16 | 5 | да |
| services.docx | docx | partial | 0.6 | 0.7 | 14 | 12 | 0 | 1.0 | – | services | 10/10 | 3 | да |
| services.pdf | pdf | partial | 0.5 | 0.6 | 14 | 12 | 0 | 1.0 | – | services | 10/10 | 3 | да |
| services.txt | txt | partial | 0.6 | 0.7 | 13 | 12 | 0 | 1.0 | – | services | 10/10 | 3 | да |
| pp858_2016_publication_pravo_gov_ru.pdf | pdf | err ocr_unavailable | 0.6 | 0.7 | 0 | 0 | 0 | – | – | auto | – | 0 | – |
| rostrud_td_bessrochnyj.docx | docx | partial | 2.6 | 2.8 | 94 | 90 | 0 | 1.0 | – | employment | 12/16 | 1 | да |
| rostrud_td_bessrochnyj.rtf | rtf | partial | 2.6 | 2.8 | 94 | 90 | 0 | – | – | employment | 12/16 | 1 | да |
| rostrud_td_bessrochnyj.txt (txt-двойник) | txt | partial | 2.2 | 2.3 | 63 | 62 | 0 | 1.0 | – | employment | 12/16 | 1 | да |
| rostrud_td_distancionnyj.docx | docx | partial | 3.5 | 3.7 | 114 | 110 | 0 | 1.0 | – | employment | 13/16 | 4 | да |
| rostrud_td_distancionnyj.rtf | rtf | partial | 2.5 | 2.6 | 114 | 110 | 0 | – | – | employment | 13/16 | 4 | да |
| rostrud_td_distancionnyj.txt (txt-двойник) | txt | partial | 2.3 | 2.4 | 101 | 97 | 0 | 1.0 | – | employment | 13/16 | 4 | да |
| rostrud_td_mikropredpriyatie_pp858.docx | docx | partial | 4.1 | 4.3 | 133 | 128 | 0 | 1.0 | – | employment | 13/16 | 0 | да |
| rostrud_td_mikropredpriyatie_pp858.rtf | rtf | partial | 4.3 | 4.4 | 133 | 128 | 0 | – | – | employment | 13/16 | 0 | да |
| rostrud_td_mikropredpriyatie_pp858.txt (txt-двойник) | txt | partial | 2.9 | 3.1 | 64 | 61 | 0 | 1.0 | – | employment | 13/16 | 0 | да |
| 223_aerodinamika.docx | docx | partial | 4.3 | 4.5 | 195 | 185 | 0 | 1.099 | – | services | 9/10 | 1 | да |
| 223_ddd.doc | doc | partial | 4.2 | 4.4 | 179 | 167 | 0 | – | – | services | 9/10 | 2 | да |
| 223_ddd.txt (txt-двойник) | txt | partial | 3.8 | 4.0 | 138 | 133 | 0 | 1.0 | – | services | 9/10 | 3 | да |
| 223_ohrana.docx | docx | partial | 4.7 | 4.9 | 207 | 194 | 0 | 1.11 | – | services | 9/10 | 2 | да |
| 223_pitanie.docx | docx | partial | 7.7 | 8.1 | 341 | 279 | 0 | 1.077 | – | services | 9/10 | 1 | да |
| 223_postavka_produktov.docx | docx | partial | 9.1 | 9.5 | 320 | 284 | 0 | 1.076 | – | services | 9/10 | 2 | да |
| 223_to_medizdeliy.docx | docx | partial | 5.8 | 6.1 | 237 | 227 | 0 | 1.103 | – | services | 9/10 | 1 | да |
| 223_to_sps.docx | docx | partial | 4.7 | 4.9 | 213 | 203 | 0 | 1.149 | – | services | 9/10 | 1 | да |
| 223_ventilyaciya.docx | docx | partial | 4.9 | 5.1 | 218 | 206 | 0 | 1.118 | – | services | 9/10 | 2 | да |
| 44_ddd_usloviya.doc | doc | partial | 1.4 | 1.5 | 55 | 51 | 0 | – | – | services | 6/10 | 2 | да |
| 44_ddd_usloviya.txt (txt-двойник) | txt | partial | 1.5 | 1.5 | 47 | 44 | 0 | 1.0 | – | services | 6/10 | 2 | да |
| 44_gotovye_blyuda_v1.odt | odt | partial | 9.1 | 9.4 | 381 | 344 | 0 | – | alternate_docx_content, unsupported_docx_content | supply | 9/10 | 1 | да |
| 44_gotovye_blyuda_v1.txt (txt-двойник) | txt | partial | 7.8 | 8.2 | 259 | 237 | 0 | 1.0 | – | supply | 9/10 | 1 | да |
| 44_gotovye_blyuda_v2.odt | odt | partial | 8.1 | 8.4 | 319 | 282 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 1 | да |
| 44_gotovye_blyuda_v2.txt (txt-двойник) | txt | partial | 6.7 | 6.9 | 225 | 205 | 0 | 1.0 | – | supply | 9/10 | 2 | да |
| 44_gotovye_blyuda_v3.odt | odt | partial | 7.4 | 7.7 | 308 | 270 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 1 | да |
| 44_gotovye_blyuda_v3.txt (txt-двойник) | txt | partial | 6.3 | 6.5 | 220 | 198 | 0 | 1.0 | – | supply | 9/10 | 3 | да |
| 44_gotovye_blyuda_v4.odt | odt | partial | 7.3 | 7.6 | 310 | 271 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 1 | да |
| 44_gotovye_blyuda_v4.txt (txt-двойник) | txt | partial | 6.5 | 6.8 | 221 | 201 | 0 | 1.0 | – | supply | 9/10 | 3 | да |
| 44_kap_remont_v1.odt | odt | partial | 7.6 | 7.9 | 340 | 290 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 1 | да |
| 44_kap_remont_v1.txt (txt-двойник) | txt | partial | 6.9 | 7.2 | 234 | 223 | 0 | 1.0 | – | services | 9/10 | 2 | да |
| 44_kap_remont_v2.odt | odt | partial | 6.8 | 7.1 | 280 | 227 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 1 | да |
| 44_kap_remont_v2.txt (txt-двойник) | txt | partial | 5.5 | 5.8 | 202 | 192 | 0 | 1.0 | – | services | 9/10 | 2 | да |
| 44_neft_v1.odt | odt | partial | 7.2 | 7.6 | 343 | 289 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 1 | да |
| 44_neft_v1.txt (txt-двойник) | txt | partial | 6.6 | 6.9 | 220 | 207 | 0 | 1.0 | – | services | 9/10 | 2 | да |
| 44_neft_v2.odt | odt | partial | 6.2 | 6.5 | 285 | 232 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 1 | да |
| 44_neft_v2.txt (txt-двойник) | txt | partial | 5.5 | 5.7 | 191 | 178 | 0 | 1.0 | – | services | 9/10 | 2 | да |
| 44_neft_v3.odt | odt | partial | 5.7 | 5.9 | 269 | 216 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 1 | да |
| 44_neft_v3.txt (txt-двойник) | txt | partial | 5.6 | 5.9 | 186 | 171 | 0 | 1.0 | – | services | 9/10 | 2 | да |
| 44_neft_v4.odt | odt | partial | 6.0 | 6.3 | 271 | 216 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 1 | да |
| 44_neft_v4.txt (txt-двойник) | txt | partial | 5.2 | 5.4 | 186 | 172 | 0 | 1.0 | – | services | 9/10 | 2 | да |
| 44_pitanie_v1.odt | odt | partial | 9.0 | 9.3 | 389 | 351 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 1 | да |
| 44_pitanie_v1.txt (txt-двойник) | txt | partial | 7.9 | 8.2 | 252 | 239 | 0 | 1.0 | – | services | 9/10 | 6 | да |
| 44_pitanie_v2.odt | odt | partial | 7.3 | 7.6 | 330 | 292 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 1 | да |
| 44_pitanie_v2.txt (txt-двойник) | txt | partial | 6.7 | 6.9 | 223 | 211 | 0 | 1.0 | – | services | 9/10 | 7 | да |
| 44_postavka_tovarov_v1.odt | odt | partial | 8.8 | 9.3 | 390 | 357 | 0 | – | alternate_docx_content, unsupported_docx_content | supply | 9/10 | 2 | да |
| 44_postavka_tovarov_v1.txt (txt-двойник) | txt | partial | 8.9 | 9.2 | 247 | 233 | 0 | 1.0 | – | supply | 9/10 | 4 | да |
| 44_postavka_tovarov_v2.odt | odt | partial | 8.9 | 9.3 | 323 | 292 | 0 | – | alternate_docx_content, unsupported_docx_content | supply | 9/10 | 2 | да |
| 44_postavka_tovarov_v2.txt (txt-двойник) | txt | partial | 6.9 | 7.2 | 216 | 202 | 0 | 1.0 | – | supply | 9/10 | 4 | да |
| 44_postavka_tovarov_v3.odt | odt | partial | 7.5 | 7.8 | 314 | 281 | 0 | – | alternate_docx_content, unsupported_docx_content | supply | 9/10 | 2 | да |
| 44_postavka_tovarov_v3.txt (txt-двойник) | txt | partial | 6.6 | 7.0 | 210 | 197 | 0 | 1.0 | – | supply | 9/10 | 4 | да |
| 44_postavka_tovarov_v4.odt | odt | partial | 7.2 | 7.5 | 316 | 283 | 0 | – | alternate_docx_content, unsupported_docx_content | supply | 9/10 | 2 | да |
| 44_postavka_tovarov_v4.txt (txt-двойник) | txt | partial | 6.5 | 6.7 | 211 | 199 | 0 | 1.0 | – | supply | 9/10 | 4 | да |
| 44_reklama_v1.odt | odt | partial | 6.5 | 6.8 | 287 | 254 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 0 | да |
| 44_reklama_v1.txt (txt-двойник) | txt | partial | 6.3 | 6.5 | 199 | 183 | 0 | 1.0 | – | services | 9/10 | 0 | да |
| 44_reklama_v2.odt | odt | partial | 5.6 | 5.8 | 223 | 191 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 0 | да |
| 44_reklama_v2.txt (txt-двойник) | txt | partial | 4.9 | 5.1 | 169 | 153 | 0 | 1.0 | – | services | 9/10 | 0 | да |
| 44_reklama_v3.odt | odt | partial | 5.4 | 5.6 | 220 | 187 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 0 | да |
| 44_reklama_v3.txt (txt-двойник) | txt | partial | 5.4 | 5.7 | 167 | 151 | 0 | 1.0 | – | services | 9/10 | 0 | да |
| 44_reklama_v4.odt | odt | partial | 5.3 | 5.6 | 218 | 186 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 0 | да |
| 44_reklama_v4.txt (txt-двойник) | txt | partial | 4.8 | 5.0 | 168 | 151 | 0 | 1.0 | – | services | 9/10 | 0 | да |
| 44_tek_remont_v1.odt | odt | partial | 7.5 | 7.8 | 326 | 285 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 1 | да |
| 44_tek_remont_v1.txt (txt-двойник) | txt | partial | 6.8 | 7.0 | 223 | 210 | 0 | 1.0 | – | services | 9/10 | 1 | да |
| 44_tek_remont_v2.odt | odt | partial | 6.2 | 6.5 | 264 | 223 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 1 | да |
| 44_tek_remont_v2.txt (txt-двойник) | txt | partial | 5.4 | 5.6 | 192 | 179 | 0 | 1.0 | – | services | 9/10 | 1 | да |
| 44_tek_remont_v3.odt | odt | partial | 5.6 | 6.0 | 264 | 222 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 1 | да |
| 44_tek_remont_v3.txt (txt-двойник) | txt | partial | 5.2 | 5.5 | 195 | 181 | 0 | 1.0 | – | services | 9/10 | 1 | да |
| 44_tek_remont_v4.odt | odt | partial | 6.7 | 7.0 | 263 | 219 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 1 | да |
| 44_tek_remont_v4.txt (txt-двойник) | txt | partial | 5.4 | 5.6 | 195 | 181 | 0 | 1.0 | – | services | 9/10 | 1 | да |
| 44_ventilyaciya_usloviya.docx | docx | partial | 2.0 | 2.1 | 78 | 76 | 0 | 1.044 | – | services | 7/10 | 3 | да |
| 44t_kap_remont_2021.odt | odt | partial | 8.0 | 8.4 | 405 | 338 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 0 | да |
| 44t_kap_remont_2021.txt (txt-двойник) | txt | partial | 7.1 | 7.4 | 257 | 230 | 0 | 1.0 | – | services | 9/10 | 1 | да |
| 44t_tek_remont_2021.odt | odt | partial | 8.0 | 8.3 | 412 | 342 | 0 | – | alternate_docx_content, unsupported_docx_content | services | 9/10 | 0 | да |
| 44t_tek_remont_2021.txt (txt-двойник) | txt | partial | 6.9 | 7.2 | 262 | 236 | 0 | 1.0 | – | services | 9/10 | 0 | да |
| fed_montazh_pb.docx | docx | partial | 8.1 | 8.4 | 317 | 284 | 0 | 1.0 | – | services | 9/10 | 1 | да |
| Типовой контракт (Приложение № 1 к приказу МЧС России от 12 октября 2020 г. № 756).pdf | pdf | err ocr_unavailable | 0.7 | 0.7 | 0 | 0 | 0 | – | – | auto | – | 0 | – |
| Информационная карта (Приложение № 2 к приказу МЧС России от 12 октября 2020 г. № 756).pdf | pdf | err ocr_unavailable | 0.5 | 0.5 | 0 | 0 | 0 | – | – | auto | – | 0 | – |
| Приказ МЧС России от 12.10.2020 № 756.pdf | pdf | err ocr_unavailable | 0.5 | 0.5 | 0 | 0 | 0 | – | – | auto | – | 0 | – |
| fed_montazh_pb.zip | zip | rej 415 | – | – | – | – | – | – | – | – | – | – | – |
| fed_niokr.doc | doc | err ocr_unavailable | 2.6 | 2.6 | 0 | 0 | 0 | – | – | auto | – | 0 | – |
| fed_niokr.txt (txt-двойник) | txt | partial | 5.2 | 5.4 | 182 | 178 | 0 | 1.0 | – | services | 9/10 | 1 | да |
| fed_obuchenie_ot.docx | docx | partial | 5.0 | 5.2 | 255 | 196 | 0 | 1.221 | – | services | 9/10 | 1 | да |
| fed_postavka_medizdeliy.rtf | rtf | partial | 8.2 | 8.5 | 450 | 341 | 0 | – | headers_footnotes_excluded | services | 9/10 | 0 | да |
| fed_postavka_medizdeliy.txt (txt-двойник) | txt | partial | 7.3 | 7.7 | 251 | 205 | 0 | 1.0 | – | services | 9/10 | 0 | да |
| fed_postavka_ptp.docx | docx | partial | 6.9 | 7.2 | 319 | 286 | 0 | 1.0 | – | services | 9/10 | 2 | да |
| Типовой контракт (Приложение № 5 к приказу МЧС России от 12 октября 2020 г. № 756).pdf | pdf | err ocr_unavailable | 0.5 | 0.5 | 0 | 0 | 0 | – | – | auto | – | 0 | – |
| Информационная карта (Приложение № 6 к приказу МЧС России от 12 октября 2020 г. № 756).pdf | pdf | err ocr_unavailable | 0.4 | 0.4 | 0 | 0 | 0 | – | – | auto | – | 0 | – |
| Приказ МЧС России от 12.10.2020 № 756.pdf | pdf | err ocr_unavailable | 0.4 | 0.5 | 0 | 0 | 0 | – | – | auto | – | 0 | – |
| fed_postavka_ptp.zip | zip | rej 415 | – | – | – | – | – | – | – | – | – | – | – |
| fed_postavka_tsr.docx | docx | partial | 9.0 | 9.5 | 420 | 393 | 0 | 1.252 | alternate_docx_content, unsupported_docx_content | services | 8/10 | 10 | да |
| fed_restavraciya.docx | docx | partial | 4.7 | 4.9 | 196 | 177 | 0 | 1.0 | – | services | 9/10 | 1 | да |
| fed_sout.docx | docx | partial | 7.9 | 8.2 | 392 | 309 | 0 | 1.124 | – | services | 9/10 | 1 | да |
| fed_to_pb.docx | docx | partial | 7.6 | 7.9 | 319 | 285 | 0 | 1.0 | – | services | 9/10 | 2 | да |
| Информационная карта (Приложение № 4 к приказу МЧС России от 12 октября 2020 г. № 756).pdf | pdf | err ocr_unavailable | 0.4 | 0.4 | 0 | 0 | 0 | – | – | auto | – | 0 | – |
| Приказ МЧС России от 12.10.2020 № 756.pdf | pdf | err ocr_unavailable | 0.4 | 0.5 | 0 | 0 | 0 | – | – | auto | – | 0 | – |
| Типовой контракт (Приложение № 3 к приказу МЧС России от 12 октября 2020 г. № 756).pdf | pdf | err ocr_unavailable | 0.4 | 0.5 | 0 | 0 | 0 | – | – | auto | – | 0 | – |
| fed_to_pb.zip | zip | rej 415 | – | – | – | – | – | – | – | – | – | – | – |
| prikaz_165-OD_2023.pdf | pdf | partial | 1.5 | 1.6 | 75 | 74 | 0 | 1.0 | – | supply | 6/10 | 5 | да |
| prikaz_44-OD_2023.pdf | pdf | partial | 0.8 | 0.9 | 13 | 12 | 0 | 1.0 | – | services | 2/10 | 1 | да |
| prikaz_68-OD_2024.pdf | pdf | partial | 0.6 | 0.7 | 10 | 9 | 0 | 1.0 | – | services | 1/10 | 1 | да |
