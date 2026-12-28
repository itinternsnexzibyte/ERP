# Creates the company and owner in a Neon database, from this computer.
# With -File, loads a supplier, its products and its login from an Excel file instead.
# For hosts without a shell, such as Render's free plan. Nothing you type is saved.
param([string]$Url, [string]$AuthUrl, [string]$File)
$ErrorActionPreference = 'Stop'
$backend = Join-Path (Split-Path $PSScriptRoot -Parent) 'backend'
$python = Join-Path $backend '.venv\Scripts\python.exe'
function Stop-Setup($text) { Write-Host "`n$text`n" -ForegroundColor Red; exit 1 }

if ($File) { if (-not (Test-Path $File)) { Stop-Setup "There is no file at $File" }; $File = (Resolve-Path $File).Path }

if (-not $Url) {
    Write-Host "`nPaste your Neon connection string and press Enter. It stays hidden."
    $Url = (New-Object System.Net.NetworkCredential('', (Read-Host 'Connection string' -AsSecureString))).Password
}
if ($Url -notmatch '(postgres(?:ql)?://[^\s''"]+)') { Stop-Setup 'That is not a connection string. Copy the one starting with postgresql:// from Neon, Connect.' }
$Url = $Matches[1]
if ($Url -match '\*\*\*') { Stop-Setup 'The password is hidden in what you copied. In Neon, choose Show password, then copy again.' }
if ($Url -notmatch '@([^:/?]+\.neon\.tech)') { Stop-Setup 'This connection string is not for Neon.' }
$name = $Matches[1] -replace '-pooler\.', '.'

if (-not $File) {
if (-not $AuthUrl) { $AuthUrl = Read-Host "`nPaste your Neon Auth URL" }
$AuthUrl = $AuthUrl.Trim().Trim('"', "'").TrimEnd('/') -replace '/\.well-known/jwks\.json$', ''
if ($AuthUrl -notmatch '^https://.+neonauth.+/auth$') { Stop-Setup 'That is not a Neon Auth URL. It starts with https://, contains neonauth and ends in /auth.' }
}

# Some networks refuse to look up Neon addresses. Ask public DNS servers then.
$env:PGHOSTADDR = $null
try { [void][System.Net.Dns]::GetHostAddresses($name) }
catch {
    foreach ($server in '8.8.8.8', '1.1.1.1') {
        try { $env:PGHOSTADDR = (Resolve-DnsName $name -Type A -Server $server -DnsOnly | Where-Object IPAddress | Select-Object -First 1).IPAddress } catch { }
        if ($env:PGHOSTADDR) { break }
    }
    if (-not $env:PGHOSTADDR) { Stop-Setup 'This network cannot find Neon. Connect to your phone''s hotspot and try again.' }
}
$env:DATABASE_URL = $Url
$env:NEON_AUTH_URL = $AuthUrl
$env:PGCONNECT_TIMEOUT = '20'

Push-Location $backend
try {
    Write-Host "`nConnecting to $name ..."
    $check = 'import sys; from app.db import engine
try:
    engine.connect().close(); print(''ok'')
except Exception as e:
    print(str(getattr(e, ''orig'', e)).strip().splitlines()[-1][:200])'
    $said = $check | & $python -
    if ($said -ne 'ok') {
        if ("$said" -match 'password authentication') { Stop-Setup 'Neon refused the password. Copy the connection string from Neon again.' }
        Stop-Setup "Could not connect: $said"
    }
    Write-Host "Connected.`n" -ForegroundColor Green
    if ($File) { & $python -m app.cli supplier $File; exit $LASTEXITCODE }
    & $python -m app.cli setup
    if ($LASTEXITCODE -eq 0) { Write-Host 'Now open /signup on your Render address, not on localhost.' -ForegroundColor Green }
}
finally { Pop-Location }
