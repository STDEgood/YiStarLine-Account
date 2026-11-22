# Launcher that asks for elevation (UAC) and writes everything to data\datadrive.log.
# ASCII only: Windows PowerShell 5.1 reads BOM-less files as ANSI.
param(
    [Parameter(Mandatory = $true)][ValidateSet('auto', 'create', 'relink')][string]$Mode,
    [int]$SizeGB = 20
)

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $PSScriptRoot
$script = Join-Path $PSScriptRoot 'datadrive.ps1'
$dataDir = Join-Path $here 'data'
$log = Join-Path $dataDir 'datadrive.log'

New-Item -ItemType Directory -Force -Path $dataDir | Out-Null
function Log([string]$line) {
    $stamp = (Get-Date).ToString('yyyy-MM-dd HH:mm:ss')
    "$stamp  $line" | Out-File -FilePath $log -Append -Encoding utf8
}

Log "---- elevate requested: mode=$Mode size=$SizeGB"
if (-not (Test-Path -LiteralPath $script)) {
    Log "ERROR: datadrive.ps1 not found at $script"
    throw "datadrive.ps1 not found"
}

$args = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-NoExit', '-File', "`"$script`"",
    '-DataPath', "`"$(Join-Path $env:USERPROFILE 'YiStarLineAccount')`"")
switch ($Mode) {
    'create' { $args += @('-CreateVolume', '-SizeGB', "$SizeGB", '-Confirm') }
    'relink' { $args += '-Relink' }
    default { $args += '-Auto' }
}
Log ("launching: powershell " + ($args -join ' '))

try {
    $proc = Start-Process -FilePath 'powershell.exe' -Verb RunAs -ArgumentList $args -PassThru -Wait
    Log "elevated process exited with code $($proc.ExitCode)"
} catch {
    Log "elevation failed: $($_.Exception.Message)"
    throw
}
