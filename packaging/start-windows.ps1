$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot)
$slot = Join-Path $env:LOCALAPPDATA "Cutroom\runtime-1"
if ($env:CUTROOM_RUNTIME) { $slot = $env:CUTROOM_RUNTIME }
$python = Join-Path $slot 'venv\Scripts\python.exe'
$ready = Join-Path $slot 'ready-1'
New-Item -ItemType Directory -Force $slot | Out-Null
if (!(Test-Path $python) -or !(Test-Path $ready)) {
    $cmd = Get-Command uv -ErrorAction SilentlyContinue
    if ($cmd) { $runner = $cmd.Source }
    else {
        $runner = Join-Path $slot 'uv.exe'
        if (!(Test-Path $runner)) {
            $archive = Join-Path $slot 'uv.zip'
            Invoke-WebRequest -UseBasicParsing 'https://github.com/astral-sh/uv/releases/download/0.13.12/uv-x86_64-pc-windows-msvc.zip' -OutFile $archive
            if ((Get-FileHash $archive -Algorithm SHA256).Hash.ToLower() -ne '12c4aa5774d2924cbc8b9b7a6b351951f9dfc5d7f11995742ed558434114bd1d') { throw 'uv download checksum mismatch' }
            Expand-Archive -Path $archive -DestinationPath $slot -Force
            Remove-Item $archive
        }
    }
    & $runner venv --allow-existing --python 3.12 (Join-Path $slot 'venv')
    if ($LASTEXITCODE) { throw 'Python setup failed' }
    & $runner pip install --python $python -r requirements.txt
    if ($LASTEXITCODE) { throw 'Dependency setup failed' }
    New-Item -ItemType File -Force $ready | Out-Null
}
& $python tools/model.py
if ($LASTEXITCODE) { throw 'Model setup failed' }
& $python run_cutroom.py @args
exit $LASTEXITCODE
