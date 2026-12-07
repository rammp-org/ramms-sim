# Builds the RammsRtps plugin's native library (espp's RTPS stack and the plugin's C++ facade) for
# one platform when its install is missing or no longer matches the plugin, so what you build or
# package has RTPS in it. The Linux scripts run it for the platform they build
# (build_all_linux_cross.ps1, build_linux_cross.ps1); run it yourself for Win64, once after cloning
# and again after a Plugins/RammsRtps bump.
#
# Without an install the plugin still compiles, with RTPS left out: the build succeeds and the
# simulator has no RTPS ("RammsRtps: no native install for <Platform> ... Building without RTPS."
# in the build log). With a stale one (other pins in ThirdParty\versions.txt, or a changed
# ThirdParty\ramms_rtps_native) RammsRtps.Build.cs stops the build ("RammsRtps: the native install
# is stale"). This script makes the same checks and, when one fails, runs the plugin's own
# ThirdParty\build.ps1, which fetches the pinned espp and rammp-rtps sources (network access) and
# builds Win64 with the MSVC toolset Unreal builds with.
#
# An install built from other sources on purpose (build.ps1 -AllowUnpinned: UNPINNED=1 in its
# INSTALLED.txt) is left alone while Build.cs accepts it. -Force rebuilds from the pins, and also
# rebuilds an install that is current but was built with the wrong MSVC toolset
# (LNK2019 __std_min_element_8u: see doc/getting_started.md, Troubleshooting).
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File Scripts\build_rtps_native.ps1 [-Platform Win64|Linux|LinuxArm64] [-Force] [-Check]
#
#   -Platform  Win64 (default), or Linux / LinuxArm64, cross-compiled with Unreal's Linux
#              toolchain (LINUX_MULTIARCH_ROOT, as for any Linux build from Windows)
#   -Force     build even when the install is current
#   -Check     only report whether it is current: exit code 0 if so, 1 if not

param(
    [ValidateSet("Win64", "Linux", "LinuxArm64")]
    [string]$Platform = "Win64",
    [switch]$Force,
    [switch]$Check
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$ThirdParty = Join-Path $RepoRoot "Plugins\RammsRtps\ThirdParty"

function Log($msg) { Write-Host "[build_rtps_native] $msg" -ForegroundColor Cyan }

if (-not (Test-Path (Join-Path $ThirdParty "build.ps1"))) {
    throw "Plugins\RammsRtps is not checked out ($ThirdParty) - run: git submodule update --init --recursive"
}

# KEY=VALUE lines (versions.txt, INSTALLED.txt), as RammsRtps.Build.cs reads them.
function Read-KeyValues([string]$Path) {
    $Values = @{}
    if (Test-Path $Path) {
        Get-Content $Path | ForEach-Object {
            if ($_ -match '^\s*([A-Za-z_]+)\s*=\s*(.*?)\s*$') { $Values[$Matches[1]] = $Matches[2] }
        }
    }
    return $Values
}

# --- the checks RammsRtps.Build.cs makes (CheckInstall there) ---
$Installed = Join-Path $ThirdParty "install\$Platform\INSTALLED.txt"
$Reasons = @()
$Unpinned = $false
$FacadeStale = $false
if (-not (Test-Path $Installed)) {
    $Reasons += "no install for $Platform"
} else {
    $Built = Read-KeyValues $Installed
    $Pinned = Read-KeyValues (Join-Path $ThirdParty "versions.txt")
    $Unpinned = $Built["UNPINNED"] -eq "1"
    foreach ($Key in "ESPP_REF", "RAMMP_RTPS_REF") {
        if ($Built[$Key] -ne $Pinned[$Key]) { $Reasons += "$Key built $($Built[$Key]), pinned $($Pinned[$Key])" }
    }
    # The facade's source hash, computed by the plugin's own script (as build.ps1 and Build.cs do).
    . (Join-Path $ThirdParty "facade_hash.ps1")
    if ($Built["FACADE_HASH"] -ne (Get-FacadeHash (Join-Path $ThirdParty "ramms_rtps_native"))) {
        $FacadeStale = $true
        $Reasons += "ramms_rtps_native changed since it was built"
    }
}
# Build.cs accepts an install built from other sources on purpose, as long as its facade is this one.
$Current = ($Reasons.Count -eq 0) -or ($Unpinned -and -not $FacadeStale)

if ($Check) {
    if ($Current) { Log "$Platform install is current"; exit 0 }
    Log "$Platform install is not current: $($Reasons -join '; ')"
    exit 1
}
if ($Current -and -not $Force) {
    if ($Unpinned) {
        Log "$Platform install was built from local sources (UNPINNED=1): left as it is (-Force rebuilds it from the pins)"
    } else {
        Log "$Platform install is current - nothing to build"
    }
    exit 0
}

if ($Force) { Log "$Platform - building (-Force)" } else { Log "$Platform - $($Reasons -join '; '): building" }
& (Join-Path $ThirdParty "build.ps1") -Platform $Platform
Log "$Platform - done; rebuild the target (and restart the editor) to compile RTPS in"
