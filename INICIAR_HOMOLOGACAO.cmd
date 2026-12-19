@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
    python scripts\homologacao_local.py
) else (
    py -3.12 scripts\homologacao_local.py
)
if errorlevel 1 (
    echo.
    echo Consulte docs\HOMOLOGACAO_LOCAL.md para os requisitos e a recuperacao.
)
pause
