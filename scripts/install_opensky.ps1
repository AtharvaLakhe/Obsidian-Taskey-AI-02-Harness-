# Requires Git and Node.js 24 on PATH. Installs the pinned source, without Electron.
[CmdletBinding()]
param([switch]$InstalledTaskey)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$commit = '2edeca4f0b0248a52079bfbd8d8dca235ce1af23'
$root = if ($InstalledTaskey) { Join-Path $env:LOCALAPPDATA 'Taskey' } else { Split-Path $PSScriptRoot }
$destination = Join-Path $root '.cache/opensky'

if (!(Test-Path -LiteralPath $destination)) {
    git clone --depth 1 --branch v0.9.2 https://github.com/saadkamal/opensky.git $destination
}
if ((git -C $destination rev-parse HEAD) -ne $commit -or (git -C $destination status --porcelain)) {
    throw "Expected a clean Opensky v0.9.2 checkout at $destination."
}

Push-Location -LiteralPath $destination
try {
    node scripts/check-lockfile.js
    npm ci --omit=dev --ignore-scripts
    node -e "if (typeof require('./app/vercel.js').CustomGateway !== 'function') process.exit(1)"
} finally {
    Pop-Location
}
