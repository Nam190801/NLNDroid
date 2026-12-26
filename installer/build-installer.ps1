param(
    [string]$Version = '',
    [string]$GithubRepo = ''
)

$ErrorActionPreference = 'Stop'

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$PywFile = Join-Path $ProjectRoot 'NLNDroid.pyw'
$UpdaterFile = Join-Path $ProjectRoot 'updater.py'
$BuildDir = Join-Path $ProjectRoot '.installer-build'
$OutDir = Join-Path $ProjectRoot 'dist-release'
$VersionFile = Join-Path $PSScriptRoot 'version_info.txt'
$IssFile = Join-Path $PSScriptRoot 'NLNDroid.iss'

$PywText = [System.IO.File]::ReadAllText($PywFile, [System.Text.Encoding]::UTF8)
if (-not $Version) {
    if ($PywText -match "APP_VERSION\s*=\s*'([^']+)'") {
        $Version = $Matches[1]
    } else {
        throw 'Khong doc duoc APP_VERSION trong NLNDroid.pyw'
    }
} else {
    $Version = $Version.Trim().TrimStart('v', 'V')
    $UpdatedPyw = [regex]::Replace($PywText, "APP_VERSION\s*=\s*'[^']+'", "APP_VERSION = '$Version'", 1)
    [System.IO.File]::WriteAllText($PywFile, $UpdatedPyw, (New-Object System.Text.UTF8Encoding($false)))
}

if ($GithubRepo) {
    $GithubRepo = $GithubRepo.Trim()
    if ($GithubRepo -notmatch '^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$') {
        throw "GithubRepo khong hop le (can dang owner/repo): $GithubRepo"
    }
    $UpdText = [System.IO.File]::ReadAllText($UpdaterFile, [System.Text.Encoding]::UTF8)
    $UpdatedUpd = [regex]::Replace($UpdText, "GITHUB_REPO\s*=\s*'[^']*'", "GITHUB_REPO = '$GithubRepo'", 1)
    [System.IO.File]::WriteAllText($UpdaterFile, $UpdatedUpd, (New-Object System.Text.UTF8Encoding($false)))
    $AppUrl = "https://github.com/$GithubRepo"
} else {
    $UpdText = [System.IO.File]::ReadAllText($UpdaterFile, [System.Text.Encoding]::UTF8)
    if ($UpdText -match "GITHUB_REPO\s*=\s*'([^']+)'") {
        $AppUrl = "https://github.com/$($Matches[1])"
    } else {
        $AppUrl = "https://github.com"
    }
}

$NumericParts = @([regex]::Matches($Version, '\d+') | ForEach-Object { [int]$_.Value })
while ($NumericParts.Count -lt 4) { $NumericParts += 0 }
$WinTuple = ($NumericParts[0..3] | ForEach-Object { [Math]::Min($_, 65535) })
$WinVerStr = ($WinTuple -join '.')
$WinVerPy = ($WinTuple -join ', ')

Write-Host "=== Dong goi NLNDroid v$Version (PE: $WinVerStr) | URL: $AppUrl ==="

$VersionContent = @"
# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=($WinVerPy),
    prodvers=($WinVerPy),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo(
      [
        StringTable(
          '040904B0',
          [
            StringStruct('CompanyName', 'Nguyen Nam'),
            StringStruct('FileDescription', 'NLNDroid'),
            StringStruct('FileVersion', '$Version'),
            StringStruct('InternalName', 'NLNDroid'),
            StringStruct('LegalCopyright', '© 2026 Nguyen Nam'),
            StringStruct('OriginalFilename', 'NLNDroid.exe'),
            StringStruct('ProductName', 'NLNDroid'),
            StringStruct('ProductVersion', '$Version'),
          ]
        )
      ]
    ),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@
[System.IO.File]::WriteAllText($VersionFile, $VersionContent, (New-Object System.Text.UTF8Encoding($false)))

# Ensure UTF-8 BOM for Inno Setup files so Vietnamese renders cleanly.
foreach ($BomFile in @((Join-Path $PSScriptRoot 'LICENSE_VI.txt'), (Join-Path $PSScriptRoot 'Vietnamese.isl'), $IssFile)) {
    $Bytes = [System.IO.File]::ReadAllBytes($BomFile)
    if ($Bytes.Length -lt 3 -or $Bytes[0] -ne 0xEF -or $Bytes[1] -ne 0xBB -or $Bytes[2] -ne 0xBF) {
        $WithBom = New-Object byte[] ($Bytes.Length + 3)
        $WithBom[0] = 0xEF; $WithBom[1] = 0xBB; $WithBom[2] = 0xBF
        [System.Array]::Copy($Bytes, 0, $WithBom, 3, $Bytes.Length)
        [System.IO.File]::WriteAllBytes($BomFile, $WithBom)
    }
}

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

Write-Host '=== 1. Build NLNDroid.exe voi PyInstaller ==='
Push-Location $ProjectRoot
try {
    python -m PyInstaller `
        --noconfirm `
        --clean `
        --onefile `
        --windowed `
        --noupx `
        --name NLNDroid `
        --icon (Join-Path $ProjectRoot 'NLNDroid.ico') `
        --version-file $VersionFile `
        --collect-data certifi `
        --hidden-import liquid_glass_ui `
        --hidden-import macro_engine `
        --hidden-import updater `
        --hidden-import analytics `
        --hidden-import android_setup `
        --hidden-import boot_model `
        --hidden-import proxy_bridge `
        --hidden-import radio `
        --collect-all webview `
        --collect-all clr_loader `
        --collect-all pythonnet `
        --add-data "$(Join-Path $ProjectRoot 'NLNDroid.ico');." `
        --add-data "$(Join-Path $ProjectRoot 'NLNDroid.png');." `
        --add-data "$(Join-Path $ProjectRoot 'NLNDroid-ui.png');." `
        --add-data "$(Join-Path $ProjectRoot 'NLNDroid-glow.png');." `
        --add-data "$(Join-Path $ProjectRoot 'README.md');." `
        --add-data "$(Join-Path $ProjectRoot 'LICENSE');." `
        --workpath (Join-Path $BuildDir 'work') `
        --specpath $BuildDir `
        --distpath $OutDir `
        (Join-Path $ProjectRoot 'NLNDroid.pyw')
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller that bai voi ma loi $LASTEXITCODE"
    }
} finally {
    Pop-Location
}

Write-Host '=== 2. Tim Inno Setup 6 (ISCC.exe) ==='
$IsccCandidates = @(
    (Get-Command ISCC.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
    (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'),
    'C:\Program Files (x86)\Inno Setup 6\ISCC.exe',
    'C:\Program Files\Inno Setup 6\ISCC.exe'
) | Where-Object { $_ -and (Test-Path $_) }

$Iscc = $IsccCandidates | Select-Object -First 1
if (-not $Iscc) {
    throw 'Khong tim thay ISCC.exe (Inno Setup 6). Cai bang: winget install JRSoftware.InnoSetup'
}
Write-Host "Su dung: $Iscc"

Write-Host '=== 3. Dong goi NLNDroid-Setup.exe ==='
& $Iscc "/DMyAppVersion=$Version" "/DMyAppWinVersion=$WinVerStr" "/DMyAppURL=$AppUrl" $IssFile
if ($LASTEXITCODE -ne 0) {
    throw "ISCC.exe that bai voi ma loi $LASTEXITCODE"
}

$SetupName = "NLNDroid-Setup-$Version.exe"
$SetupExe = Join-Path $OutDir $SetupName
$OutputExe = Join-Path $OutDir 'NLNDroid.exe'
$SetupHash = (Get-FileHash -Path $SetupExe -Algorithm SHA256).Hash.ToLowerInvariant()
$SumsPath = Join-Path $OutDir 'SHA256SUMS.txt'
[System.IO.File]::WriteAllText($SumsPath, "$SetupHash  $SetupName`n", (New-Object System.Text.UTF8Encoding($false)))

Write-Host '=== 4. Hoan tat & Thong tin tep ==='
foreach ($File in @($OutputExe, $SetupExe)) {
    $Item = Get-Item $File
    $Info = $Item.VersionInfo
    Write-Host ("{0} ({1:N2} MB) | Product={2} | Company={3} | Version={4} | Copyright={5}" -f `
        $Item.Name, ($Item.Length / 1MB), $Info.ProductName.Trim(), $Info.CompanyName.Trim(), $Info.ProductVersion.Trim(), $Info.LegalCopyright.Trim())
}
Write-Host "SHA-256 ($SetupName): $SetupHash"
Write-Host "SHA256SUMS: $SumsPath"
