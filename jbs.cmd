@echo off
rem jansbookscanner (Windows): "jbs" opens the web UI, "jbs <command>" runs a command.
if exist "%~dp0.venv\Scripts\python.exe" (
  set "PYTHONPATH=%~dp0"
  "%~dp0.venv\Scripts\python.exe" -m bookscan %*
) else (
  uv run --project "%~dp0." jansbookscanner %*
)
