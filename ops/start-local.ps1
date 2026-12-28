# Start the secure PC-only deployment on Windows; no Wi-Fi, no downloads by default.
[CmdletBinding()]
param(
    [ValidateRange(1, 65535)]
    [int]$HttpsPort = 8443,
    [switch]$Build
)
$ErrorActionPreference = 'Stop'

Get-Command docker -ErrorAction Stop | Out-Null
& docker info --format '{{.ServerVersion}}' | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "Docker Desktop n'est pas disponible. Demarrez-le et reessayez."
}

# Current process only; keep secrets and existing persistent volumes.
$env:LOCAL_HTTPS_PORT = [string]$HttpsPort
$env:DJANGO_PROD_ALLOWED_HOSTS = 'localhost,127.0.0.1,backend'
$env:DJANGO_PROD_CSRF_ORIGINS = "https://localhost:$HttpsPort"
$composeArgs = @('-f', 'compose.production.yaml', '-f', 'compose.local-secure.yaml')
$modeArgs = if ($Build) { @('--build', '--pull', 'missing') } else { @('--no-build', '--pull', 'never') }

Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    & docker compose @composeArgs config --quiet
    if ($LASTEXITCODE -ne 0) { throw "Configuration Compose invalide. Verifiez .env et Docker Compose." }

    & docker compose @composeArgs up -d --wait --wait-timeout 240 --remove-orphans @modeArgs
    if ($LASTEXITCODE -ne 0) {
        & docker compose @composeArgs ps
        throw "Demarrage incomplet. Pour une premiere installation ou mise a jour, utiliser -Build avec Internet. Ne supprimez pas les volumes."
    }
    & docker compose @composeArgs exec -T gateway caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
    if ($LASTEXITCODE -ne 0) { throw "Configuration Caddy invalide. Verifiez les logs gateway." }

    & docker compose @composeArgs ps
    if ($LASTEXITCODE -ne 0) { throw "Impossible de verifier les conteneurs." }

    Write-Host ''
    Write-Host "EMOSTOCK sur ce PC : https://localhost:$HttpsPort"
    Write-Host "Le mode local ne depend ni du Wi-Fi ni d'Internet. Pour les autres appareils, utilisez start-lan.ps1."
    Write-Host 'Verifiez la confiance du certificat HTTPS local. Les services redemarrent avec Docker sauf arret manuel.'
} finally {
    Pop-Location
}
