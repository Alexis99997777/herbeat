# Runs herbeat on Windows without Docker: PostgreSQL with pgvector from data\pgsql (port 5545, this computer only)
# and the web page on http://localhost:8011.
#   powershell -ExecutionPolicy Bypass -File start_local.ps1
# Stop the page with Ctrl+C. Stop the database: data\pgsql\bin\pg_ctl.exe -D data\pg stop
Set-Location $PSScriptRoot
& data\pgsql\bin\pg_isready.exe -q -h 127.0.0.1 -p 5545
if ($LASTEXITCODE) {
    Start-Process data\pgsql\bin\pg_ctl.exe -ArgumentList '-D data\pg -l data\pg\server.log -o "-p 5545 -h 127.0.0.1" -w start' -WindowStyle Hidden
    foreach ($i in 1..30) { Start-Sleep 1; & data\pgsql\bin\pg_isready.exe -q -h 127.0.0.1 -p 5545; if (-not $LASTEXITCODE) { break } }
}
$env:DATABASE_URL = 'postgresql://agent_reader:agent_reader@127.0.0.1:5545/agent_hub'
& .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8011
