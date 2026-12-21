$base = "http://127.0.0.1:8000/api/v1"
$email = "test$(Get-Random)@example.com"
$pw = "MotDePasse-Solide-123"

function Call($method, $url, $obj, $token) {
  $headers = @{}
  if ($token) { $headers["Authorization"] = "Bearer $token" }
  $params = @{ Method = $method; Uri = $url; UseBasicParsing = $true; Headers = $headers }
  if ($obj) { $params["Body"] = ($obj | ConvertTo-Json); $params["ContentType"] = "application/json" }
  try {
    $r = Invoke-WebRequest @params
    return @{ Code = [int]$r.StatusCode; Body = $r.Content }
  } catch {
    $resp = $_.Exception.Response
    if ($resp -eq $null) { return @{ Code = 0; Body = $_.Exception.Message } }
    return @{ Code = [int]$resp.StatusCode; Body = "" }
  }
}

$reg = Call "POST" "$base/auth/register" @{ email = $email; password = $pw } $null
$login = Call "POST" "$base/auth/token" @{ email = $email; password = $pw } $null
$token = ($login.Body | ConvertFrom-Json).access_token

"1. inscription + connexion       (attendu 201 / 200) : $($reg.Code) / $($login.Code)"
$r = Call "GET" "$base/channels/accounts" $null $token
"2. liste des comptes avec jeton  (attendu 200 et [])  : $($r.Code) $($r.Body)"
$r = Call "GET" "$base/channels/accounts" $null $null
"3. liste sans jeton              (attendu 401)        : $($r.Code)"
$r = Call "GET" "$base/channels/accounts" $null "jeton.bidon.invalide"
"4. liste avec faux jeton         (attendu 401)        : $($r.Code)"
$r = Call "DELETE" "$base/channels/accounts/$([guid]::NewGuid())" $null $token
"5. suppression d'un id inconnu   (attendu 404)        : $($r.Code)"
