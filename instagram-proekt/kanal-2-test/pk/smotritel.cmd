@echo off
rem Смотритель канала 2: пока окно открыто, раз в 2 минуты берёт поручения облачного Claude из
rem pk\ochered.json и запускает монтаж на этом ПК (GeForce). Закройте окно — остановится.
rem Сам при входе в Windows: avtozapusk.cmd (один раз).
chcp 65001 >nul
rem Работаем из копии во временной папке: git pull может обновить этот файл, пока окно открыто.
if not "%~1"=="--run" (
  copy /y "%~f0" "%TEMP%\kanal2-smotritel.cmd" >nul
  "%TEMP%\kanal2-smotritel.cmd" --run "%~dp0"
  exit /b
)
cd /d "%~2"
title Канал 2 — смотритель

set "PY="
py -3 --version >nul 2>&1 && set "PY=py -3"
if not defined PY (python --version >nul 2>&1 && set "PY=python")
if defined KANAL2_PYTHON set "PY=%KANAL2_PYTHON%"
if not defined PY (echo Нужен Python 3: https://www.python.org/downloads/ & pause & exit /b 1)
where git >nul 2>&1 || (echo Не найден git: https://git-scm.com/download/win & pause & exit /b 1)

echo Смотритель канала 2 работает. Окно можно свернуть, закрывать не нужно.
:loop
%PY% smotritel.py
if errorlevel 5 goto crashed
if errorlevel 4 (echo Вышло обновление — перезапускаю. & goto loop)
if errorlevel 3 (echo Уже работает другой смотритель — это окно закрываю. & timeout /t 10 /nobreak >nul & exit /b)
:crashed
echo [%time:~0,8%] смотритель остановился — перезапуск через минуту
timeout /t 60 /nobreak >nul
goto loop
