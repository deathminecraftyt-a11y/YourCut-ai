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
    foreach ($exe in @("yourcut-montage.exe", "yourcut-effets.exe", "yourcut-audio.exe")) {
        Assert (Test-Path -LiteralPath (Join-Path $stage.FullName $exe)) "GUI manquant: $exe"
    }
    foreach ($exe in @("yourcut-montage-cli.exe", "yourcut-effets-cli.exe", "yourcut-audio-cli.exe")) {
        Assert (Test-Path -LiteralPath (Join-Path (Join-Path $stage.FullName "helpers") $exe)) "CLI helper prive manquant: $exe"
        Assert (-not (Test-Path -LiteralPath (Join-Path $stage.FullName $exe))) "CLI a la racine (PATH): $exe"
    }
    Ok "3 GUI a la racine, 3 CLI helpers prives dans helpers\\"
    Assert (Test-Path -LiteralPath (Join-Path $stage.FullName "LICENSE")) "LICENSE absent"
    Assert (Test-Path -LiteralPath (Join-Path $stage.FullName "NOTICE")) "NOTICE absent"
    Assert (Test-Path -LiteralPath (Join-Path $stage.FullName "THIRD-PARTY.md")) "THIRD-PARTY.md absent"
    Assert (Test-Path -LiteralPath (Join-Path $stage.FullName "LICENSES\Apache-2.0.txt")) `
        "LICENSES/Apache-2.0.txt absent"
    Assert (Test-Path -LiteralPath (Join-Path $out "NON-SIGNE.txt")) "NON-SIGNE.txt absent"
    Ok "LICENSE + NOTICE + THIRD-PARTY.md + LICENSES/ + avertissement non signe"
    # Contenu des 3 fichiers racine : hash embarque = hash depot (une
    # version perimee de LICENSE/NOTICE ne doit plus passer).
    foreach ($name in @("LICENSE", "NOTICE", "THIRD-PARTY.md")) {
        $staged = Join-Path $stage.FullName $name
        Assert ((Get-Item -LiteralPath $staged).Length -gt 0) "$name embarque vide"
        $hashDepot = (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $Root $name)).Hash
        $hashStage = (Get-FileHash -Algorithm SHA256 -LiteralPath $staged).Hash
        Assert ($hashStage -eq $hashDepot) "$name embarque different du depot (hash)"
    }
    Ok "LICENSE + NOTICE + THIRD-PARTY.md embarques identiques au depot (SHA256)"
    # Arbre LICENSES/ complet : meme comptage, meme liste relative et
    # meme hash fichier par fichier que le depot (un craft-libs
    # manquant ou perime doit faire echouer).
    $licensesDepot = Join-Path $Root "LICENSES"
    $licensesStage = Join-Path $stage.FullName "LICENSES"
    $relDepot = @(Get-ChildItem -Recurse -Force -File -LiteralPath $licensesDepot |
        ForEach-Object { $_.FullName.Substring($licensesDepot.Length).TrimStart('\', '/') } |
        Sort-Object)
    $relStage = @(Get-ChildItem -Recurse -Force -File -LiteralPath $licensesStage |
        ForEach-Object { $_.FullName.Substring($licensesStage.Length).TrimStart('\', '/') } |
        Sort-Object)
    Assert ($relStage.Count -eq $relDepot.Count) `
        "LICENSES/: $($relStage.Count) fichiers embarques, $($relDepot.Count) dans le depot"
    Assert (($relStage -join "`n") -eq ($relDepot -join "`n")) `
        "liste des fichiers LICENSES/ embarques differente du depot"
    foreach ($rel in $relDepot) {
        $hashDepot = (Get-FileHash -Algorithm SHA256 `
            -LiteralPath (Join-Path $licensesDepot $rel)).Hash
        $hashStage = (Get-FileHash -Algorithm SHA256 `
            -LiteralPath (Join-Path $licensesStage $rel)).Hash
        Assert ($hashStage -eq $hashDepot) "LICENSES/$rel embarque different du depot (hash)"
    }
    $craftLibs = @(Get-ChildItem -Force -File -LiteralPath (Join-Path $licensesStage "craft") `
        -Filter "craft-libs-*")
    Assert ($craftLibs.Count -eq 9) `
        "notices craft-libs: $($craftLibs.Count) documents embarques, 9 attendus"
    Ok "arbre LICENSES/ complet ($($relStage.Count)/$($relDepot.Count) fichiers, hash par fichier, 9 craft-libs)"

    $fragment = Join-Path $stage.FullName "yourcut-extra.wxs"
    [xml]$xml = Get-Content -Raw -LiteralPath $fragment
    $ns = New-Object System.Xml.XmlNamespaceManager($xml.NameTable)
    $ns.AddNamespace("w", "http://wixtoolset.org/schemas/v4/wxs")
    $sources = @($xml.SelectNodes("//w:File", $ns) |
        ForEach-Object { $_.GetAttribute("Source") })
    foreach ($exe in @("yourcut-effets.exe", "yourcut-audio-cli.exe", "THIRD-PARTY.md")) {
        Assert ([bool]($sources | Where-Object { $_ -like "*$exe" })) "fragment sans $exe"
    }
    Assert ($null -ne $xml.SelectSingleNode("//w:FeatureRef[@Id='Main']", $ns)) `
        "fragment sans FeatureRef Main"
    Ok "fragment WiX genere lisible (XML, modules extra, FeatureRef)"
    # Le fragment doit embarquer LICENSE et CHAQUE fichier de LICENSES/
    # (NOTICE vient du yourcut.wxs versionne) : comptage + presence de
    # chaque chemin relatif, pas seulement THIRD-PARTY.md.
    Assert ([bool]($sources | Where-Object { $_ -like "*\LICENSE" })) `
        "fragment sans LICENSE"
    $sourcesLicenses = @($sources | Where-Object { $_ -like "*\LICENSES\*" })
    Assert ($sourcesLicenses.Count -eq $relDepot.Count) `
        "fragment LICENSES/: $($sourcesLicenses.Count) fichiers, $($relDepot.Count) dans le depot"
    foreach ($rel in $relDepot) {
        Assert ([bool]($sourcesLicenses | Where-Object { $_ -like "*\LICENSES\$rel" })) `
            "fragment sans LICENSES\$rel"
    }
    Ok "fragment WiX: LICENSE + $($sourcesLicenses.Count)/$($relDepot.Count) fichiers LICENSES/ (chaque chemin verifie)"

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
