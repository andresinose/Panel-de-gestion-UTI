# Arranca el panel completo (API + interfaz compilada) en http://127.0.0.1:8000
Set-Location $PSScriptRoot
if (-not (Test-Path frontend/dist)) { Push-Location frontend; npm install; npm run build; Pop-Location }
python -m uvicorn backend.app.api:app --host 127.0.0.1 --port 8000
