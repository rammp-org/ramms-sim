# Builds and (optionally) packages RAMMS for LINUX from a WINDOWS machine
# using UE's Windows->Linux cross-compilation toolchain. -Platform picks the
# target: Linux (x86_64, the default) or LinuxArm64 (aarch64).
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File Scripts\build_linux_cross.ps1 [-Platform Linux|LinuxArm64] [-Package] [-Config Development|Shipping] [-Maps "Map_A+Map_B"] [-NoRtps] [-Clean] [-SkipCook]
#
#   -NoRtps  do not build the RammsRtps native library (below); without an
#            install for the platform the build has no RTPS.
#   -Clean   with -Package: wipe the platform's cooked and staged output and
#            its package first. Use after C++ class, plugin or submodule
#            changes: stale incremental cook data loaded against new binaries
#            fails at runtime.
#   -SkipCook  with -Package: stage and pak the platform's last cook instead of
#            cooking again (a Shipping package after a Development one, or a
#            package that failed after its cook).
#
# Environment:
#   UE_ROOT               UE 5.8 root (default: C:\Program Files\Epic Games\UE_5.8)
#   LINUX_MULTIARCH_ROOT  set by the UE Linux cross-toolchain installer
#
# Order of operations for a fresh checkout on Windows:
#   1. Scripts\build_all_linux_cross.ps1 with the same -Platform (third-party
#      -> install-linux/ for Linux, install-linuxarm64/ for LinuxArm64)
#   2. This script.
# Both scripts apply the URLab local patches automatically (idempotently)
# via Scripts\setup_urlab.ps1, so no manual git apply step is needed. Both
# also build the RammsRtps plugin's native library for the platform when its
# install (Plugins\RammsRtps\ThirdParty\install\<Platform>) is missing or
# stale (Scripts\build_rtps_native.ps1), so the build and the package have
# RTPS: without the install the plugin compiles RTPS out.
#
# The packaged output lands in Packaged\<Platform>. Packaged\Linux is what
# containers/ramms.def bundles - copy it to a Linux box / the cluster and run
# Scripts/run_headless.sh.

param(
    [ValidateSet("Linux", "LinuxArm64")]
    [string]$Platform = "Linux",
    [switch]$Package,
    [string]$Config = "Development",
    [string]$Maps = "",
    [switch]$NoRtps,
    [switch]$Clean,
    [switch]$SkipCook
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$UProject = Join-Path $RepoRoot "Ramms.uproject"
$UERoot = if ($env:UE_ROOT) { $env:UE_ROOT } else { "C:\Program Files\Epic Games\UE_5.8" }

function Log($msg) { Write-Host "[build_linux_cross] $msg" -ForegroundColor Cyan }

# URLab local patches: required here even when install-linux/ already exists,
# because a git submodule update reverts the Build.cs install-linux fix and
# the port-override feature this build compiles into the Linux binary.
& (Join-Path $PSScriptRoot "setup_urlab.ps1")

if (-not $env:LINUX_MULTIARCH_ROOT) {
    throw @"
LINUX_MULTIARCH_ROOT is not set - the UE Linux cross-compile toolchain is missing.
To install it (fully automated):
  1. Download the 'native toolchain' installer for your engine version from
     https://dev.epicgames.com/documentation/en-us/unreal-engine/linux-development-requirements-for-unreal-engine
     (UE 5.8 -> v26_clang-20.1.8-rockylinux8.exe).
  2. Run the installer (installs to C:\UnrealToolchains\<version>\ and sets
     LINUX_MULTIARCH_ROOT machine-wide).
  3. Open a NEW terminal so the environment variable is visible, and re-run
     this script.
See README section 'Cross-compile for Linux from Windows'.
"@
}
$BuildBat = Join-Path $UERoot "Engine\Build\BatchFiles\Build.bat"
if (-not (Test-Path $BuildBat)) {
    throw "Engine not found at '$UERoot' (set UE_ROOT)."
}

$InstallName = if ($Platform -eq "LinuxArm64") { "install-linuxarm64" } else { "install-linux" }
$InstallLinux = Join-Path $RepoRoot "Plugins\unreal-robotics-lab\third_party\$InstallName"
if (-not (Test-Path (Join-Path $InstallLinux "MuJoCo\INSTALLED_SHA.txt"))) {
    throw "$Platform third-party artifacts missing ($InstallLinux) - run Scripts\build_all_linux_cross.ps1 -Platform $Platform first."
}

# RammsRtps' native library for this platform, built only when missing or
# stale: without it the plugin compiles RTPS out, and the build and package
# run without RTPS.
if (-not $NoRtps) {
    & (Join-Path $PSScriptRoot "build_rtps_native.ps1") -Platform $Platform
}

Log "building Ramms $Platform $Config..."
& $BuildBat Ramms $Platform $Config -Project="$UProject" -WaitMutex
if ($LASTEXITCODE -ne 0) { throw "$Platform game build failed" }

if ($Package) {
    # Cooking runs the WINDOWS editor to cook content for the Linux target,
    # so the Windows editor must be buildable too (native third_party install/).
    $RunUAT = Join-Path $UERoot "Engine\Build\BatchFiles\RunUAT.bat"
    $UatArgs = @(
        "BuildCookRun",
        "-project=$UProject",
        "-platform=$Platform",
        "-clientconfig=$Config",
        "-build", $(if ($SkipCook) { "-skipcook" } else { "-cook" }), "-stage", "-pak",
        "-archive", "-archivedirectory=$(Join-Path $RepoRoot 'Packaged')",
        "-unattended", "-noP4", "-utf8output"
    )
    if ($Maps) { $UatArgs += "-map=$Maps" }
    if ($Platform -eq "LinuxArm64") {
        # Shader Model 5 for arm64: the Jetson AGX Orin's driver does not run Shader Model 6
        # (Config\LinuxArm64\LinuxArm64Engine.ini, which the package itself reads). The cooker takes the
        # shader formats from this machine's engine config, not the target's, so they are given to it here.
        $Rhis = "-ini:Engine:[/Script/LinuxTargetPlatform.LinuxTargetSettings]"
        $UatArgs += "-AdditionalCookerOptions=${Rhis}:-TargetedRHIs=SF_VULKAN_SM6 ${Rhis}:+TargetedRHIs=SF_VULKAN_SM5"
    }
    if ($Clean -and $SkipCook) { throw "-Clean wipes the cook that -SkipCook would reuse" }
    if ($Clean) {
        Log "-Clean: wiping the cooked and staged output for a from-scratch cook"
        foreach ($Dir in @("Saved\Cooked\$Platform", "Saved\StagedBuilds\$Platform", "Packaged\$Platform")) {
            Remove-Item -Recurse -Force -ErrorAction SilentlyContinue (Join-Path $RepoRoot $Dir)
        }
    }
    Log "packaging for $Platform (config=$Config)..."
    & $RunUAT @UatArgs
    if ($LASTEXITCODE -ne 0) { throw "BuildCookRun failed" }
    Log "done - output in Packaged\$Platform"
} else {
    Log "done (build only - pass -Package to cook/stage/pak)"
}
