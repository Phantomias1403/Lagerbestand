@echo off
setlocal
cd /d "%~dp0" || goto fail
set "ENV=local"
set "DJANGO_DEBUG=1"
set "DB_ENGINE=django.db.backends.sqlite3"
set "DB_NAME=%CD%\db.sqlite3"
if not exist "%DB_NAME%" if exist "%CD%\lagerbestand_site\db.sqlite3" set "DB_NAME=%CD%\lagerbestand_site\db.sqlite3"
if defined LOCAL_DB set "DB_NAME=%LOCAL_DB%"
if not exist ".lager-venv" py -3.12 -m venv .lager-venv
set "PY=.lager-venv\Scripts\python.exe"
if not exist "%PY%" goto fail
"%PY%" -m pip install -r requirements.txt || goto fail
"%PY%" lagerbestand_site\manage.py migrate --noinput || goto fail
"%PY%" lagerbestand_site\manage.py runserver 127.0.0.1:8000 || goto fail
exit /b 0
:fail
echo Start fehlgeschlagen. Python 3.12, .lager-venv und Datenbankpfad pruefen.
pause
exit /b 1
