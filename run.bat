@echo off
rem Запуск petit-helper на Windows: при первом запуске создаёт окружение и ставит зависимости.
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Первый запуск: создаю окружение .venv и ставлю зависимости...
  py -3 -m venv .venv 2>nul || python -m venv .venv
  if not exist ".venv\Scripts\python.exe" (
    echo Не найден Python. Установи Python 3.10+ с python.org ^(галочка "Add python.exe to PATH"^) и запусти снова.
    pause
    exit /b 1
  )
  ".venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
  ".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt
)
".venv\Scripts\python.exe" app.py
pause
