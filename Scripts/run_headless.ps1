# Launches one headless-but-rendering RAMMS instance from a packaged Windows
# build: no window, but a real D3D12 RHI rendering offscreen, so cameras render
# (-RenderOffscreen, not -NullRHI: see Scripts/run_headless.sh). The Windows
# twin of run_headless.sh, with the same ports, folders and switches; it waits
# for the instance and returns its exit code.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File Scripts\run_headless.ps1 [-Map MAP] [-Instance N] [extra UE args...]
#
#   -Map       Map name, with any ?options (default: Map_GraspTestURL, the smallest map with a
#              URLab bridge)
#   -Instance  Instance index on this machine (default: 0): the instance's own folder and
#              every per-instance port below.
#
# Environment (as run_headless.sh):
#   RAMMS_PACKAGED        Packaged build root (default: <repo>\Packaged\Windows)
#   RAMMS_FPS             Fixed render framerate (default: 30)
#   RAMMS_PORT_BASE       URLab port block base (default: 5559); instance i gets
#                         slot = base + i*20: step=slot, state=slot+1, cameras=slot+2..9,
#                         ctrl=slot+10, info=slot+11
#   RAMMS_INSTANCE_DIR    This instance's folder, given to UE as -userdir: its Saved folder
#                         (logs, config, URLab shared memory) is <dir>\Saved. Default:
#                         RAMMS_INSTANCE_ROOT\inst<i> when that is set, otherwise
#                         <packaged>\Instances\inst<i>
#   RAMMS_INSTANCE_ROOT   Parent of the per-instance folders
#   RAMMS_REMOTE_CONTROL  1: Remote Control on, http = RAMMS_RC_PORT_BASE (30010) + i*100,
#                         websocket = http + 10 (instance 0: the editor's 30010 / 30020)
#   RAMMS_RTPS            1: the robot's RTPS on, in domain RAMMS_RTPS_DOMAIN_BASE (46) + i
#
# The bridge listens on every network interface and takes commands from anyone who can
# reach its port: add -URLabBindAddress=127.0.0.1 to keep it to this machine.
# doc/parallel_headless.md walks through running several instances.
#
# The log is <instance folder>\Saved\Logs\Ramms.log: a packaged Windows game has no
# console to write to.

param(
    [string]$Map = "Map_GraspTestURL",
    [int]$Instance = 0,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$Extra = @()
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
function Env([string]$Name, [string]$Default) { $v = [Environment]::GetEnvironmentVariable($Name); if ($v) { $v } else { $Default } }
function Log($msg) { Write-Host "[run_headless:$Instance] $msg" }

$Packaged = Env "RAMMS_PACKAGED" (Join-Path $RepoRoot "Packaged\Windows")
$Fps = [int](Env "RAMMS_FPS" "30")
$PortBase = [int](Env "RAMMS_PORT_BASE" "5559")
$PortStride = 20

# The game itself rather than the launcher stub beside it, so the wait and the
# exit code are the game's: Ramms.exe for Development, Ramms-Win64-<Config>.exe
# for the others.
$Binaries = Join-Path $Packaged "Ramms\Binaries\Win64"
$Exe = @(Get-ChildItem -Path $Binaries -Filter "Ramms*.exe" -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -match '^Ramms(-Win64-\w+)?\.exe$' })
if ($Exe.Count -eq 0) {
    throw "packaged build not found at '$Packaged' (run Scripts\package_windows.ps1, or set RAMMS_PACKAGED)"
}
if ($Exe.Count -gt 1) {
    # (Packaging copies over what is there. package_windows.ps1 clears the last one's binary first.)
    throw "'$Packaged' holds more than one build ($(($Exe | ForEach-Object Name) -join ', ')): delete the one that is not the last packaged"
}
$Exe = $Exe[0]

$Slot = $PortBase + $Instance * $PortStride
$CtrlPort = $Slot + 10
$InfoPort = $Slot + 11

# UE has no switch that names a Saved folder outright: -userdir moves the
# project's user folder, and Saved with it, to <dir>\Saved.
$InstanceDir = Env "RAMMS_INSTANCE_DIR" ""
if (-not $InstanceDir) {
    $Root = Env "RAMMS_INSTANCE_ROOT" ""
    $InstanceDir = if ($Root) { Join-Path $Root "inst$Instance" } else { Join-Path $Packaged "Instances\inst$Instance" }
}
New-Item -ItemType Directory -Force -Path $InstanceDir | Out-Null
$InstanceDir = (Resolve-Path $InstanceDir).Path
$SavedDir = Join-Path $InstanceDir "Saved"

# Puts a section (its header, then its Key=Value lines) into one of the
# instance's config files, in place of the section of that name if it has one.
function Set-Config([string]$File, [string]$Section, [string[]]$Lines) {
    $Ini = Join-Path $SavedDir "Config\Windows\$File"
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Ini) | Out-Null
    $Skip = $false
    $Kept = @(if (Test-Path $Ini) {
        foreach ($Line in Get-Content $Ini) {
            if ($Line.StartsWith("[")) { $Skip = $Line.StartsWith($Section) }
            if (-not $Skip) { $Line }
        }
    })
    Set-Content -Encoding ASCII -Path $Ini -Value ($Kept + $Section + $Lines + "")
}

# A Shipping build takes less from the command line: it ignores the map name
# (it opens the project's default map) and -ini: overrides. It does read the
# instance's own Saved\Config, so what it needs goes there: the map, as the
# default map, and Remote Control's ports, which are read once at startup.
if ($Exe.Name -like "*-Shipping.exe") {
    # The default map has to be a full package path. The package's manifest has
    # every map it holds; a full path (/Game/...) is taken as it is.
    $MapName, $MapOptions = $Map -split '(?=\?)', 2
    if (-not $MapName.StartsWith("/")) {
        $Pattern = "^Ramms/Content/((?:.*/)?" + [regex]::Escape($MapName) + ")\.umap"
        $Hit = Select-String -Path (Join-Path $Packaged "Manifest_UFSFiles_*.txt") -Pattern $Pattern -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $Hit) {
            throw "no map '$MapName' in the Shipping package at '$Packaged' (give its full path, /Game/..., if its manifest is gone)"
        }
        $MapName = "/Game/" + $Hit.Matches[0].Groups[1].Value
    }
    Set-Config "Engine.ini" "[/Script/EngineSettings.GameMapsSettings]" @(
        "GameDefaultMap=$MapName.$(($MapName -split '/')[-1])", "LocalMapOptions=$MapOptions")
}

$Optional = @()
$Summary = ""
if ((Env "RAMMS_REMOTE_CONTROL" "0") -eq "1") {
    $RcHttp = [int](Env "RAMMS_RC_PORT_BASE" "30010") + $Instance * 100
    $RcWs = $RcHttp + 10
    $Section = "[/Script/RemoteControlCommon.RemoteControlSettings]"
    Set-Config "RemoteControl.ini" $Section @("RemoteControlHttpServerPort=$RcHttp", "RemoteControlWebSocketServerPort=$RcWs")
    $Optional += @("-RCWebControlEnable",
        "-ini:RemoteControl:${Section}:RemoteControlHttpServerPort=$RcHttp",
        "-ini:RemoteControl:${Section}:RemoteControlWebSocketServerPort=$RcWs")
    $Summary += " remote_control=$RcHttp/$RcWs"
}
if ((Env "RAMMS_RTPS" "0") -eq "1") {
    $Domain = [int](Env "RAMMS_RTPS_DOMAIN_BASE" "46") + $Instance
    if ($Domain -gt 232) { throw "RTPS domain $Domain is past 232 (lower RAMMS_RTPS_DOMAIN_BASE)" }
    $Optional += @("-RammsRtps", "-RammsRtpsDomain=$Domain")
    $Summary += " rtps_domain=$Domain"
}

# The extra arguments as they were typed. PowerShell takes "-ini:Engine:..." for a
# parameter called ini with a value, and hands over two; and a value with a space
# in it has lost its quotes by now.
$Given = @()
for ($k = 0; $k -lt $Extra.Count; $k++) {
    $Arg = $Extra[$k]
    if ($Arg -match '^-ini:?$' -and $k + 1 -lt $Extra.Count) { $k++; $Arg = "-ini:" + $Extra[$k] }
    if ($Arg -match '\s' -and $Arg -notmatch '"') {
        $Arg = if ($Arg -match '^(-[^=\s]+=)(.*)$') { $Matches[1] + '"' + $Matches[2] + '"' } else { '"' + $Arg + '"' }
    }
    $Given += $Arg
}

$GameArgs = @($Map,
    "-RenderOffscreen", "-Unattended", "-NoSound",
    "-UseFixedTimeStep", "-FPS=$Fps", "-Deterministic",
    "-userdir=`"$InstanceDir`"",
    "-URLabInstanceIndex=$Instance", "-URLabPortBase=$PortBase", "-URLabPortStride=$PortStride",
    "-URLabCtrlPort=$CtrlPort", "-URLabInfoPort=$InfoPort") + $Optional + $Given

Log "map=$Map fps=$Fps step_port=$Slot state_port=$($Slot + 1) cam_base=$($Slot + 2)$Summary saved=$SavedDir exe=$($Exe.Name)"
$Process = Start-Process -FilePath $Exe.FullName -ArgumentList $GameArgs -NoNewWindow -Wait -PassThru
exit $Process.ExitCode
