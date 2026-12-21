<#
.SYNOPSIS
  Test du staging Windows (-StageOnly) avec de faux .exe (magic MZ).
  Ne prouve ni MSI, ni WiX, ni lancement GUI : seulement le renommage en
  noms visibles, les licences, le fragment WiX genere et les refus.
  A lancer sous Windows : pwsh packaging/windows/test-build-installer.ps1
#>
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Tmp = Join-Path ([System.IO.Path]::GetTempPath()) ("yourcut-test-" + $PID)
$script:pass = 0
function Ok([string]$Label) { $script:pass += 1; Write-Host "ok $($script:pass) - $Label" }
function Assert([bool]$Condition, [string]$Label) {
    if (-not $Condition) { throw "ECHEC test MSI YourCut: $Label" }
}

try {
    $artifacts = Join-Path $Tmp "artifacts"
    $out = Join-Path $Tmp "out"
    New-Item -ItemType Directory -Force -Path $artifacts, $out | Out-Null
    $identity = Get-Content -Raw -LiteralPath (Join-Path $Root "packaging\identity.json") |
        ConvertFrom-Json
    foreach ($module in $identity.modules) {
        foreach ($name in @([string]$module.ci_binary, ([string]$module.ci_binary) + "-cli")) {
            [System.IO.File]::WriteAllBytes((Join-Path $artifacts "$name.exe"),
                [byte[]](0x4D, 0x5A, 0x90, 0x00))
        }
    }

    & (Join-Path $PSScriptRoot "build-installer.ps1") -Version 0.1.0 `
        -ArtifactsDir $artifacts -OutDir $out -StageOnly | Out-Null
    $stage = Get-ChildItem -Directory -LiteralPath $out -Filter ".stage-*" |
        Select-Object -First 1
    Assert ($null -ne $stage) "dossier de staging absent"
    foreach ($exe in @("yourcut-montage.exe", "yourcut-montage-cli.exe",
                       "yourcut-effets.exe", "yourcut-effets-cli.exe",
                       "yourcut-audio.exe", "yourcut-audio-cli.exe")) {
        Assert (Test-Path -LiteralPath (Join-Path $stage.FullName $exe)) "exe manquant: $exe"
    }
    Ok "6 exe renommes en noms visibles"
    Assert (Test-Path -LiteralPath (Join-Path $stage.FullName "LICENSE")) "LICENSE absent"
    Assert (Test-Path -LiteralPath (Join-Path $stage.FullName "LICENSES\Apache-2.0.txt")) `
        "LICENSES/Apache-2.0.txt absent"
    Assert (Test-Path -LiteralPath (Join-Path $out "NON-SIGNE.txt")) "NON-SIGNE.txt absent"
    Ok "LICENSE + LICENSES/ + avertissement non signe"

    $fragment = Join-Path $stage.FullName "yourcut-extra.wxs"
    [xml]$xml = Get-Content -Raw -LiteralPath $fragment
    $ns = New-Object System.Xml.XmlNamespaceManager($xml.NameTable)
    $ns.AddNamespace("w", "http://wixtoolset.org/schemas/v4/wxs")
    $sources = $xml.SelectNodes("//w:File", $ns) |
        ForEach-Object { $_.GetAttribute("Source") }
    foreach ($exe in @("yourcut-effets.exe", "yourcut-audio-cli.exe")) {
        Assert ([bool]($sources | Where-Object { $_ -like "*$exe" })) "fragment sans $exe"
    }
    Assert ($null -ne $xml.SelectSingleNode("//w:FeatureRef[@Id='Main']", $ns)) `
        "fragment sans FeatureRef Main"
    Ok "fragment WiX genere lisible (XML, modules extra, FeatureRef)"

    # Refus : version non numerique.
    $refused = $false
    try {
        & (Join-Path $PSScriptRoot "build-installer.ps1") -Version "0.1.0-test" `
            -ArtifactsDir $artifacts -OutDir $out -StageOnly | Out-Null
    } catch { $refused = $true }
    Assert $refused "version non numerique acceptee"
    Ok "refus: version non numerique"

    # Refus : binaire manquant.
    Remove-Item -LiteralPath (Join-Path $artifacts "$($identity.modules[0].ci_binary)-cli.exe")
    $refused = $false
    try {
        & (Join-Path $PSScriptRoot "build-installer.ps1") -Version 0.1.0 `
            -ArtifactsDir $artifacts -OutDir $out -StageOnly | Out-Null
    } catch { $refused = $true }
    Assert $refused "binaire manquant accepte"
    Ok "refus: binaire manquant"

    Write-Host "OK test staging Windows YourCut: $($script:pass) assertions, faux exe seulement (pas de preuve MSI/WiX/GUI)"
} finally {
    if (Test-Path -LiteralPath $Tmp) { Remove-Item -Recurse -Force -LiteralPath $Tmp }
}
