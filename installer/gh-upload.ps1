$ErrorActionPreference = 'Stop'
$root = 'C:\Users\Ystar\YiStarLineAccount'
$token = (gh auth token).Trim()
$headers = @{
    Authorization = "token $token"
    Accept        = 'application/vnd.github+json'
    'User-Agent'  = 'yaua-upload'
}
$repo = 'STDEgood/YiStarLineAccount'
$api = "https://api.github.com/repos/$repo"

# 空仓库需要先有提交，Git Data API 才能创建 blob
try {
    $null = Invoke-RestMethod -Method Get -Uri "$api/git/ref/heads/main" -Headers $headers -ErrorAction Stop
} catch {
    $seed = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes("# YiStarLine Account Unified App`n"))
    $seedBody = @{ message = 'init'; content = $seed } | ConvertTo-Json -Compress
    $null = Invoke-RestMethod -Method Put -Uri "$api/contents/README.md" -Headers $headers -Body $seedBody -ContentType 'application/json'
    Write-Host 'bootstrapped empty repository'
}

$files = git -C $root ls-files
Write-Host "uploading $($files.Count) files"

$tree = New-Object System.Collections.ArrayList
$index = 0
foreach ($file in $files) {
    $index++
    $full = Join-Path $root $file
    $bytes = [System.IO.File]::ReadAllBytes($full)
    $body = @{ content = [Convert]::ToBase64String($bytes); encoding = 'base64' } | ConvertTo-Json -Compress
    $blob = Invoke-RestMethod -Method Post -Uri "$api/git/blobs" -Headers $headers -Body $body -ContentType 'application/json'
    [void]$tree.Add(@{
        path = ($file -replace '\\', '/')
        mode = '100644'
        type = 'blob'
        sha  = $blob.sha
    })
    Write-Host ("[{0}/{1}] {2}" -f $index, $files.Count, $file)
}

$treeBody = @{ tree = $tree.ToArray() } | ConvertTo-Json -Depth 6 -Compress
$newTree = Invoke-RestMethod -Method Post -Uri "$api/git/trees" -Headers $headers -Body $treeBody -ContentType 'application/json'
Write-Host "tree: $($newTree.sha)"

$message = @"
YiStarLine Account Unified App 1.2.0

- offline local SSO with OAuth-style ticket/token protocol
- Windows desktop client (WinForms + WebView2 shell, tray, autostart)
- Android app (WebView shell, JS backend, adaptive icon, safe-area layout)
- manager UI: account chooser, consent screen, signed-in apps, developer gate
- YiStarLine Protect: app codes, publisher identity, compliance declarations
- app-code first-use authorization without sharing secrets
- offline setup package builder (zip + self-extracting exe)
"@
$commitBody = @{ message = $message; tree = $newTree.sha } | ConvertTo-Json -Compress
$commit = Invoke-RestMethod -Method Post -Uri "$api/git/commits" -Headers $headers -Body $commitBody -ContentType 'application/json'
Write-Host "commit: $($commit.sha)"

$refBody = @{ sha = $commit.sha; force = $true } | ConvertTo-Json -Compress
try {
    $null = Invoke-RestMethod -Method Patch -Uri "$api/git/refs/heads/main" -Headers $headers -Body $refBody -ContentType 'application/json'
} catch {
    $createBody = @{ ref = 'refs/heads/main'; sha = $commit.sha } | ConvertTo-Json -Compress
    $null = Invoke-RestMethod -Method Post -Uri "$api/git/refs" -Headers $headers -Body $createBody -ContentType 'application/json'
}
Write-Host "pushed: https://github.com/$repo"
