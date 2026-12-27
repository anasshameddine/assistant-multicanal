# Construit, demarre, teste et ecrit le resultat dans rapport.log (ignore par git).
# Ne lit ni n'affiche jamais .env.
Set-Location (Split-Path $PSScriptRoot -Parent)
$report = Join-Path (Get-Location) "rapport.log"
"Rapport $(Get-Date -Format s)" | Set-Content -Path $report -Encoding utf8

function Step([string]$title, [string]$command) {
    Write-Host ">> $title"
    "`r`n===== $title =====" | Add-Content -Path $report -Encoding utf8
    cmd /c "$command 2>&1" |
        Where-Object { $_ -notmatch "callback|code=|token=" } |
        Add-Content -Path $report -Encoding utf8
    "EXIT=$LASTEXITCODE" | Add-Content -Path $report -Encoding utf8
}

docker info *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Demarrage de Docker Desktop..."
    Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe"
    do { Start-Sleep -Seconds 5; docker info *> $null } until ($LASTEXITCODE -eq 0)
}

# Ollama doit tourner avant : si 'ollama list' le lance lui-meme, le script reste bloque.
if (-not (Get-Process -Name "ollama*" -ErrorAction SilentlyContinue)) {
    $ollama = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama app.exe"
    if (Test-Path $ollama) {
        Write-Host "Demarrage d'Ollama..."
        Start-Process $ollama
        Start-Sleep -Seconds 10
    }
}
Step "modeles ollama" "ollama list"
Step "tests channels" "docker build -q --target test -t channels-test services/channels && docker run --rm channels-test"
Step "tests ai" "docker build -q --target test -t ai-test services/ai && docker run --rm ai-test"
Step "tests suggestions" "docker build -q --target test -t suggestions-test services/suggestions && docker run --rm suggestions-test"
Step "tests notification" "docker build -q --target test -t notification-test services/notification && docker run --rm notification-test"
# Une image a la fois : tout construire en parallele peut figer un PC de 16 Go.
foreach ($service in "auth", "channels", "ai", "suggestions", "notification", "ui") {
    Step "build $service" "docker compose build $service"
}
Step "demarrage" "docker compose up -d postgres rabbitmq traefik auth channels ai suggestions notification ui"
Step "passerelle" "docker compose restart traefik"
Write-Host "Attente de 45 s..."
Start-Sleep -Seconds 45
Step "services" "docker compose ps"
Step "tests auth" "docker compose --profile test run --rm --build auth-test"
Step "logs channels" "docker compose logs --tail 60 channels | findstr /v health"
Step "logs ai" "docker compose logs --tail 60 ai | findstr /v health"
Step "logs suggestions" "docker compose logs --tail 60 suggestions | findstr /v health"
Start-Process "http://127.0.0.1:8501"
Write-Host "Termine. Ecris ok dans le chat."
