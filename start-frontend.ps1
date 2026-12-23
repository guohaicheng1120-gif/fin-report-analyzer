# 一键启动前端（Vite + Vue 3）
$nodeDir = "$env:LOCALAPPDATA\Programs\nodejs"
if (Test-Path $nodeDir) { $env:Path = "$nodeDir;$env:Path" }
Set-Location "$PSScriptRoot\frontend"
npm run dev
