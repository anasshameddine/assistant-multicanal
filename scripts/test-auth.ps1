$base = "http://127.0.0.1:8000/api/v1/auth"
$email = "test$(Get-Random)@example.com"
$good = "MotDePasse-Solide-123"

function Call($path, $obj) {
  $json = $obj | ConvertTo-Json
  try {
    $r = Invoke-WebRequest -Method Post -Uri "$base/$path" -ContentType "application/json" -Body $json -UseBasicParsing
    $out = "{0} {1}" -f [int]$r.StatusCode, $r.Content
  } catch {
    $resp = $_.Exception.Response
    if ($resp -eq $null) { return "ERREUR reseau : $($_.Exception.Message)" }
    $reader = New-Object System.IO.StreamReader($resp.GetResponseStream())
    $out = "{0} {1}" -f [int]$resp.StatusCode, $reader.ReadToEnd()
  }
  return $out.Substring(0, [Math]::Min(110, $out.Length))
}

"1. inscription valide        (attendu 201) : " + (Call "register" @{ email = $email; password = $good })
"2. meme email               (attendu 400) : " + (Call "register" @{ email = $email; password = $good })
"3. mot de passe trop court  (attendu 400) : " + (Call "register" @{ email = "autre$(Get-Random)@example.com"; password = "court" })
"4. connexion correcte       (attendu 200) : " + (Call "token" @{ email = $email; password = $good })
"5. email inconnu            (attendu 401) : " + (Call "token" @{ email = "inconnu@example.com"; password = $good })
1..5 | ForEach-Object {
  "6.$_ mauvais mot de passe     (attendu 401) : " + (Call "token" @{ email = $email; password = "mauvais-mot-de-passe" })
}
"7. bon mot de passe, compte bloque (attendu 429) : " + (Call "token" @{ email = $email; password = $good })
