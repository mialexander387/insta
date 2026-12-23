@echo off
rem Автозапуск смотрителя канала 2 при входе в Windows (задача планировщика «Kanal2-Smotritel»).
rem Запустить один раз:  avtozapusk.cmd          — включить
rem                       avtozapusk.cmd udalit  — выключить
chcp 65001 >nul
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0avtozapusk.ps1" %1
pause
