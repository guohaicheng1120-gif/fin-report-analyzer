@echo off
set "ROOT=%~dp0"
set "PATH=%LOCALAPPDATA%\Programs\nodejs;%LOCALAPPDATA%\Programs\git\cmd;%PATH%"

start "FinReport-Backend" /D "%ROOT%backend" cmd /k ".venv\Scripts\uvicorn.exe app.main:app --reload --host 0.0.0.0 --port 8000"
start "FinReport-Frontend" /D "%ROOT%frontend" cmd /k "npm run dev"

timeout /t 5 /nobreak >nul
start "" http://127.0.0.1:5173
