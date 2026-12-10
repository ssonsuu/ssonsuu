$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
. (Join-Path $PSScriptRoot 'setup_common.ps1')
try {
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    $info = Get-PythonInfo $python
    if (-not $info -or -not $info.is_venv) { throw 'Run setup.cmd first to create the project environment.' }
    Invoke-Checked $python @('-m','pip','install','-r','requirements.txt','-r','requirements-build.txt')
    Invoke-Checked $python @('-m','pip','check')
    Invoke-Checked $python @('-m','py_compile','question_generator_v18.py','expansion_generator.py','number_domain.py')
    Invoke-Checked $python @('smoke_test.py')
    $stage = Join-Path $PSScriptRoot ('build\stage-' + [guid]::NewGuid().ToString('N'))
    $dist = Join-Path $stage 'dist'
    New-Item -ItemType Directory -Path $dist -Force | Out-Null
    foreach ($app in @(@{Name='MathGenerator';Script='question_generator_v18.py'})) {
        Invoke-Checked $python @('-m','PyInstaller','--clean','--noconfirm','--onefile','--windowed','--name',$app.Name,'--distpath',$dist,'--workpath',(Join-Path $stage 'work'),'--specpath',$stage,(Join-Path $PSScriptRoot $app.Script))
        $exe = Get-Item -LiteralPath (Join-Path $dist ($app.Name + '.exe'))
        if ($exe.Length -lt 1024) { throw "Invalid build output: $($exe.FullName)" }
    }
    foreach ($file in @('install_miktex.cmd','install_miktex.ps1','setup_common.ps1','README-release.md')) { Copy-Item -LiteralPath (Join-Path $PSScriptRoot $file) -Destination $dist }
    foreach ($file in @('question_generator_presets.json','question_generator_question_presets.json')) {
        if (Test-Path -LiteralPath $file) { Copy-Item -LiteralPath $file -Destination $dist }
    }
    $out = Join-Path $PSScriptRoot 'dist'
    # Keep previous release (including user's presets) intact if build fails.
    if (Test-Path -LiteralPath $out) { Move-Item -LiteralPath $out -Destination (Join-Path $stage 'previous-dist') }
    try { Move-Item -LiteralPath $dist -Destination $out } catch {
        if ((Test-Path -LiteralPath (Join-Path $stage 'previous-dist')) -and -not (Test-Path -LiteralPath $out)) { Move-Item -LiteralPath (Join-Path $stage 'previous-dist') -Destination $out }; throw
    }
    $release = Join-Path $PSScriptRoot 'release'
    New-Item -ItemType Directory -Path $release -Force | Out-Null
    $zip = Join-Path $release ('MathGenerator-' + (Get-Date -Format yyyyMMdd-HHmmss) + "-$PID.zip")
    Compress-Archive -Path (Join-Path $out '*') -DestinationPath $zip -ErrorAction Stop
    Write-Host "Release: $zip" -ForegroundColor Green
    Write-Host "EXE: $out"
    Write-Host 'Previous dist, if any, is preserved under build/stage-*/previous-dist.'
    exit 0
} catch { Write-Host $_ -ForegroundColor Red; exit 1 }
