$base = "http://127.0.0.1:8000/api/v1"
. (Join-Path $PSScriptRoot "compte-dev.local.ps1")  # definit $email et $pw
$json = "application/json"
$cred = @{ email = $email; password = $pw } | ConvertTo-Json

try { Invoke-RestMethod -Method Post -Uri "$base/auth/register" -ContentType $json -Body $cred | Out-Null } catch {}
$login = Invoke-RestMethod -Method Post -Uri "$base/auth/token" -ContentType $json -Body $cred
$headers = @{ Authorization = "Bearer $($login.access_token)" }

$r = Invoke-RestMethod -Method Post -Uri "$base/channels/gmail/connect" -Headers $headers
Write-Host "Ouverture du navigateur pour le consentement Google..."
Start-Process $r.authorization_url
Read-Host "Termine l'autorisation (page 'Compte Gmail connecte'), puis appuie sur Entree"

$accounts = Invoke-RestMethod -Uri "$base/channels/accounts" -Headers $headers
ConvertTo-Json -InputObject @($accounts)
