# YiStarLine Account - dedicated data volume helper (ASCII only on purpose:
# Windows PowerShell 5.1 reads BOM-less files as ANSI, so non-ASCII text breaks parsing).
#
# Goal: keep account data on a separate volume so reinstalling Windows (which wipes C:)
#       does not lose it. A directory junction keeps the old %USERPROFILE% path working.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File run\datadrive.ps1 -Status
#   powershell -ExecutionPolicy Bypass -File run\datadrive.ps1 -Auto
#   powershell -ExecutionPolicy Bypass -File run\datadrive.ps1 -Target D:\YiStarLine
#   powershell -ExecutionPolicy Bypass -File run\datadrive.ps1 -CreateVolume -SizeGB 20 -Confirm
#   powershell -ExecutionPolicy Bypass -File run\datadrive.ps1 -Relink
#
param(
    [switch]$Status,
    [switch]$Auto,
    [switch]$CreateVolume,
    [switch]$Relink,
    [switch]$Confirm,
    [switch]$WhatIfPlan,
    [int]$SizeGB = 20,
    [string]$Target,
    [string]$DataPath = (Join-Path $env:USERPROFILE 'YiStarLineAccount')
)

$ErrorActionPreference = 'Stop'
$logDir = Join-Path (Split-Path -Parent $PSScriptRoot) 'data'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$transcript = Join-Path $logDir 'datadrive.log'
try { Start-Transcript -Path $transcript -Append | Out-Null } catch { }
$VolumeLabel = 'YiStarLine'
$MinFreeGB = 10
$SystemLetter = $env:SystemDrive.TrimEnd(':')

function Write-Step([string]$text) { Write-Host "  $text" }

function Get-DataLink {
    $item = Get-Item -LiteralPath $DataPath -Force -ErrorAction SilentlyContinue
    if ($null -eq $item) { return $null }
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        return $item.Target
    }
    return $null
}

function Show-Status {
    Write-Host ''
    Write-Host 'YiStarLine data location'
    Write-Host '------------------------'
    Write-Host "  Path : $DataPath"
    $link = Get-DataLink
    if ($link) {
        Write-Host "  Type : junction -> $link" -ForegroundColor Green
    } elseif (Test-Path -LiteralPath $DataPath) {
        Write-Host '  Type : plain folder (still on the system drive)' -ForegroundColor Yellow
    } else {
        Write-Host '  Type : not created yet' -ForegroundColor Yellow
    }
    Write-Host ''
    Write-Host '  Volumes:'
    Get-Volume | Where-Object { $_.DriveLetter -and $_.DriveType -eq 'Fixed' } | ForEach-Object {
        $sys = $_.DriveLetter -eq $SystemLetter
        Write-Host ("    {0}:  {1,-10} free {2,6:N1} GB {3}" -f $_.DriveLetter, $_.FileSystemLabel,
            ($_.SizeRemaining / 1GB), $(if ($sys) { '(system)' } else { '' }))
    }
    $candidates = @(Get-Volume | Where-Object {
            $_.DriveLetter -and $_.DriveType -eq 'Fixed' -and
            $_.DriveLetter -ne $SystemLetter -and
            ($_.SizeRemaining / 1GB) -ge $MinFreeGB
        })
    Write-Host ''
    if ($candidates.Count -gt 0) {
        Write-Host ("  Suggestion: -Auto moves data to {0}:\YiStarLine\Account" -f $candidates[0].DriveLetter) -ForegroundColor Green
    } else {
        Write-Host '  No non-system volume available.' -ForegroundColor Yellow
        Write-Host '  Use -CreateVolume -SizeGB 20 -Confirm (needs administrator) or -Target <path>.'
    }
    Write-Host ''
}

function Stop-Yaua {
    Get-Process 'YiStarLine Account Unified App' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -like '*server.py*' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Milliseconds 800
}

function Test-IsAdmin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($id)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Move-Data([string]$destination) {
    $destination = [IO.Path]::GetFullPath($destination)
    $source = $DataPath
    $link = Get-DataLink
    if ($link -and ([IO.Path]::GetFullPath($link) -eq $destination)) {
        Write-Host '  Already linked to that location.' -ForegroundColor Green
        return
    }

    Write-Host "  From : $source"
    Write-Host "  To   : $destination"
    if (Test-Path -LiteralPath $source) {
        $allFiles = @(Get-ChildItem -LiteralPath $source -Recurse -File -ErrorAction SilentlyContinue)
        $totalMb = 0
        if ($allFiles.Count -gt 0) {
            $totalMb = ($allFiles | Measure-Object -Property Length -Sum).Sum / 1MB
        }
        Write-Host ("  Files: {0}, {1:N1} MB" -f $allFiles.Count, $totalMb)
    }
    if ($WhatIfPlan) {
        Write-Host '  [dry run] would stop the app, copy data, rename old folder, create junction.' -ForegroundColor Cyan
        return
    }

    Stop-Yaua
    New-Item -ItemType Directory -Force -Path $destination | Out-Null

    if (Test-Path -LiteralPath $source) {
        Write-Step 'Copying data (robocopy /MIR)...'
        $rc = Start-Process -FilePath 'robocopy.exe' -ArgumentList @(
            $source, $destination, '/MIR', '/COPY:DAT', '/R:2', '/W:2', '/NFL', '/NDL', '/NJH', '/NJS'
        ) -Wait -PassThru -WindowStyle Hidden
        if ($rc.ExitCode -ge 8) {
            throw "robocopy failed with exit code $($rc.ExitCode). Nothing was moved."
        }
        $srcCount = (Get-ChildItem -LiteralPath $source -Recurse -File | Measure-Object).Count
        $dstCount = (Get-ChildItem -LiteralPath $destination -Recurse -File | Measure-Object).Count
        Write-Host "  Verify: source $srcCount files, target $dstCount files"
        if ($srcCount -ne $dstCount) {
            throw 'File count mismatch, aborted. Original folder is untouched.'
        }
        try { Stop-Transcript | Out-Null } catch { }
        $backup = "$source.bak-" + (Get-Date -Format 'yyyyMMddHHmmss')
        Write-Step "Keeping a backup copy at $backup"
        Rename-Item -LiteralPath $source -NewName (Split-Path -Leaf $backup)
    } else {
        Write-Step 'Source folder missing, creating junction only.'
    }

    Write-Step 'Creating directory junction so the old path keeps working...'
    New-Item -ItemType Junction -Path $source -Target $destination | Out-Null
    Write-Host ''
    try { Start-Transcript -Path $transcript -Append | Out-Null } catch { }
    Write-Host "  Done: $source  ->  $destination" -ForegroundColor Green
    Write-Host '  After reinstalling Windows, run -Relink to restore the junction.'
}

function New-YauaVolume {
    if (-not (Test-IsAdmin)) {
        throw 'Creating a partition needs administrator rights. Re-run PowerShell as administrator.'
    }
    $partition = Get-Partition -DriveLetter $SystemLetter
    $needed = [uint64]$SizeGB * 1GB
    $supported = Get-PartitionSupportedSize -DiskNumber $partition.DiskNumber -PartitionNumber $partition.PartitionNumber
    $maxShrink = $partition.Size - $supported.SizeMin
    if ($maxShrink -lt $needed) {
        throw ("The system partition can only shrink by {0:N1} GB, not enough for a {1} GB volume." -f ($maxShrink / 1GB), $SizeGB)
    }
    if (-not $Confirm) {
        throw ("About to shrink C: by {0} GB and create volume '{1}'. Re-run with -Confirm." -f $SizeGB, $VolumeLabel)
    }

    Write-Step "Shrinking the system partition by $SizeGB GB..."
    Resize-Partition -DiskNumber $partition.DiskNumber -PartitionNumber $partition.PartitionNumber `
        -Size ($partition.Size - $needed)

    Write-Step 'Creating and formatting the new partition...'
    $newPart = New-Partition -DiskNumber $partition.DiskNumber -UseMaximumSize -AssignDriveLetter
    Format-Volume -Partition $newPart -FileSystem NTFS -NewFileSystemLabel $VolumeLabel -Confirm:$false | Out-Null
    $letter = (Get-Partition -PartitionNumber $newPart.PartitionNumber -DiskNumber $newPart.DiskNumber).DriveLetter
    Write-Host "  New volume: $letter`: ($VolumeLabel)" -ForegroundColor Green
    return "$letter`:\"
}

function Ensure-SavesFolder([string]$root) {
    # 产品存档统一放在 <卷>\YiStarLine\saves\<产品>，重装系统后保留
    $saves = Join-Path $root 'saves'
    New-Item -ItemType Directory -Force -Path $saves | Out-Null
    Write-Host "  Saves folder: $saves" -ForegroundColor DarkGray
}

function Find-YauaVolume {
    $found = Get-Volume | Where-Object {
        $_.DriveLetter -and $_.DriveType -eq 'Fixed' -and
        $_.DriveLetter -ne $SystemLetter -and
        $_.FileSystemLabel -eq $VolumeLabel
    } | Select-Object -First 1
    if ($found) { return "$($found.DriveLetter):\" }
    return $null
}

$script:ErrorFile = Join-Path (Split-Path -Parent $PSScriptRoot) 'data\datadrive-error.log'
trap {
    $detail = ($_ | Out-String) + "`n" + (Get-Date).ToString('yyyy-MM-dd HH:mm:ss')
    try { $detail | Out-File -FilePath $script:ErrorFile -Append -Encoding utf8 } catch { }
    Write-Host $detail -ForegroundColor Red
    exit 1
}

if ($Status) {
    Show-Status
    return
}

if ($Relink) {
    $root = Find-YauaVolume
    if (-not $root) {
        throw "No volume labelled '$VolumeLabel' found, cannot relink."
    }
    Move-Data (Join-Path $root 'Account')
    Ensure-SavesFolder $root
    return
}

if ($CreateVolume) {
    $root = New-YauaVolume
    Move-Data (Join-Path $root 'Account')
    Ensure-SavesFolder $root
    return
}

if ($Auto) {
    $root = Find-YauaVolume
    if (-not $root) {
        $candidates = @(Get-Volume | Where-Object {
                $_.DriveLetter -and $_.DriveType -eq 'Fixed' -and
                $_.DriveLetter -ne $SystemLetter -and
                ($_.SizeRemaining / 1GB) -ge $MinFreeGB
            })
        if ($candidates.Count -eq 0) {
            Write-Host 'No non-system volume available.' -ForegroundColor Yellow
            Write-Host 'Use -CreateVolume -SizeGB 20 -Confirm (admin) or -Target <path>.'
            return
        }
        $root = "$($candidates[0].DriveLetter):\"
    }
    Move-Data (Join-Path $root 'YiStarLine\Account')
    Ensure-SavesFolder (Join-Path $root 'YiStarLine')
    return
}

if ($Target) {
    Move-Data $Target
    return
}

Show-Status
Write-Host 'Options:'
Write-Host '  -Status                            show current location and volumes'
Write-Host '  -Auto                              move data to a non-system volume'
Write-Host '  -Target D:\YiStarLine              move data to a given folder'
Write-Host '  -CreateVolume -SizeGB 20 -Confirm  shrink C:, create volume, move data (admin)'
Write-Host '  -Relink                            re-attach an existing YiStarLine volume'
Write-Host ''
