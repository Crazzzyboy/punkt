@echo off
chcp 65001 >nul
title Ноутбук-путеводитель
cd /d "%~dp0.."
if not exist "notebooks\Путеводитель_v2.ipynb" (
  echo Ноутбук ещё собирается. Попробуйте позже.
  pause
  exit /b 0
)
where code >nul 2>nul
if not %errorlevel%==0 (
  echo Не найден VS Code. Откройте файл notebooks\Путеводитель_v2.ipynb через VS Code вручную.
  pause
  exit /b 1
)
call code "notebooks\Путеводитель_v2.ipynb"
