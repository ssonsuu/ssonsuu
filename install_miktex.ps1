$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'setup_common.ps1')
function Find-Latex {
    $paths = @(Get-Command pdflatex.exe -All -ErrorAction SilentlyContinue | ForEach-Object Source)
    foreach ($root in @("$env:LOCALAPPDATA\Programs\MiKTeX", "$env:ProgramFiles\MiKTeX", "${env:ProgramFiles(x86)}\MiKTeX")) {
        $paths += Join-Path $root 'miktex\bin\x64\pdflatex.exe'
        $paths += Join-Path $root 'miktex\bin\pdflatex.exe'
    }
    foreach ($p in ($paths | Select-Object -Unique)) {
        if ($p -and (Test-Path -LiteralPath $p -PathType Leaf)) {
            try { & $p --version 2>$null | Out-Null; if ($LASTEXITCODE -eq 0) { return $p } } catch {}
        }
    }
    return $null
}
Refresh-Path
$latex = Find-Latex
if (-not $latex) {
    if (-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) { throw 'winget unavailable. Install MiKTeX manually, then retry.' }
    Invoke-Checked 'winget.exe' @('install','--id','MiKTeX.MiKTeX','--exact','--accept-package-agreements','--accept-source-agreements')
    Refresh-Path
    $latex = Find-Latex
}
if (-not $latex) { $latex = (Read-Host 'Full path to pdflatex.exe').Trim().Trim('"') }
if (-not (Test-Path -LiteralPath $latex -PathType Leaf)) { throw 'pdflatex.exe not found.' }
$dir = Split-Path $latex -Parent
Invoke-Checked $latex @('--version')
Add-UserPath $dir
$init = Join-Path $dir 'initexmf.exe'
if (Test-Path -LiteralPath $init -PathType Leaf) { Invoke-Checked $init @('--set-config-value=[MPM]AutoInstall=1') }
$work = Join-Path ([IO.Path]::GetTempPath()) ('mathgen-tex-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
try {
    @'
\documentclass{article}
\usepackage[a4paper,margin=1.27cm]{geometry}
\usepackage{amsmath,amssymb}
\begin{document}
$\displaystyle 3x^2-\frac{2}{3x}+5$
\end{document}
'@ | Set-Content -LiteralPath (Join-Path $work 'test.tex') -Encoding Ascii
    Push-Location $work
    try { Invoke-Checked $latex @('-interaction=nonstopmode','-halt-on-error','-no-shell-escape','test.tex') } finally { Pop-Location }
    if (-not (Test-Path -LiteralPath (Join-Path $work 'test.pdf') -PathType Leaf)) { throw 'LaTeX test PDF missing.' }
    Write-Host '[OK] LaTeX test PDF compiled.'
    Remove-Item -LiteralPath $work -Recurse -Force
} catch { Write-Host "LaTeX diagnostics retained: $work"; throw }
Notify-Environment
