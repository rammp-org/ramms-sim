# Cross-compiles URLab's third-party dependencies (MuJoCo, CoACD, libzmq)
# and URLab's own native libraries (MjShim, ProtoSpec) for LINUX from a
# WINDOWS machine, using the same UE Linux cross-toolchain that UBT uses for
# Windows->Linux game builds. -Platform picks the target: Linux (x86_64,
# the default) or LinuxArm64 (aarch64). Then builds the RammsRtps plugin's
# native library for the same platform, when its install is missing or stale
# (Scripts\build_rtps_native.ps1; -NoRtps skips it).
#
# Output goes to Plugins/unreal-robotics-lab/third_party/install-linux/
# (Linux) or install-linuxarm64/ (LinuxArm64) - deliberately separate from
# install/ (the Windows-native libs your local editor uses) and from each
# other, because every dep build wipes its own install dir and the targets
# would otherwise clobber each other. URLab.Build.cs picks the matching root
# automatically when targeting Linux or LinuxArm64 from a Windows host
# (committed on our fork branch ramms/v0.6.0-beta).
#
# Prerequisites:
#   - UE Linux cross-toolchain installed (the same one you already use for
#     Windows->Linux packaging); LINUX_MULTIARCH_ROOT must be set (the
#     toolchain installer sets it machine-wide).
#   - CMake 3.24+ and Ninja on PATH (falls back to the ninja bundled with
#     Visual Studio's CMake tools, located via vswhere).
#   - Submodules initialised (third_party/*/src checked out).
#
# The URLab local patches (Scripts/patches/*.patch) are applied automatically
# via Scripts\setup_urlab.ps1 below - the CoACD source fixes are required to
# compile with clang 20, and the Build.cs fix makes UBT read install-linux/.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File Scripts\build_all_linux_cross.ps1 [-Platform Linux|LinuxArm64] [-NoRtps]
#
# NOTE: mirrors third_party/build_all.sh's `--engine` flags (libc++,
# -fuse-ld=lld, warning suppressions for TBB/OpenVDB under clang 20). This
# script never syncs submodules (equivalent of --no-submodule-sync) so it
# cannot discard the CoACD source patch.

param(
    [ValidateSet("Linux", "LinuxArm64")]
    [string]$Platform = "Linux",
    [switch]$NoRtps
)

$ErrorActionPreference = "Stop"

# Per target: the toolchain's target triple (also its directory under
# LINUX_MULTIARCH_ROOT), CMake's processor name, and the install root
# URLab.Build.cs reads for that target.
$Targets = @{
    Linux      = @{ Triple = "x86_64-unknown-linux-gnu"; Processor = "x86_64"; Install = "install-linux" }
    LinuxArm64 = @{ Triple = "aarch64-unknown-linux-gnueabi"; Processor = "aarch64"; Install = "install-linuxarm64" }
}
$Target = $Targets[$Platform]

$RepoRoot = Split-Path -Parent $PSScriptRoot
$ThirdParty = Join-Path $RepoRoot "Plugins\unreal-robotics-lab\third_party"
$InstallName = $Target.Install
$InstallRoot = Join-Path $ThirdParty $InstallName
$BuildType = "Release"

function Log($msg) { Write-Host "[cross-thirdparty] $msg" -ForegroundColor Cyan }

# --- URLab setup: our plugin fixes (incl. the install-linux/ ThirdPartyPath
# cross hunk) are committed on the fork branch the submodule pins; this only
# applies the nested CoACD source patch (clang-20 build fix) and verifies the
# fork pin. ---
& (Join-Path $PSScriptRoot "setup_urlab.ps1")

# --- UE Linux cross-toolchain ---
$ToolchainHelp = @"
The UE Linux cross-compile toolchain is required (same prerequisite as
Windows->Linux packaging). To install it (fully automated):
  1. Download the 'native toolchain' installer for your engine version from
     https://dev.epicgames.com/documentation/en-us/unreal-engine/linux-development-requirements-for-unreal-engine
     (UE 5.8 -> v26_clang-20.1.8-rockylinux8.exe).
  2. Run the installer (installs to C:\UnrealToolchains\<version>\ and sets
     LINUX_MULTIARCH_ROOT machine-wide).
  3. Open a NEW terminal so the environment variable is visible, and re-run
     this script.
See README section 'Cross-compile for Linux from Windows'.
"@
$MultiArch = $env:LINUX_MULTIARCH_ROOT
if (-not $MultiArch) {
    throw "LINUX_MULTIARCH_ROOT is not set.`n$ToolchainHelp"
}
$TC = Join-Path $MultiArch $Target.Triple
$Clang = Join-Path $TC "bin\clang.exe"
$ClangXX = Join-Path $TC "bin\clang++.exe"
if (-not (Test-Path $ClangXX)) {
    throw "Cross clang++ not found at $ClangXX - LINUX_MULTIARCH_ROOT points at an incomplete or wrong-version toolchain install.`n$ToolchainHelp"
}
Log "$Platform toolchain: $TC"

if (-not (Get-Command ninja -ErrorAction SilentlyContinue)) {
    # Fall back to the ninja bundled with Visual Studio's CMake tools.
    $VsWhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
    $VsNinja = $null
    if (Test-Path $VsWhere) {
        $VsRoot = & $VsWhere -latest -property installationPath 2>$null
        if ($VsRoot) {
            $Candidate = Join-Path $VsRoot "Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe"
            if (Test-Path $Candidate) { $VsNinja = Split-Path -Parent $Candidate }
        }
    }
    if ($VsNinja) {
        Log "ninja not on PATH - using VS-bundled ninja from $VsNinja"
        $env:PATH = "$VsNinja;$env:PATH"
    } else {
        throw "ninja not found on PATH (required as the CMake generator for cross builds). Install ninja, or install VS's 'C++ CMake tools' component."
    }
}

# Mirror build_all.sh --engine flag choices (see its comments for rationale).
$Triple = $Target.Triple
$CFlags = "--target=$Triple --sysroot=$TC -fPIC -Qunused-arguments -Wno-unknown-warning-option"
$CxxFlags = "--target=$Triple --sysroot=$TC -stdlib=libc++ -nostdinc++ -isystem `"$TC/include/c++/v1`" -fPIC -Qunused-arguments -Wno-unknown-warning-option -Wno-missing-template-arg-list-after-template-kw"
$LdFlags = "--target=$Triple --sysroot=$TC -stdlib=libc++ -fuse-ld=lld -L`"$TC/lib64`" -Wl,-rpath,`"`$ORIGIN`""

$CommonCMake = @(
    "-G", "Ninja",
    "-DCMAKE_SYSTEM_NAME=Linux",
    "-DCMAKE_SYSTEM_PROCESSOR=$($Target.Processor)",
    "-DCMAKE_C_COMPILER=$Clang",
    "-DCMAKE_CXX_COMPILER=$ClangXX",
    "-DCMAKE_AR=$(Join-Path $TC 'bin\llvm-ar.exe')",
    "-DCMAKE_RANLIB=$(Join-Path $TC 'bin\llvm-ranlib.exe')",
    "-DCMAKE_C_FLAGS=$CFlags",
    "-DCMAKE_CXX_FLAGS=$CxxFlags",
    "-DCMAKE_EXE_LINKER_FLAGS=$LdFlags",
    "-DCMAKE_SHARED_LINKER_FLAGS=$LdFlags",
    "-DCMAKE_BUILD_TYPE=$BuildType",
    # CMAKE_SYSROOT/FIND_ROOT_PATH make find_library() re-root /usr/lib64
    # etc. under the toolchain (ccd's find_library(m) fails without them --
    # the --sysroot compiler flag alone is invisible to CMake's search).
    "-DCMAKE_SYSROOT=$TC",
    "-DCMAKE_FIND_ROOT_PATH=$TC",
    "-DCMAKE_FIND_ROOT_PATH_MODE_PROGRAM=NEVER",
    "-DCMAKE_FIND_ROOT_PATH_MODE_LIBRARY=ONLY",
    "-DCMAKE_FIND_ROOT_PATH_MODE_INCLUDE=ONLY"
)

function Build-Dep {
    param($Name, $SrcDir, $ExtraCMake, $BuildTargetArgs)

    $Src = Join-Path $ThirdParty "$SrcDir\src"
    if (-not (Test-Path (Join-Path $Src "CMakeLists.txt"))) {
        throw "$Name source not found at $Src - initialise submodules first (git submodule update --init --recursive)."
    }
    $Install = Join-Path $InstallRoot $Name
    if (Test-Path $Install) {
        Log "$Name - wiping previous $InstallName artifacts"
        Remove-Item -Recurse -Force $Install
    }
    # Separate build dir from the native Windows build (src\build) and from
    # the other cross target, so no two configurations share a CMake cache.
    # Linux keeps the name build-linux-cross.
    $BuildDir = Join-Path $Src "build-$($Platform.ToLower())-cross"
    New-Item -ItemType Directory -Force -Path $BuildDir | Out-Null

    Log "$Name - configuring"
    & cmake -S $Src -B $BuildDir "-DCMAKE_INSTALL_PREFIX=$Install" @CommonCMake @ExtraCMake
    if ($LASTEXITCODE -ne 0) { throw "$Name configure failed" }

    Log "$Name - building"
    & cmake --build $BuildDir --config $BuildType @BuildTargetArgs
    if ($LASTEXITCODE -ne 0) { throw "$Name build failed" }

    Log "$Name - installing"
    & cmake --install $BuildDir --config $BuildType
    if ($LASTEXITCODE -ne 0) { throw "$Name install failed" }

    # Stamp the source SHA so URLab.Build.cs drift checks accept the install.
    $Sha = (& git -C $Src rev-parse HEAD).Trim()
    Set-Content -Path (Join-Path $Install "INSTALLED_SHA.txt") -Value $Sha
    Log "$Name - INSTALLED_SHA=$Sha"
}

# --- CoACD custom overlay (mirrors third_party/CoACD/build.sh) ---
$CoacdSrc = Join-Path $ThirdParty "CoACD\src"
$CoacdCustom = Join-Path $ThirdParty "CoACD_custom"
if (Test-Path $CoacdCustom) {
    Log "CoACD - applying custom configuration overlay"
    Copy-Item -Force (Join-Path $CoacdCustom "CMakeLists.txt") $CoacdSrc
    foreach ($sub in "cmake", "public") {
        $from = Join-Path $CoacdCustom $sub
        if (Test-Path $from) {
            $to = Join-Path $CoacdSrc $sub
            New-Item -ItemType Directory -Force -Path $to | Out-Null
            Copy-Item -Recurse -Force "$from\*" $to
        }
    }
}

Build-Dep -Name "CoACD" -SrcDir "CoACD" `
    -ExtraCMake @("-DWITH_3RD_PARTY_LIBS=ON", "-DCMAKE_POLICY_VERSION_MINIMUM=3.5") `
    -BuildTargetArgs @("--target", "_coacd")

Build-Dep -Name "MuJoCo" -SrcDir "MuJoCo" `
    -ExtraCMake @("-DMUJOCO_BUILD_EXAMPLES=OFF", "-DMUJOCO_BUILD_TESTS=OFF", "-DMUJOCO_BUILD_SIMULATE=OFF") `
    -BuildTargetArgs @()

Build-Dep -Name "libzmq" -SrcDir "libzmq" `
    -ExtraCMake @("-DBUILD_STATIC=OFF", "-DBUILD_TESTS=OFF", "-DWITH_PERF_TOOL=OFF", "-DENABLE_DRAFTS=OFF") `
    -BuildTargetArgs @()

# --- URLab's own libraries: MjShim and ProtoSpec ---
# Both build against the Linux MuJoCo installed above. Neither is a submodule,
# so neither gets an INSTALLED_SHA stamp (URLab.Build.cs drift-checks only
# MuJoCo/CoACD/libzmq). Their build trees live under this project's
# Intermediate\ so the plugin checkout stays clean.
$MujocoLinux = Join-Path $InstallRoot "MuJoCo"
$CrossBuildRoot = Join-Path $RepoRoot "Intermediate\URLab$($Platform)Cross"

# MjShim (mirrors third_party/MjShim/build.sh). MUJOCO_LIBRARY is given
# rather than found: CMAKE_FIND_ROOT_PATH confines find_library to the
# sysroot, and the MuJoCo install is outside it.
$MjShimInstall = Join-Path $InstallRoot "MjShim"
$MjShimBuild = Join-Path $CrossBuildRoot "MjShim"
if (Test-Path $MjShimInstall) {
    Log "MjShim - wiping previous $InstallName artifacts"
    Remove-Item -Recurse -Force $MjShimInstall
}
Log "MjShim - configuring"
& cmake -S (Join-Path $ThirdParty "MjShim") -B $MjShimBuild "-DCMAKE_INSTALL_PREFIX=$MjShimInstall" `
    "-DMUJOCO_INSTALL_DIR=$MujocoLinux" "-DMUJOCO_LIBRARY=$(Join-Path $MujocoLinux 'lib\libmujoco.so')" @CommonCMake
if ($LASTEXITCODE -ne 0) { throw "MjShim configure failed" }
Log "MjShim - building"
& cmake --build $MjShimBuild --config $BuildType
if ($LASTEXITCODE -ne 0) { throw "MjShim build failed" }
Log "MjShim - installing"
& cmake --install $MjShimBuild --config $BuildType
if ($LASTEXITCODE -ne 0) { throw "MjShim install failed" }

# ProtoSpec (mirrors protospec/build.ps1, which stages the Windows install;
# keep the two in step). Without it URLab's generated MuJoCo profile
# (Source/URLab/*/MuJoCo/Gen) fails to compile with "'types.h' file not found".
# Only the libraries URLab.Build.cs links are built, and the lib/ header
# layout is mirrored rather than flattened, because the umbrella headers reach
# the generated tables through relative paths.
$PsSrc = Join-Path $RepoRoot "Plugins\unreal-robotics-lab\protospec\lib"
$PsBuild = Join-Path $CrossBuildRoot "protospec"
$PsInstall = Join-Path $InstallRoot "protospec"
Log "ProtoSpec - configuring"
& cmake -S $PsSrc -B $PsBuild "-DMUJOCO_ROOT=$MujocoLinux" @CommonCMake
if ($LASTEXITCODE -ne 0) { throw "ProtoSpec configure failed" }
Log "ProtoSpec - building"
& cmake --build $PsBuild --config $BuildType --target protospec protospec_core protospec_mjcf protospec_harness
if ($LASTEXITCODE -ne 0) { throw "ProtoSpec build failed" }

# Every archive is found before the previous install is removed, so a failure
# leaves what was there. The harness is its own CMake subdirectory and
# archives one level down.
$PsLibs = foreach ($Name in "protospec", "protospec_core", "protospec_mjcf", "tinyxml2", "protospec_harness") {
    $Found = @((Join-Path $PsBuild "lib$Name.a"), (Join-Path $PsBuild "harness\lib$Name.a")) |
        Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $Found) { throw "ProtoSpec did not build lib$Name.a under $PsBuild" }
    $Found
}
Log "ProtoSpec - staging"
if (Test-Path $PsInstall) { Remove-Item -Recurse -Force $PsInstall }
New-Item -ItemType Directory -Force -Path (Join-Path $PsInstall "lib") | Out-Null
foreach ($Dir in "include", "sdk", "generated", "core", "io", "harness") {
    $From = Join-Path $PsSrc $Dir
    if (-not (Test-Path $From)) { continue }
    $FromFull = [System.IO.Path]::GetFullPath($From)
    Get-ChildItem -Path $From -Include "*.h", "*.inc" -File -Recurse | ForEach-Object {
        $Dest = Join-Path (Join-Path $PsInstall $Dir) $_.FullName.Substring($FromFull.Length).TrimStart('\', '/')
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Dest) | Out-Null
        Copy-Item -Force $_.FullName $Dest
    }
}
$TinyXml = Join-Path $PsInstall "third_party\tinyxml2"
New-Item -ItemType Directory -Force -Path $TinyXml | Out-Null
Copy-Item -Force (Join-Path $PsSrc "third_party\tinyxml2\tinyxml2.h") $TinyXml
$PsLibs | ForEach-Object { Copy-Item -Force $_ (Join-Path $PsInstall "lib") }
Log "ProtoSpec - staged $(@($PsLibs).Count) libraries in $PsInstall"

# --- RammsRtps' native library (espp's RTPS stack + the plugin's facade) ---
# Built by the plugin's own ThirdParty\build.ps1 into
# Plugins\RammsRtps\ThirdParty\install\<Platform>, only when missing or stale.
if (-not $NoRtps) {
    & (Join-Path $PSScriptRoot "build_rtps_native.ps1") -Platform $Platform
}

Log "done - $Platform third-party artifacts in $InstallRoot"
