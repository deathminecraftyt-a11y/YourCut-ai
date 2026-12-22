<#
.SYNOPSIS
  YourCut AI by Quantum - MSI Windows NON SIGNE (test), via WiX 5.

.DESCRIPTION
  Entree : dossier de binaires CI (noms internes ci_binary de
  packaging/identity.json, ou deja noms visibles yourcut-*), 3 GUI + 3 CLI
  en .exe. Les binaires sont renommes en noms visibles, LICENSE / NOTICE /
  THIRD-PARTY.md / LICENSES sont embarques, puis packaging/windows/yourcut.wxs est compile
  avec un fragment genere pour les modules Effets/Audio et les licences
  (le .wxs versionne ne decrit que Montage).

  AUCUNE signature Authenticode : build de test uniquement. Windows
  SmartScreen affichera un avertissement au premier lancement.
  Ne jamais presenter cet artefact comme une release publique.

  Sortie : <OutDir>/yourcut-<version>-windows-x86_64-non-signe.msi
           + <OutDir>/SHA256SUMS + <OutDir>/NON-SIGNE.txt

.EXAMPLE
  pwsh packaging/windows/build-installer.ps1 -Version 0.1.0 `
    -ArtifactsDir artifacts-input -OutDir dist
  pwsh packaging/windows/build-installer.ps1 -Version 0.1.0 `
    -ArtifactsDir artifacts-input -OutDir dist -StageOnly
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Version,
    [Parameter(Mandatory = $true)][string]$ArtifactsDir,
    [string]$OutDir = "dist",
    [switch]$Force,
    [switch]$StageOnly
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

function Fail([string]$Message) { throw "ERREUR MSI YourCut: $Message" }

if ($Version -notmatch '^\d+\.\d+\.\d+$') {
    Fail "version invalide: '$Version' (X.Y.Z numerique requis par MSI/WiX)"
}
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
if (-not (Test-Path -LiteralPath $ArtifactsDir -PathType Container)) {
    Fail "dossier d'artefacts introuvable: $ArtifactsDir"
}
$ArtifactsDir = (Resolve-Path -LiteralPath $ArtifactsDir).Path
New-Item -ItemType Directory -Force -Path $OutDir 
$OutDir = (Resolve-Path -LiteralPath $OutDir).Path
$Msi = Join-Path $OutDir "yourcut-$Version-windows-x86_64-non-signe.msi"
if (-not $StageOnly -and (Test-Path -LiteralPath $Msi) -and -not $Force) {
    Fail "$Msi existe deja (-Force pour ecraser)"
}

# Porte identite : ne jamais emballer un packaging incoherent.
$Python = Get-Command python -ErrorAction SilentlyContinue
if ($Python) {
    & $Python.Source (Join-Path $Root "packaging\validate.py") 
    if ($LASTEXITCODE -ne 0) { Fail "packaging/validate.py echoue, emballage annule" }
} else {
    Write-Warning "python absent : packaging/validate.py non execute"
}

$Identity = Get-Content -Raw -LiteralPath (Join-Path $Root "packaging\identity.json") |
    ConvertFrom-Json
$Product = [string]$Identity.product
if (-not $Product) { Fail "identity.json illisible (product absent)" }

# --- Staging : binaires renommes en noms visibles + licences ----------------
$Stage = Join-Path $OutDir (".stage-" + $PID)
if (Test-Path -LiteralPath $Stage) { Remove-Item -Recurse -Force -LiteralPath $Stage }
New-Item -ItemType Directory -Force -Path $Stage 

function Stage-Binary([string]$Visible, [string]$Internal, [string]$DestDir = "") {
    $internalPath = Join-Path $ArtifactsDir "$Internal.exe"
    $visiblePath = Join-Path $ArtifactsDir "$Visible.exe"
    $src = $null
    if ((Test-Path -LiteralPath $internalPath) -and (Test-Path -LiteralPath $visiblePath)) {
        Fail "ambigu: $Internal.exe et $Visible.exe presents tous les deux"
    } elseif (Test-Path -LiteralPath $internalPath) { $src = $internalPath }
    elseif (Test-Path -LiteralPath $visiblePath) { $src = $visiblePath }
    else { Fail "binaire manquant: ni $Internal.exe ni $Visible.exe dans $ArtifactsDir" }
    $item = Get-Item -LiteralPath $src
    if ($item.Length -eq 0) { Fail "binaire vide: $src" }
    $bytes = [System.IO.File]::ReadAllBytes($src)
    if ($bytes.Length -lt 2 -or $bytes[0] -ne 0x4D -or $bytes[1] -ne 0x5A) {
        Fail "$src n'est pas un executable Windows (magic MZ absent)"
    }
    $dest = if ($DestDir) { Join-Path (Join-Path $Stage $DestDir) "$Visible.exe" } else { Join-Path $Stage "$Visible.exe" }
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dest) | Out-Null
    Copy-Item -LiteralPath $src -Destination $dest
    Write-Host "  $DestDir$Visible.exe  <- $(Split-Path -Leaf $src)"
}

Write-Host "MSI $Product $Version windows-x86_64 (NON SIGNE) depuis $ArtifactsDir"
$extraExes = @()
$extraHelpers = @()
$first = $true
foreach ($module in $Identity.modules) {
    Stage-Binary ([string]$module.binary) ([string]$module.ci_binary)
    # CLI = helper privé hors PATH (P0-2) : sous-dossier helpers\, jamais racine.
    Stage-Binary ([string]$module.cli) (([string]$module.ci_binary) + "-cli") "helpers"
    if (-not $first) {
        $extraExes += "$($module.binary).exe"
        $extraHelpers += "$($module.cli).exe"
    }
    $first = $false
}

foreach ($name in @("LICENSE", "NOTICE", "THIRD-PARTY.md")) {
    $src = Join-Path $Root $name
    if (-not (Test-Path -LiteralPath $src) -or (Get-Item -LiteralPath $src).Length -eq 0) {
        Fail "$name manquant ou vide a la racine"
    }
    Copy-Item -LiteralPath $src -Destination (Join-Path $Stage $name)
}
$licensesSrc = Join-Path $Root "LICENSES"
if (-not (Test-Path -LiteralPath $licensesSrc -PathType Container)) {
    Fail "dossier LICENSES/ manquant"
}
# Refuse reparse points (symlinks/junctions) inside LICENSES/, like the
# Linux/macOS staging: an installer must embed real files, never a link
# that resolves outside the bundle on the user's machine.
$reparse = Get-ChildItem -Recurse -Force -LiteralPath $licensesSrc |
    Where-Object { $_.Attributes -band [System.IO.FileAttributes]::ReparsePoint }
if ($reparse) { Fail "lien symbolique/jonction dans LICENSES/ refuse: $($reparse[0].FullName)" }
Copy-Item -Recurse -LiteralPath $licensesSrc -Destination (Join-Path $Stage "LICENSES")
if (-not (Test-Path -LiteralPath (Join-Path $Stage "LICENSES\Apache-2.0.txt"))) {
    Fail "LICENSES/Apache-2.0.txt manquant dans le staging"
}
# Arbre entier, pas un sous-ensemble : comptage stage = comptage depot
# (42 fichiers au 2026-12-22, sous-dossiers inclus, -Force pour ne pas
# perdre un fichier cache/systeme), sinon le MSI partirait incomplet.
$licensesDepotCount = @(Get-ChildItem -Recurse -Force -File -LiteralPath $licensesSrc).Count
$licensesStageCount = @(Get-ChildItem -Recurse -Force -File `
    -LiteralPath (Join-Path $Stage "LICENSES")).Count
if ($licensesDepotCount -eq 0 -or $licensesStageCount -ne $licensesDepotCount) {
    Fail "LICENSES/: $licensesStageCount fichiers stages, $licensesDepotCount dans le depot"
}
Write-Host "  LICENSES/ complet stage ($licensesStageCount/$licensesDepotCount fichiers)"

$UnsignedNote = @"
$Product $Version (windows-x86_64) - BUILD DE TEST NON SIGNE

Cet artefact n'est pas signe (pas de certificat Authenticode). Windows
SmartScreen affichera un avertissement au premier lancement
("Informations complementaires" > "Executer quand meme").
N'installez que si vous avez recupere ce fichier depuis le workflow
GitHub Actions "Release test" du depot officiel et verifie son
empreinte SHA256 (fichier SHA256SUMS fourni a cote du MSI).

Licences et notices : dossier d'installation (LICENSE, NOTICE, THIRD-PARTY.md, LICENSES/).
Based on YourCut AI by Quantum, created by Nlox
"@
Set-Content -LiteralPath (Join-Path $Stage "NON-SIGNE.txt") -Value $UnsignedNote -Encoding UTF8
Set-Content -LiteralPath (Join-Path $OutDir "NON-SIGNE.txt") -Value $UnsignedNote -Encoding UTF8

# --- Fragment WiX genere : modules Effets/Audio + licences ------------------
# yourcut.wxs (versionne) ne decrit que Montage + NOTICE. Ce fragment ajoute
# le reste au meme Feature "Main" via FeatureRef, sans modifier le .wxs.
function Escape-Xml([string]$Text) {
    return [System.Security.SecurityElement]::Escape($Text)
}
$script:componentIndex = 0
function New-FileComponent([string]$SourcePath, [string]$DirectoryId) {
    $script:componentIndex += 1
    $id = "YourCutExtra$($script:componentIndex)"
    $source = Escape-Xml $SourcePath
    return "      <Component Id=`"$id`" Directory=`"$DirectoryId`" Guid=`"*`">" +
           "<File Id=`"${id}File`" Source=`"$source`" KeyPath=`"yes`" /></Component>"
}

$components = @()
foreach ($exe in $extraExes) {
    $components += New-FileComponent (Join-Path $Stage $exe) "INSTALLFOLDER"
}
foreach ($exe in $extraHelpers) {
    $components += New-FileComponent (Join-Path (Join-Path $Stage "helpers") $exe) "HelpersFolder"
}
foreach ($name in @("LICENSE", "THIRD-PARTY.md", "NON-SIGNE.txt")) {
    $components += New-FileComponent (Join-Path $Stage $name) "INSTALLFOLDER"
}
# LICENSES/ recursif : arbre Directory imbrique sous INSTALLFOLDER,
# un Component par fichier (rattache par son attribut Directory).
$licenseRoot = Join-Path $Stage "LICENSES"
$dirIds = @{ "" = "LicensesFolder" }
$subDirs = @(Get-ChildItem -Recurse -Force -Directory -LiteralPath $licenseRoot |
    Sort-Object FullName)
foreach ($dir in $subDirs) {
    $rel = $dir.FullName.Substring($licenseRoot.Length).TrimStart('\', '/')
    $script:componentIndex += 1
    $dirIds[$rel] = "LicensesDir$($script:componentIndex)"
}
function Build-DirectoryXml([string]$RelDir, [string]$Indent) {
    $lines = @()
    $children = $subDirs | Where-Object {
        $rel = $_.FullName.Substring($licenseRoot.Length).TrimStart('\', '/')
        $parent = Split-Path -Parent $rel
        if ($null -eq $parent) { $parent = "" }
        $parent -eq $RelDir
    }
    foreach ($child in $children) {
        $rel = $child.FullName.Substring($licenseRoot.Length).TrimStart('\', '/')
        $nested = @(Build-DirectoryXml $rel ($Indent + "  "))
        if ($nested.Count -eq 0) {
            $lines += "$Indent<Directory Id=`"$($dirIds[$rel])`" Name=`"$(Escape-Xml $child.Name)`" />"
        } else {
            $lines += "$Indent<Directory Id=`"$($dirIds[$rel])`" Name=`"$(Escape-Xml $child.Name)`">"
            $lines += $nested
            $lines += "$Indent</Directory>"
        }
    }
    return $lines
}
$directoryXml = @(Build-DirectoryXml "" "        ")
$licenseFiles = @(Get-ChildItem -Recurse -Force -File -LiteralPath $licenseRoot |
    Sort-Object FullName)
foreach ($file in $licenseFiles) {
    $relDir = Split-Path -Parent $file.FullName.Substring($licenseRoot.Length).TrimStart('\', '/')
    if ($null -eq $relDir) { $relDir = "" }
    $components += New-FileComponent $file.FullName $dirIds[$relDir]
}
# Un Component par fichier LICENSES/ stage, rattache au Feature Main via
# le ComponentGroup ci-dessous : si l'enumeration perd un fichier, le MSI
# ne doit pas etre produit (NOTICE seul dans le .wxs ne suffit pas).
if ($licenseFiles.Count -ne $licensesStageCount) {
    Fail "fragment WiX LICENSES/: $($licenseFiles.Count) composants, $licensesStageCount fichiers stages"
}
Write-Host "  fragment WiX: $($licenseFiles.Count)/$licensesDepotCount fichiers LICENSES/ en composants"

if ($directoryXml.Count -eq 0) {
    $licensesDirXml = '      <Directory Id="LicensesFolder" Name="LICENSES" />'
} else {
    $licensesDirXml = "      <Directory Id=`"LicensesFolder`" Name=`"LICENSES`">`n" +
        ($directoryXml -join "`n") + "`n      </Directory>"
}
$Fragment = Join-Path $Stage "yourcut-extra.wxs"
$fragmentXml = @"
<?xml version="1.0" encoding="utf-8"?>
<!-- Genere par packaging/windows/build-installer.ps1 : ne pas versionner. -->
<Wix xmlns="http://wixtoolset.org/schemas/v4/wxs">
  <Fragment>
    <DirectoryRef Id="INSTALLFOLDER">
      <Directory Id="HelpersFolder" Name="helpers" />
$licensesDirXml
    </DirectoryRef>
    <ComponentGroup Id="YourCutExtraFiles">
$($components -join "`n")
    </ComponentGroup>
    <FeatureRef Id="Main">
      <ComponentGroupRef Id="YourCutExtraFiles" />
    </FeatureRef>
  </Fragment>
</Wix>
"@
Set-Content -LiteralPath $Fragment -Value $fragmentXml -Encoding UTF8

if ($StageOnly) {
    Write-Host "OK staging Windows (NON SIGNE, pas de MSI): $Stage"
    Write-Host "Fragment WiX genere: $Fragment"
    exit 0
}

# --- WiX 5 (outil dotnet) + extension UI, installes si absents ---------------
$Wix = Get-Command wix -ErrorAction SilentlyContinue
if (-not $Wix) {
    if (-not (Get-Command dotnet -ErrorAction SilentlyContinue)) {
        Fail "wix et dotnet absents : impossible de construire le MSI"
    }
    & dotnet tool install --global wix --version 5.0.2
    if ($LASTEXITCODE -ne 0) { Fail "installation de l'outil wix 5.0.2 echouee" }
    $env:PATH = "$env:USERPROFILE\.dotnet\tools;$env:PATH"
    $Wix = Get-Command wix -ErrorAction SilentlyContinue
    if (-not $Wix) { Fail "wix introuvable apres installation" }
}
$extensions = & $Wix.Source extension list --global 2>$null | Out-String
if ($extensions -notmatch 'WixToolset\.UI\.wixext') {
    & $Wix.Source extension add --global WixToolset.UI.wixext/5.0.2
    if ($LASTEXITCODE -ne 0) { Fail "ajout de l'extension WixToolset.UI.wixext echoue" }
}

# yourcut.ico : 9 tailles 16..256 (le favicon.ico 16/32/48 serait flou en grand).
$Icon = Join-Path $Root "assets\logo\yourcut.ico"
if (-not (Test-Path -LiteralPath $Icon)) { Fail "icone introuvable: assets/logo/yourcut.ico" }
if (Test-Path -LiteralPath $Msi) { Remove-Item -Force -LiteralPath $Msi }
& $Wix.Source build (Join-Path $Root "packaging\windows\yourcut.wxs") $Fragment `
    -arch x64 -ext WixToolset.UI.wixext `
    -d "Version=$Version" -d "BinDir=$Stage" -d "IconPath=$Icon" `
    -o $Msi
if ($LASTEXITCODE -ne 0) { Fail "wix build echoue (staging conserve: $Stage)" }
if (-not (Test-Path -LiteralPath $Msi) -or (Get-Item -LiteralPath $Msi).Length -eq 0) {
    Fail "wix n'a pas produit $Msi"
}

# --- SHA256 : empreinte du MSI, verifiee immediatement -----------------------
$hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $Msi).Hash.ToLowerInvariant()
$line = "$hash  $(Split-Path -Leaf $Msi)"
Set-Content -LiteralPath (Join-Path $OutDir "SHA256SUMS") -Value $line -Encoding ASCII
$recheck = (Get-FileHash -Algorithm SHA256 -LiteralPath $Msi).Hash.ToLowerInvariant()
if ($recheck -ne $hash) { Fail "SHA256SUMS ne se verifie pas" }

Remove-Item -Recurse -Force -LiteralPath $Stage
Write-Host "OK MSI NON SIGNE: $Msi"
Write-Host "OK SHA256: $hash  ($(Join-Path $OutDir 'SHA256SUMS'), verifie)"
Write-Host "Rappel: aucune signature Authenticode - SmartScreen avertira au 1er lancement."
