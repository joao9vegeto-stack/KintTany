<#
.SYNOPSIS
Validates the project XEX and generates Wolverine AOT sources with ReXGlue.

.DESCRIPTION
This is the code-generation stage only. It does not compile the iOS runtime or create an IPA.
The SDK must be the ReXGlue 0.10.0.9-dev checkout at commit 923c1a5.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$SdkRoot,

    [string]$InputPath = "game/default.xex"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$xex = Resolve-Path $InputPath -ErrorAction Stop
$sdk = Resolve-Path $SdkRoot -ErrorAction Stop
$rexglue = Join-Path $sdk.Path "bin\rexglue.exe"
if (-not (Test-Path $rexglue -PathType Leaf)) {
    throw "ReXGlue executable not found: $rexglue"
}

$sdkHead = (& git -C $sdk.Path rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or -not $sdkHead.StartsWith("923c1a5")) {
    throw "Expected ReXGlue commit 923c1a5; found '$sdkHead'."
}

& python (Join-Path $root "tools\verify_xex.py") $xex.Path
if ($LASTEXITCODE -ne 0) {
    throw "The supplied default.xex did not pass the project identity check."
}

$generated = Join-Path $root "generated\default"
if (Test-Path $generated) {
    Remove-Item $generated -Recurse -Force
}

& $rexglue codegen (Join-Path $root "xowue2_manifest.toml")
if ($LASTEXITCODE -ne 0) {
    throw "ReXGlue codegen failed with exit code $LASTEXITCODE."
}
if (-not (Test-Path $generated -PathType Container)) {
    throw "Codegen completed without creating generated/default."
}

Write-Host "Generated Wolverine AOT sources in generated/default."
Write-Host "This stage does not build or package the iOS app."

