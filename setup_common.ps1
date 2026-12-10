$ErrorActionPreference = 'Stop'
function Invoke-Checked([string]$Exe, [string[]]$Argv) {
    & $Exe @Argv | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "Command failed ($LASTEXITCODE): $Exe $Argv" }
}
function Refresh-Path {
    $env:Path = (@(($env:Path + ';' + [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')) -split ';' | Where-Object { $_ } | Select-Object -Unique)) -join ';'
}
function Add-UserPath([string]$Directory) {
    if (-not (Test-Path -LiteralPath $Directory -PathType Container)) { throw "Missing PATH directory: $Directory" }
    $dir = (Resolve-Path -LiteralPath $Directory).Path.TrimEnd('\')
    $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey('Environment')
    try {
        $old = [string]$key.GetValue('Path','',[Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
        $kind = [Microsoft.Win32.RegistryValueKind]::ExpandString
        if ($key.GetValueNames() -contains 'Path') { $kind = $key.GetValueKind('Path') }
        $rest = @($old -split ';' | Where-Object { $_ -and [Environment]::ExpandEnvironmentVariables($_.Trim().Trim('"')).TrimEnd('\') -ne $dir })
        $key.SetValue('Path', ((@($dir) + $rest) -join ';'), $kind)
        $saved = [string]$key.GetValue('Path')
        if (($saved -split ';') -notcontains $dir) { throw "PATH write verification failed: $dir" }
    } finally { $key.Dispose() }
    $env:Path = (@($dir) + @($env:Path -split ';' | Where-Object { $_ -and $_.Trim().TrimEnd('\') -ne $dir })) -join ';'
    Write-Host "[PATH SAVED] $dir"
}
function Notify-Environment {
    try {
        if (-not ('MathGenerator.EnvNotify' -as [type])) {
            Add-Type -Namespace MathGenerator -Name EnvNotify -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("user32.dll", CharSet=System.Runtime.InteropServices.CharSet.Unicode, SetLastError=true)]
public static extern System.IntPtr SendMessageTimeout(System.IntPtr hWnd, uint Msg, System.UIntPtr wParam, string lParam, uint flags, uint timeout, out System.UIntPtr result);
'@
        }
        $result = [UIntPtr]::Zero
        [void][MathGenerator.EnvNotify]::SendMessageTimeout([IntPtr]0xffff,0x1a,[UIntPtr]::Zero,'Environment',2,2000,[ref]$result)
    } catch { Write-Warning 'Restart Windows Explorer or sign out to refresh environment variables.' }
}
function Get-PythonInfo([string]$Exe) {
    if (-not $Exe -or $Exe -like '*\WindowsApps\*' -or -not (Test-Path -LiteralPath $Exe -PathType Leaf)) { return $null }
    try {
        $raw = & $Exe (Join-Path $PSScriptRoot 'environment_probe.py') 2>$null
        if ($LASTEXITCODE -ne 0) { return $null }
        $info = ($raw -join "`n") | ConvertFrom-Json
        if ($info.version[0] -ne 3 -or $info.version[1] -lt 10) { return $null }
        return $info
    } catch { return $null }
}
function Find-Python {
    $candidates = @("$PSScriptRoot\.venv\Scripts\python.exe", "$PSScriptRoot\venv\Scripts\python.exe")
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        try { $candidates += @(& py -0p 2>$null | ForEach-Object { if ($_ -match '([A-Za-z]:\\.*python\.exe)\s*$') { $Matches[1] } }) } catch {}
    }
    $candidates += @(Get-Command python.exe -All -ErrorAction SilentlyContinue | ForEach-Object Source)
    foreach ($root in @("$env:LOCALAPPDATA\Python", "$env:LOCALAPPDATA\Programs\Python", $env:ProgramFiles, 'C:\')) {
        if ($root -and (Test-Path -LiteralPath $root)) { $candidates += @(Get-ChildItem -LiteralPath $root -Directory -Filter 'Python*' -ErrorAction SilentlyContinue | ForEach-Object { Join-Path $_.FullName 'python.exe' }) }
    }
    foreach ($reg in @('HKCU:\Software\Python','HKLM:\Software\Python','HKLM:\Software\WOW6432Node\Python')) {
        if (Test-Path $reg) { $candidates += @(Get-ChildItem $reg -Recurse -ErrorAction SilentlyContinue | Where-Object PSChildName -eq 'InstallPath' | ForEach-Object { $p=$_.GetValue('ExecutablePath'); if ($p) { $p } elseif ($_.GetValue('')) { Join-Path ($_.GetValue('')) 'python.exe' } }) }
    }
    foreach ($p in ($candidates | Select-Object -Unique)) { $info = Get-PythonInfo $p; if ($info) { return $info } }
    return $null
}
