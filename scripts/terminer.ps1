# Termine la mise en place : environnement Python 3.12, DVC, puis l'application.
# Ecrit rapport-ml.log (ignore par git). Ne lit ni n'affiche jamais .env.
Set-Location (Split-Path $PSScriptRoot -Parent)
$root = (Get-Location).Path
$report = Join-Path $root "rapport-ml.log"
"Rapport $(Get-Date -Format s)" | Set-Content -Path $report -Encoding utf8

function Step([string]$title, [string]$command) {
    Write-Host ">> $title"
    "`r`n===== $title =====" | Add-Content -Path $report -Encoding utf8
    cmd /c "$command 2>&1" | Tee-Object -Variable out | Out-Host
    $code = $LASTEXITCODE
    $out | Add-Content -Path $report -Encoding utf8
    "EXIT=$code" | Add-Content -Path $report -Encoding utf8
    if ($code -ne 0) {
        Write-Host "Echec a l'etape '$title'. Ecris 'echec' dans le chat." -ForegroundColor Red
        exit 1
    }
}

$venv = Join-Path $root ".venv-ml"
Step "environnement Python 3.12" "py -3.12 -m venv --clear .venv-ml"
# Les commandes de dvc.yaml appellent "python" : celui de l'environnement doit passer en premier.
$env:PATH = "$venv\Scripts;$env:PATH"
Step "bibliotheques (quelques minutes)" "python -m pip install -r services\ai\requirements-ml.txt"
Step "dvc repro" "dvc repro"
Step "dvc push" "dvc push"
Write-Host "Partie Python terminee. Demarrage de Docker..."
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe"
    do { Start-Sleep -Seconds 5; docker info *> $null } until ($LASTEXITCODE -eq 0)
}
# INWAKT ne doit plus demarrer tout seul avec Docker (ses donnees sont conservees).
$inwakt = docker ps -a --format "{{.Names}}" | Where-Object { $_ -like "*inwakt*" }
foreach ($name in $inwakt) {
    Step "INWAKT, pas de demarrage automatique ($name)" "docker update --restart=no $name && docker stop $name"
}
if (-not $inwakt) { "Aucun conteneur INWAKT trouve" | Add-Content -Path $report -Encoding utf8 }
Write-Host "Demarrage de l'application..."
& (Join-Path $PSScriptRoot "run.ps1")
