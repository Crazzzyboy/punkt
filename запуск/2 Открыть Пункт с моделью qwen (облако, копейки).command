#!/bin/bash
# Пункт с облачной моделью qwen: только открытые договоры и разрешённые владельцем.
# Кнопка для macOS: двойной щелчок в Finder открывает Терминал. Пара к одноимённому .cmd для Windows.
cd "$(dirname "$0")/.." || exit 1
printf '\033]0;%s\007' "Пункт с моделью qwen"
if [ ! -x .venv/bin/python ]; then
  echo "Не найдено окружение .venv в папке punkt. Пункт не установлен на этом компьютере."
  read -r -p "Нажмите Enter, чтобы закрыть окно..." _
  exit 1
fi
exec .venv/bin/python "запуск/служебное/helper.py" serve cloud
