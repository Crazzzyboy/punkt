@echo off
chcp 65001 >nul
title Пункт (на этом компьютере)
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
  echo Не найдено окружение .venv в папке punkt. Пункт не установлен на этом компьютере.
  echo Сначала нажмите кнопку «0 Установить Пункт ^(один раз^)».
  pause
  exit /b 1
)
".venv\Scripts\python.exe" "запуск\служебное\helper.py" serve local
