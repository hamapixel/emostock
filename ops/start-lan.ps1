# Start the secure LAN deployment on Windows (no Internet downloads by default).
[CmdletBinding()]
param(
    [ValidateNotNullOrEmpty()]
    [string]$InterfaceAlias = 'Wi-Fi',
    [string]$LanIp,
    [ValidateRange(1, 65535)]
    [int]$HttpsPort = 8443,
    [switch]$Build
)

$ErrorActionPreference = 'Stop'

# Use only an address actually assigned to the selected adapter. Never bind all interfaces.
$addresses = @(
    Get-NetIPAddress -InterfaceAlias $InterfaceAlias -AddressFamily IPv4 -AddressState Preferred -ErrorAction Stop |
        Where-Object {
            $_.InterfaceAlias -eq $InterfaceAlias -and
            -not $_.SkipAsSource -and
            $_.IPAddress -notmatch '^(127\.|169\.254\.|0\.)'
        } |
        Select-Object -ExpandProperty IPAddress -Unique
)
if ($addresses.Count -eq 0) {
    throw "Aucune IPv4 utilisable sur '$InterfaceAlias'. Connectez le PC au reseau local."
}
if ($LanIp) {
    if ($LanIp -notin $addresses) {
        throw "L'adresse $LanIp n'est pas affectee a '$InterfaceAlias'. Adresses: $($addresses -join ', ')."
    }
} elseif ($addresses.Count -eq 1) {
    $LanIp = $addresses[0]
} else {
    throw "Plusieurs IPv4 sur '$InterfaceAlias': $($addresses -join ', '). Relancez avec -LanIp."
}

Get-Command docker -ErrorAction Stop | Out-Null
& docker info --format '{{.ServerVersion}}' | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "Docker Desktop n'est pas disponible. Demarrez-le et reessayez."
}

# Current PowerShell process only: do not rewrite .env or its secrets.
$env:LAN_IP = $LanIp
$env:LAN_HTTPS_PORT = [string]$HttpsPort
$env:DJANGO_PROD_ALLOWED_HOSTS = "localhost,127.0.0.1,backend,$LanIp"
$env:DJANGO_PROD_CSRF_ORIGINS = "https://localhost:$HttpsPort,https://$($LanIp):$HttpsPort"

$composeArgs = @('-f', 'compose.production.yaml', '-f', 'compose.lan-secure.yaml')
$modeArgs = if ($Build) { @('--build', '--pull', 'missing') } else { @('--no-build', '--pull', 'never') }

Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    Write-Host "EMOSTOCK - IP $LanIp ($InterfaceAlias)"
    Write-Host 'Utilisez uniquement un reseau local prive de confiance.'
    & docker compose @composeArgs config --quiet
    if ($LASTEXITCODE -ne 0) { throw "Configuration Compose invalide. Verifiez .env et Docker Compose." }

    & docker compose @composeArgs up -d --wait --wait-timeout 240 --remove-orphans @modeArgs
    if ($LASTEXITCODE -ne 0) {
        & docker compose @composeArgs ps
        throw "Demarrage incomplet. Verifiez les logs Compose. Pour une premiere installation ou mise a jour, utiliser -Build avec Internet. Ne supprimez pas les volumes."
    }

    & docker compose @composeArgs exec -T gateway caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
    if ($LASTEXITCODE -ne 0) { throw "Configuration Caddy invalide. Verifiez les logs gateway." }

    & docker compose @composeArgs ps
    if ($LASTEXITCODE -ne 0) { throw "Impossible de verifier les conteneurs." }

    Write-Host ''
    Write-Host "PC serveur : https://localhost:$HttpsPort"
    Write-Host "Autres appareils : https://$($LanIp):$HttpsPort"
    Write-Host 'Verifiez le certificat HTTPS et la connexion sur les appareils. Si IP change, relancez ce script et utilisez la nouvelle adresse.'
} finally {
    Pop-Location
}
