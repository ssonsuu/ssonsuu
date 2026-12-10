param([switch]$SkipLatex)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
. (Join-Path $PSScriptRoot 'setup_common.ps1')
try {
    Write-Host '[1/5] Locate existing Python (no Python download)'
    Refresh-Path
    $info = Find-Python
    if (-not $info) { $info = Get-PythonInfo ((Read-Host 'Full path to existing python.exe').Trim().Trim('"')) }
    if (-not $info) { throw 'Existing Python 3.10+ with tkinter is required.' }
    $base = Get-PythonInfo $info.base_executable
    if (-not $base) { throw 'Base interpreter is unavailable.' }
    Invoke-Checked $base.executable @('-c','import tkinter')
    Write-Host '[2/5] Configure base Python and pip'
    Invoke-Checked $base.executable @('-m','ensurepip','--upgrade','--default-pip')
    $scripts = $base.scripts
    $pip = Join-Path $scripts 'pip.exe'
    if (-not (Test-Path -LiteralPath $pip -PathType Leaf)) {
        $userPip = Join-Path $base.user_scripts 'pip.exe'
        if (Test-Path -LiteralPath $userPip -PathType Leaf) { $scripts = $base.user_scripts; $pip = $userPip }
        else {
            Invoke-Checked $base.executable @('-m','pip','install','--force-reinstall','pip')
            if (-not (Test-Path -LiteralPath $pip -PathType Leaf) -and (Test-Path -LiteralPath $userPip -PathType Leaf)) { $scripts = $base.user_scripts; $pip = $userPip }
        }
    }
    if (-not (Test-Path -LiteralPath $pip -PathType Leaf)) { throw 'pip.exe missing after repair.' }
    Invoke-Checked $pip @('--version')
    Add-UserPath $scripts
    Add-UserPath (Split-Path $base.executable -Parent)
    Write-Host '[3/5] Create or reuse project virtual environment'
    $venvDir = Join-Path $PSScriptRoot '.venv'
    $venv = Join-Path $venvDir 'Scripts\python.exe'
    $vi = Get-PythonInfo $venv
    if (-not $vi -or -not $vi.is_venv) {
        if (Test-Path -LiteralPath $venvDir) {
            $backup = "$venvDir.backup-$(Get-Date -Format yyyyMMdd-HHmmss)-$PID"
            Move-Item -LiteralPath $venvDir -Destination $backup
            Write-Host "Old virtual environment preserved: $backup"
        }
        Invoke-Checked $base.executable @('-m','venv',$venvDir)
    }
    Invoke-Checked $venv @('-m','ensurepip','--upgrade','--default-pip')
    Invoke-Checked $venv @('-m','pip','install','-r',(Join-Path $PSScriptRoot 'requirements.txt'))
    Invoke-Checked $venv @('-m','pip','check')
    Invoke-Checked $venv @('-c','import tkinter; import sympy')
    Write-Host '[4/5] Configure LaTeX'
    if (-not $SkipLatex) { & (Join-Path $PSScriptRoot 'install_miktex.ps1') }
    else { Write-Host 'LaTeX setup skipped by request.' }
    Write-Host '[5/5] Verify environment'
    Invoke-Checked $base.executable @('--version')
    Invoke-Checked $venv @('-m','pip','--version')
    Notify-Environment
    Write-Host "Project interpreter: $venv"
    Write-Host 'Setup completed. Restart PyCharm and select the project interpreter.' -ForegroundColor Green
    exit 0
} catch { Write-Host $_ -ForegroundColor Red; exit 1 }
