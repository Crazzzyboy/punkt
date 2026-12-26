# Сторонние компоненты и данные

Дата проверки: 13.12.2026. Лицензии пакетов прочитаны из метаданных установленных пакетов (`License-Expression`, `License`, классификаторы) в окружении проекта; версии закреплены в `requirements.lock`, `requirements-v2.txt` и `requirements-v2-e5.txt`.

## Собственный код и синтетические примеры

Код проекта, синтетические договоры (`data/samples`) и разметка наборов оценки (`data/eval`) распространяются под MIT, текст лицензии в [`../LICENSE`](../LICENSE). Происхождение и SHA-256 синтетических образцов: [`../data/samples/provenance.json`](../data/samples/provenance.json). Синтетические тексты вымышлены и не являются юридически проверенными шаблонами. MIT не заменяет лицензии библиотек, моделей, шрифтов и сторонних материалов ниже.

## Python-пакеты

Модуль `app/` (чтение файлов, правила, хранилище, экспорт) и тесты, `requirements.lock`:

| Пакет и закреплённая версия | Лицензия по метаданным |
|---|---|
| [annotated-doc 0.0.5](https://pypi.org/project/annotated-doc/0.0.5/) | MIT |
| [annotated-types 0.8.0](https://pypi.org/project/annotated-types/0.8.0/) | MIT |
| [anyio 4.15.1](https://pypi.org/project/anyio/4.15.1/) | MIT |
| [attrs 26.1.0](https://pypi.org/project/attrs/26.1.0/) | MIT |
| [certifi 2026.10.19](https://pypi.org/project/certifi/2026.10.19/) | MPL-2.0 |
| [cffi 2.1.1](https://pypi.org/project/cffi/2.1.1/) | MIT-0 |
| [charset-normalizer 3.5.2](https://pypi.org/project/charset-normalizer/3.5.2/) | MIT |
| [click 8.5.0](https://pypi.org/project/click/8.5.0/) | BSD-3-Clause |
| [cryptography 50.0.2](https://pypi.org/project/cryptography/50.0.2/) | Apache-2.0 OR BSD-3-Clause |
| [fastapi 0.159.1](https://pypi.org/project/fastapi/0.159.1/) | MIT |
| [h11 0.16.0](https://pypi.org/project/h11/0.16.0/) | MIT |
| [httpcore 1.0.9](https://pypi.org/project/httpcore/1.0.9/) | BSD-3-Clause |
| [httpx 0.28.1](https://pypi.org/project/httpx/0.28.1/) | BSD-3-Clause |
| [idna 3.20](https://pypi.org/project/idna/3.20/) | BSD-3-Clause |
| [iniconfig 2.3.1](https://pypi.org/project/iniconfig/2.3.1/) | MIT |
| [jsonschema 4.26.0](https://pypi.org/project/jsonschema/4.26.0/) | MIT |
| [jsonschema-specifications 2025.9.1](https://pypi.org/project/jsonschema-specifications/2025.9.1/) | MIT |
| [lxml 6.1.3](https://pypi.org/project/lxml/6.1.3/) | BSD-3-Clause |
| [opentelemetry-api 1.45.1](https://pypi.org/project/opentelemetry-api/1.45.1/) | Apache-2.0 |
| [packaging 26.3](https://pypi.org/project/packaging/26.3/) | Apache-2.0 OR BSD-2-Clause |
| [pdfminer-six 20251230](https://pypi.org/project/pdfminer-six/20251230/) | MIT |
| [pdfplumber 0.11.9](https://pypi.org/project/pdfplumber/0.11.9/) | MIT |
| [pillow 13.0.0](https://pypi.org/project/pillow/13.0.0/) | MIT-CMU |
| [pluggy 1.7.0](https://pypi.org/project/pluggy/1.7.0/) | MIT |
| [pycparser 3.11](https://pypi.org/project/pycparser/3.11/) | BSD-3-Clause |
| [pydantic 2.14.1](https://pypi.org/project/pydantic/2.14.1/) | MIT |
| [pydantic-core 2.50.1](https://pypi.org/project/pydantic-core/2.50.1/) | MIT |
| [pygments 2.21.0](https://pypi.org/project/pygments/2.21.0/) | BSD-2-Clause |
| [pypdf 6.21.2](https://pypi.org/project/pypdf/6.21.2/) | BSD-3-Clause |
| [pypdfium2 5.14.0](https://pypi.org/project/pypdfium2/5.14.0/) | BSD-3-Clause, Apache-2.0, dependency licenses |
| [pytest 9.1.1](https://pypi.org/project/pytest/9.1.1/) | MIT |
| [python-docx 1.2.0](https://pypi.org/project/python-docx/1.2.0/) | MIT |
| [python-multipart 0.0.32](https://pypi.org/project/python-multipart/0.0.32/) | Apache-2.0 |
| [referencing 0.37.0](https://pypi.org/project/referencing/0.37.0/) | MIT |
| [reportlab 4.4.9](https://pypi.org/project/reportlab/4.4.9/) | BSD (по классификатору пакета) |
| [rpds-py 2026.9.1](https://pypi.org/project/rpds-py/2026.9.1/) | MIT |
| [starlette 1.9.0](https://pypi.org/project/starlette/1.9.0/) | BSD-3-Clause |
| [typing-extensions 4.16.0](https://pypi.org/project/typing-extensions/4.16.0/) | PSF-2.0 |
| [typing-inspection 0.4.4](https://pypi.org/project/typing-inspection/0.4.4/) | MIT |
| [uvicorn 0.54.0](https://pypi.org/project/uvicorn/0.54.0/) | BSD-3-Clause |

`punkt_v2` (граф LangGraph, адаптеры модели, подготовка сканов), `requirements-v2.txt`:

| Пакет и закреплённая версия | Лицензия по метаданным |
|---|---|
| [langgraph 1.2.25](https://pypi.org/project/langgraph/1.2.25/) | MIT |
| [langchain-core 1.9.2](https://pypi.org/project/langchain-core/1.9.2/) | MIT |
| [langchain-ollama 1.2.0](https://pypi.org/project/langchain-ollama/1.2.0/) | MIT |
| [langchain-openai 1.8.8](https://pypi.org/project/langchain-openai/1.8.8/) | MIT |
| [tzdata 2026.6](https://pypi.org/project/tzdata/2026.6/) | Apache-2.0 |
| [opencv-python-headless 5.1.0.95](https://pypi.org/project/opencv-python-headless/5.1.0.95/) | Apache-2.0 |

Сборка колеса в CI, `build-requirements.lock`: [setuptools 84.2.1](https://pypi.org/project/setuptools/84.2.1/), MIT.

Поиск по смыслу e5 (необязательно), `requirements-v2-e5.txt`:

| Пакет и закреплённая версия | Лицензия по метаданным |
|---|---|
| [torch 2.15.0+cpu](https://pypi.org/project/torch/2.15.0/) | Apache-2.0 AND Apache-2.0 WITH LLVM-exception AND BSD-2-Clause AND BSD-3-Clause AND BSL-1.0 AND ISC AND MIT AND Zlib |
| [sentence-transformers 6.3.0](https://pypi.org/project/sentence-transformers/6.3.0/) | Apache-2.0 |
| [transformers 5.27.0](https://pypi.org/project/transformers/5.27.0/) | Apache-2.0 |
| [tokenizers 0.23.3](https://pypi.org/project/tokenizers/0.23.3/) | Apache-2.0 |
| [huggingface_hub 2.6.0](https://pypi.org/project/huggingface_hub/2.6.0/) | Apache-2.0 |
| [safetensors 0.8.0](https://pypi.org/project/safetensors/0.8.0/) | Apache-2.0 |
| [numpy 2.5.5](https://pypi.org/project/numpy/2.5.5/) | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |

Пакеты, которые pip ставит вместе с LangChain, LangGraph и `sentence-transformers` (например, `openai`, `langsmith`, `ollama`, `tiktoken`, `scikit-learn`), в файлах не закреплены и здесь не перечислены: их лицензии смотрите в метаданных установленных пакетов.

При распространении сохраняйте уведомления об авторских правах и тексты лицензий MIT, BSD и Apache; для Apache-2.0 учитывайте файлы NOTICE. `certifi` распространяется под MPL-2.0. Бинарные колёса `pypdfium2`, `lxml`, `Pillow`, `cryptography`, `opencv-python-headless` и `torch` включают нативные библиотеки со своими лицензиями (перечислены в самих колёсах).

## Модели и программы, которые ставятся отдельно

| Компонент | Источник лицензии | Как используется |
|---|---|---|
| `intfloat/multilingual-e5-small` | [карточка модели](https://huggingface.co/intfloat/multilingual-e5-small) (MIT) | поиск по смыслу; веса скачиваются в кэш Hugging Face, в репозиторий не входят |
| Qwen3.5-9B | [карточка модели](https://huggingface.co/Qwen/Qwen3.5-9B) | вызывается через облачный шлюз AITunnel (`qwen3.5-9b`) или локально через Ollama (`qwen3.5:9b`); веса в репозиторий не входят. Условия облачного шлюза определяет его владелец |
| Tesseract OCR и языковые модели `tessdata_best` | [Tesseract](https://github.com/tesseract-ocr/tesseract/blob/main/LICENSE), [tessdata_best](https://github.com/tesseract-ocr/tessdata_best/blob/main/LICENSE) (Apache-2.0) | распознавание сканов; ставится отдельно |
| LibreOffice | [лицензия](https://www.libreoffice.org/about-us/licenses) (MPL-2.0) | конвертация ODT, RTF, DOC и Pages; вызывается как внешняя программа |
| Ollama | [лицензия](https://github.com/ollama/ollama/blob/main/LICENSE) (MIT) | локальная модель (не проверялась) |
| Node.js | [лицензия](https://github.com/nodejs/node/blob/main/LICENSE) (MIT) | только тесты интерфейса |

## Данные

- `data/goszakupki`: проекты контрактов и примерные договоры, опубликованные заказчиками в открытом доступе; источник, дата загрузки и основание для каждого файла в [`../data/goszakupki/sources.csv`](../data/goszakupki/sources.csv).
- `data/labor`: типовые формы и образцы трудовых договоров государственных органов (Роструд, Минтруд, ГИТ и другие); источник и SHA-256 каждого файла в [`../data/labor/provenance.json`](../data/labor/provenance.json).
- `data/lease`: типовые и примерные формы аренды и найма, утверждённые органами местного самоуправления; акт, источник и SHA-256 каждого файла в [`../data/lease/provenance.json`](../data/lease/provenance.json).
- `data/legal/new_types_articles.json`: тексты статей ГК, ГПК, АПК РФ и закона о защите прав потребителей с официального портала actual.pravo.gov.ru.
- `data/legal/tk_corpus.json`: текст Трудового кодекса РФ с actual.pravo.gov.ru, редакция от 25.05.2026.
- `data/legal/ru_core.json`: ограниченный справочный пакет выдержек ТК РФ и ГК РФ со ссылками на источники (22.10.2026).

Официальные документы государственных органов не являются объектами авторского права (п. 6 ст. 1259 ГК РФ). Персональных данных в наборах нет; реальные заключённые договоры в репозиторий не входят.

## DejaVu / Bitstream font notice для embedded synthetic PDF

Источник notice: `fonts-dejavu-core` в среде генерации (`/usr/share/doc/fonts-dejavu-core/copyright`), upstream [DejaVu fonts](https://dejavu-fonts.github.io/). Приведён именно notice шрифтов, не отдельная лицензия Debian packaging.

```text
Copyright (c) 2003 by Bitstream, Inc. All Rights Reserved.
Bitstream Vera is a trademark of Bitstream, Inc.
DejaVu changes are in public domain.

Permission is hereby granted, free of charge, to any person obtaining a copy
of the fonts accompanying this license ("Fonts") and associated
documentation files (the "Font Software"), to reproduce and distribute the
Font Software, including without limitation the rights to use, copy, merge,
publish, distribute, and/or sell copies of the Font Software, and to permit
persons to whom the Font Software is furnished to do so, subject to the
following conditions:

The above copyright and trademark notices and this permission notice shall
be included in all copies of one or more of the Font Software typefaces.

The Font Software may be modified, altered, or added to, and in particular
the designs of glyphs or characters in the Fonts may be modified and
additional glyphs or characters may be added to the Fonts, only if the fonts
are renamed to names not containing either the words "Bitstream" or the word
"Vera".

This License becomes null and void to the extent applicable to Fonts or Font
Software that has been modified and is distributed under the "Bitstream
Vera" names.

The Font Software may be sold as part of a larger software package but no
copy of one or more of the Font Software typefaces may be sold by itself.

THE FONT SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS
OR IMPLIED, INCLUDING BUT NOT LIMITED TO ANY WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT OF COPYRIGHT, PATENT,
TRADEMARK, OR OTHER RIGHT. IN NO EVENT SHALL BITSTREAM OR THE GNOME
FOUNDATION BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, INCLUDING
ANY GENERAL, SPECIAL, INDIRECT, INCIDENTAL, OR CONSEQUENTIAL DAMAGES,
WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF
THE USE OR INABILITY TO USE THE FONT SOFTWARE OR FROM OTHER DEALINGS IN THE
FONT SOFTWARE.

Except as contained in this notice, the names of Gnome, the Gnome
Foundation, and Bitstream Inc., shall not be used in advertising or
otherwise to promote the sale, use or other dealings in this Font Software
without prior written authorization from the Gnome Foundation or Bitstream
Inc., respectively. For further information, contact: fonts at gnome dot
org.
```
