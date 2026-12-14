@echo off
chcp 65001 >nul
title Установка Пункта
cd /d "%~dp0.."
rem Нужен Python 3.12 или 3.13 (3.14 не подходит: под него собраны не все пакеты). Ищем через py,
rem после установки через winget - по пути, куда его кладёт установщик для одного пользователя.
set PY=
py -3.12 -c "" >nul 2>&1 && set PY=py -3.12
if not defined PY py -3.13 -c "" >nul 2>&1 && set PY=py -3.13
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PY (
  echo Не найден Python 3.12, он нужен Пункту.
  where winget >nul 2>&1
  if errorlevel 1 goto nopython
  choice /c YN /m "Установить Python 3.12 сейчас через winget? Y - да, N - нет"
  if errorlevel 2 goto nopython
  winget install --id Python.Python.3.12 -e --scope user --accept-package-agreements --accept-source-agreements
  if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
)
if not defined PY goto nopython
%PY% "запуск\служебное\helper.py" install
exit /b %errorlevel%

:nopython
echo Установите Python 3.12 с https://www.python.org/downloads/ и нажмите эту кнопку снова.
pause
exit /b 1
