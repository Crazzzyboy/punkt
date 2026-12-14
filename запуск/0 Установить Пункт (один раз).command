#!/bin/bash
# Установка Пункта: окружение .venv, пакеты, по желанию поиск по смыслу e5. Нужен Python 3.12 или 3.13.
# Кнопка для macOS: двойной щелчок в Finder открывает Терминал. Пара к одноимённому .cmd для Windows.
cd "$(dirname "$0")/.." || exit 1
printf '\033]0;%s\007' "Установка Пункта"
PY=""
for candidate in python3.12 python3.13 /opt/homebrew/bin/python3.12; do
  if command -v "$candidate" >/dev/null 2>&1; then
    PY="$candidate"
    break
  fi
done
if [ -z "$PY" ]; then
  echo "Не найден Python 3.12. Установите его в Терминале: brew install python@3.12 (Homebrew: https://brew.sh)"
  echo "и нажмите эту кнопку снова."
  read -r -p "Нажмите Enter, чтобы закрыть окно..." _
  exit 1
fi
exec "$PY" "запуск/служебное/helper.py" install
