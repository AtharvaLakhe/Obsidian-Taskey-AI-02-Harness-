[CmdletBinding()]
param(
    [switch]$LocalOnly,
    [string]$Python = ".venv/Scripts/python.exe"
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
Set-Location (Split-Path $PSScriptRoot)
$version = & $python -c "import sys; sys.path.insert(0,'backend'); from services.updates import VERSION;print(VERSION)"
$compiler = '.cache/inno/tools/ISCC.exe'
if (!(Test-Path $compiler)) {
    New-Item -ItemType Directory -Force .cache | Out-Null
    Invoke-WebRequest 'https://api.nuget.org/v3-flatcontainer/tools.innosetup/6.7.3/tools.innosetup.6.7.3.nupkg' -OutFile .cache/inno.zip
    if ((Get-FileHash .cache/inno.zip).Hash -ne 'F780898E402FF80612CC8D9FCB8C6E02932BD1CB4C900FFDAA31F9341CFB49F4') { throw "Unexpected compiler archive" }
    Expand-Archive .cache/inno.zip -DestinationPath .cache/inno
}
Copy-Item frontend/node_modules/@fontsource-variable/dm-sans/LICENSE frontend/public/DM-Sans-LICENSE.txt
Copy-Item frontend/node_modules/@fontsource-variable/fraunces/LICENSE frontend/public/Fraunces-LICENSE.txt
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
& $csc /nologo /target:winexe /platform:x64 /reference:System.Management.dll /out:.cache\CloseTaskey.exe release\CloseTaskey.cs
npm run build --prefix frontend
# freefall drives the desktop. It is frozen from its own virtualenv so its exactly
# pinned dependencies never mix with Taskey's, and ships next to Taskey.exe.
if (!(Test-Path .cache/freefall-venv/Scripts/python.exe)) { & pwsh scripts/install_freefall.ps1 }
uv pip install --python .cache/freefall-venv/Scripts/python.exe pyinstaller
& .cache/freefall-venv/Scripts/python.exe -m PyInstaller --noconfirm --console --name freefall --distpath .cache/dist --workpath .cache/build-freefall --specpath .cache --collect-all freefall --collect-submodules freefall --hidden-import win32api --hidden-import win32con --hidden-import pywintypes --hidden-import win32gui --hidden-import win32process release/freefall_entry.py
if ((& .cache/dist/freefall/freefall.exe --version) -notmatch '^freefall \d') { throw "Frozen freefall does not start" }
$workPath = if ($LocalOnly) { '.cache/build-local' } else { '.cache/build' }
& $python -m PyInstaller --noconfirm --windowed --name Taskey --icon ../release/taskey.ico --distpath .cache/dist --workpath $workPath --specpath .cache --paths backend --hidden-import PIL.ImageGrab --hidden-import win32crypt --hidden-import win32gui --hidden-import win32process --collect-data airportsdata --collect-submodules tiktoken_ext --add-data "../frontend/dist:web" --add-data "../backend/services/update.pub:services" backend/desktop.py
function Test-FrozenTaskey {
    param([string]$Manifest)
    $arguments = @('--self-test')
    if ($Manifest) { $arguments += $Manifest }
    $process = Start-Process -FilePath '.cache/dist/Taskey/Taskey.exe' -ArgumentList $arguments -WindowStyle Hidden -Wait -PassThru
    if ($process.ExitCode -ne 0) { throw 'Taskey frozen self-test failed. Check taskey-self-test.log.' }
}
Test-FrozenTaskey
if ($LocalOnly) {
    $installerDir = Join-Path (Get-Location) '.cache/local-installer'
    & $compiler /Qp "/DVersion=$version" "/O$installerDir" "/FTaskey-$version-OCR-Recovery-Setup" release/taskey.iss
    return
}

& $compiler /Qp "/DVersion=$version" release/taskey.iss
Copy-Item download/* release/public/
Copy-Item frontend/public/*-LICENSE.txt release/public/
Copy-Item frontend/public/art/positano.jpg,frontend/public/favicon.svg release/public/
Copy-Item frontend/node_modules/@fontsource-variable/fraunces/files/fraunces-latin-wght-normal.woff2 release/public/serif.woff2
Copy-Item frontend/node_modules/@fontsource-variable/dm-sans/files/dm-sans-latin-wght-normal.woff2 release/public/sans.woff2
& $python release/sign.py $version release/public
Test-FrozenTaskey 'release/public/latest.json'
