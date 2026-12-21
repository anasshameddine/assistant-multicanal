$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function New-Hex {
  $b = New-Object byte[] 24
  [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
  -join ($b | ForEach-Object { $_.ToString('x2') })
}

$envPath = Join-Path $root '.env'
$examplePath = Join-Path $root '.env.example'
$services = 'AUTH','CHANNELS','AI','SUGGESTIONS','MLFLOW'

# Ajoute les mots de passe des roles dans .env (aleatoires) et .env.example (modele)
foreach ($s in $services) {
  $key = "${s}_DB_PASSWORD"
  if (-not (Select-String -Path $envPath -Pattern "^$key=" -Quiet)) {
    Add-Content -Path $envPath -Value "$key=$(New-Hex)" -Encoding ascii
  }
  if (-not (Select-String -Path $examplePath -Pattern "^$key=" -Quiet)) {
    Add-Content -Path $examplePath -Value "$key=change-me" -Encoding ascii
  }
}

# Lit .env
$cfg = @{}
Get-Content $envPath | ForEach-Object {
  if ($_ -match '^\s*([A-Z0-9_]+)=(.*)$') { $cfg[$Matches[1]] = $Matches[2] }
}

# Variables psql : auth_pw, channels_pw, ...
$vars = @()
foreach ($s in $services) {
  $vars += '-v'
  $vars += ("{0}_pw={1}" -f $s.ToLower(), $cfg["${s}_DB_PASSWORD"])
}

Get-Content (Join-Path $PSScriptRoot 'init-db.sql') -Raw |
  docker compose exec -T postgres psql -U $cfg['POSTGRES_USER'] -d $cfg['POSTGRES_DB'] -v ON_ERROR_STOP=1 @vars
