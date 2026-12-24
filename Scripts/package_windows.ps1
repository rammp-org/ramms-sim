# Cooks and packages RAMMS for Windows (Win64) into Packaged\Windows: the
# build that Scripts\run_headless.ps1 runs, one or more headless instances on
# this machine. Scripts\build_linux_cross.ps1 -Package is the Linux one.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File Scripts\package_windows.ps1 [-Config Development|Shipping] [-Maps "Map_A+Map_B"] [-ArchiveDir DIR] [-Clean] [-SkipCook] [-NoRtps]
#
#   -Config      Development (default) keeps logging and the console; Shipping for scale.
#   -Maps        '+'-separated maps to cook (default: every map).
#   -ArchiveDir  Where the package goes (default: Packaged, so Packaged\Windows). Give a
#                Development and a Shipping package separate ones to keep both.
#   -Clean       Wipe the cooked and staged output first. Use after C++ class, plugin or
#                submodule changes: stale incremental cook data loaded against new
#                binaries fails at runtime (e.g. "Assertion failed:
#                ExportObject.TemplateObject->IsA(LoadClass)").
#   -SkipCook    Stage and pak the last cook instead of cooking again: Development and Shipping
#                packages of one platform take the same cooked content, so a Shipping package
#                after a Development one needs only its own build.
#   -NoRtps      Do not build the RammsRtps native library (Scripts\build_rtps_native.ps1);
#                without it the package has no RTPS.
#
# Environment:
#   UE_ROOT  UE 5.8 root (default: C:\Program Files\Epic Games\UE_5.8)

param(
    [ValidateSet("Development", "Shipping", "DebugGame", "Test")]
    [string]$Config = "Development",
    [string]$Maps = "",
    [string]$ArchiveDir = "",
    [switch]$Clean,
    [switch]$SkipCook,
    [switch]$NoRtps
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$UProject = Join-Path $RepoRoot "Ramms.uproject"
$UERoot = if ($env:UE_ROOT) { $env:UE_ROOT } else { "C:\Program Files\Epic Games\UE_5.8" }
if (-not $ArchiveDir) { $ArchiveDir = Join-Path $RepoRoot "Packaged" }

function Log($msg) { Write-Host "[package_windows] $msg" -ForegroundColor Cyan }

if ($Clean -and $SkipCook) { throw "-Clean wipes the cook that -SkipCook would reuse" }

$RunUAT = Join-Path $UERoot "Engine\Build\BatchFiles\RunUAT.bat"
if (-not (Test-Path $RunUAT)) {
    throw "Engine not found at '$UERoot' (set UE_ROOT)."
}

# RammsRtps' native library, built only when missing or stale: without it the
# plugin compiles RTPS out and the package runs without RTPS.
if (-not $NoRtps) {
    & (Join-Path $PSScriptRoot "build_rtps_native.ps1") -Platform Win64
}

if ($Clean) {
    Log "-Clean: wiping the cooked and staged output for a from-scratch cook"
    foreach ($Dir in @("Saved\Cooked\Windows", "Saved\StagedBuilds\Windows")) {
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue (Join-Path $RepoRoot $Dir)
    }
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue (Join-Path $ArchiveDir "Windows")
}

$UatArgs = @(
    "BuildCookRun",
    "-project=$UProject",
    "-platform=Win64",
    "-clientconfig=$Config",
    "-build", $(if ($SkipCook) { "-skipcook" } else { "-cook" }), "-stage", "-pak",
    "-archive", "-archivedirectory=$ArchiveDir",
    "-unattended", "-noP4", "-utf8output"
)
if ($Maps) { $UatArgs += "-map=$Maps" }

# The archive step copies over what is there, so the binary of a package of another
# configuration would stay beside this one's.
Get-ChildItem -Path (Join-Path $ArchiveDir "Windows\Ramms\Binaries\Win64") -Filter "Ramms*.exe" -ErrorAction SilentlyContinue | Remove-Item -Force

Log "packaging for Win64 (config=$Config) into $ArchiveDir\Windows..."
& $RunUAT @UatArgs
if ($LASTEXITCODE -ne 0) { throw "BuildCookRun failed" }
Log "done - output in $ArchiveDir\Windows (headless: Scripts\run_headless.ps1$(if ($ArchiveDir -ne (Join-Path $RepoRoot 'Packaged')) { ', with RAMMS_PACKAGED set to that folder' }))"
