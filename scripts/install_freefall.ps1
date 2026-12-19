# Installs freefall (github.com/walidboulanouar/freefall, MIT) for Taskey's desktop harness.
#
# freefall pins every dependency exactly, so it gets its own virtualenv and is never
# imported by Taskey - Taskey drives its command line. Pinned to the commit Taskey
# was tested against; change FreefallCommit deliberately.
#
# Usage (from the repo root):  pwsh scripts/install_freefall.ps1
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
Set-Location (Split-Path $PSScriptRoot)

$FreefallCommit = '67d3757'
$Src = '.cache/freefall-src'
$Venv = '.cache/freefall-venv'

New-Item -ItemType Directory -Force .cache | Out-Null
if (!(Test-Path "$Src/.git")) {
    git clone https://github.com/walidboulanouar/freefall $Src
}
git -C $Src fetch --quiet origin
git -C $Src checkout --quiet $FreefallCommit

if (!(Test-Path "$Venv/Scripts/python.exe")) {
    uv venv --python 3.12 $Venv
}
uv pip install --python "$Venv/Scripts/python.exe" -e $Src

& "$Venv/Scripts/freefall.exe" --version
Write-Host ''
Write-Host 'freefall installed. Taskey uses it with your local Ollama model (ollama:qwen3.5:4b).'
Write-Host 'Make sure Ollama is running and the model is pulled:  ollama pull qwen3.5:4b'
