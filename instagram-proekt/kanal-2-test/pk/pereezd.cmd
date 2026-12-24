@echo off
rem Переезд заводов по папкам: YouTube -> D:\СА\Контент-завод\YouTube, клон insta -> ...\Insta\content-farm.
rem Двойной щелчок. Сначала покажет план и спросит. Ничего не переносит без слова "да".
chcp 65001 >nul
rem Работаем из копии во временной папке: скрипт переносит и сам клон, в котором лежит.
if not "%~1"=="--run" (
  copy /y "%~f0" "%TEMP%\kanal2-pereezd.cmd" >nul
  copy /y "%~dp0pereezd.ps1" "%TEMP%\kanal2-pereezd.ps1" >nul
  cd /d "%TEMP%"
  "%TEMP%\kanal2-pereezd.cmd" --run "%~dp0."
  exit /b
)
cd /d "%TEMP%"
title Переезд заводов
powershell -NoProfile -ExecutionPolicy Bypass -File "%TEMP%\kanal2-pereezd.ps1" -pk "%~2"
echo.
pause
