#!/bin/bash
# Открыть ноутбук-путеводитель в VS Code.
# Кнопка для macOS: двойной щелчок в Finder открывает Терминал. Пара к одноимённому .cmd для Windows.
cd "$(dirname "$0")/.." || exit 1
printf '\033]0;%s\007' "Ноутбук-путеводитель"
if [ ! -f "notebooks/Путеводитель_v2.ipynb" ]; then
  echo "Ноутбук ещё собирается. Попробуйте позже."
  read -r -p "Нажмите Enter, чтобы закрыть окно..." _
  exit 0
fi
if command -v code >/dev/null 2>&1; then
  code "notebooks/Путеводитель_v2.ipynb"
elif open -Ra "Visual Studio Code" >/dev/null 2>&1; then
  open -a "Visual Studio Code" "notebooks/Путеводитель_v2.ipynb"
else
  echo "Не найден VS Code. Откройте файл notebooks/Путеводитель_v2.ipynb через VS Code вручную."
  read -r -p "Нажмите Enter, чтобы закрыть окно..." _
  exit 1
fi
