# 一键启动后端（FastAPI）
Set-Location "$PSScriptRoot\backend"
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 0.0.0.0 --port 8000
