#!/usr/bin/env bash
# Launches one headless-but-rendering RAMMS instance from a packaged Linux
# build: no display server, but a real Vulkan RHI so cameras render and the
# ToF/sonar GPU ray-tracing path works (this is NOT -NullRHI — NullRHI kills
# cameras and silently degrades ToF/sonar to the CPU line-trace fallback,
# which has different semantics). Scripts/run_headless.ps1 is the Windows
# twin, with the same ports, folders and switches.
#
# Usage:
#   Scripts/run_headless.sh [MAP] [INSTANCE] [extra UE args...]
#
#   MAP       Map name, with any ?options (default: Map_GraspTestURL, the
#             smallest map with a URLab bridge)
#   INSTANCE  Instance index on this host (default: 0). Picks the instance's
#             own folder (its Saved: logs, config, URLab shared memory) and
#             every per-instance port below.
#
# Environment:
#   RAMMS_PACKAGED  Packaged build root (default: <repo>/Packaged/Linux, or
#                   <repo>/Packaged/LinuxArm64 on an arm64 machine)
#   RAMMS_FPS       Fixed render framerate (default: 30). Paired with
#                   -UseFixedTimeStep so camera frames keep a fixed phase
#                   relationship to URLab Direct-mode physics steps.
#   RAMMS_PORT_BASE URLab port block base (default: 5559 = upstream PortBase).
#                   Instance i gets slot = base + i*20, laid out as
#                   step=slot+0, state=slot+1, cameras=slot+2..slot+9
#                   (CamBasePort + camera index), ctrl=slot+10, info=slot+11.
#   RAMMS_INSTANCE_DIR  This instance's folder, given to UE as -userdir: its
#                   Saved folder (logs, config, URLab shared memory) is
#                   <dir>/Saved. Default: RAMMS_INSTANCE_ROOT/inst<i> when that is
#                   set; otherwise <packaged>/Instances/inst<i>, or, in a
#                   container or when the packaged tree is read-only,
#                   ./RammsInstances/inst<i> (on SLURM the submit directory).
#   RAMMS_INSTANCE_ROOT Parent of the per-instance folders (e.g. a scratch mount).
#   RAMMS_REMOTE_CONTROL  1: turn on Remote Control (HTTP and WebSocket), which
#                   is off outside the editor, on per-instance ports:
#                   http = RAMMS_RC_PORT_BASE (default 30010) + i*100, websocket =
#                   http + 10, so instance 0 keeps the editor's 30010 / 30020 and
#                   no instance takes RMSS's 30030.
#   RAMMS_RTPS      1: turn on the robot's RTPS (-RammsRtps) in its own domain,
#                   RAMMS_RTPS_DOMAIN_BASE (default 46) + i.
#
# The bridge listens on every network interface and takes commands from anyone who
# can reach its port: add -URLabBindAddress=127.0.0.1 to keep it to this machine.
# doc/parallel_headless.md walks through running several instances.
#
# Since URLab v0.6.0-beta the -URLabInstanceIndex/-URLabPortBase/
# -URLabPortStride/-URLabStepPort/-URLabStatePort/-URLabCamBasePort switches
# are native (Bridge/BridgeServerConfigUtils.cpp ApplyEnvAndCommandLineOverrides);
# only -URLabCtrlPort/-URLabInfoPort for the legacy subscriber remain as our
# own addition (committed on our URLab fork branch ramms/v0.6.0-beta). The
# bridge's own INI lives inside the plugin dir and is shared by every instance
# on a host, so the command line is the only per-instance channel. Clients
# learn actual camera ports from the handshake.
#
# UE has no switch that names a Saved folder outright: -userdir=<dir> moves the
# project's user folder, and Saved with it, to <dir>/Saved (-saveddirsuffix only
# renames it inside the package, which a read-only image cannot take).
#
# A Shipping build takes less from the command line: it ignores the map name
# (it opens the project's default map) and -ini: overrides. It does read the
# instance's own Saved/Config, so what it needs goes there: the map, as the
# default map, and Remote Control's ports, which are read once at startup.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MAP="${1:-Map_GraspTestURL}"
INSTANCE="${2:-0}"
shift $(( $# > 2 ? 2 : $# )) || true

case "$(uname -m)" in
	aarch64 | arm64) PLATFORM=LinuxArm64 ;;
	*) PLATFORM=Linux ;;
esac
PACKAGED="${RAMMS_PACKAGED:-$REPO_ROOT/Packaged/$PLATFORM}"
FPS="${RAMMS_FPS:-30}"
PORT_BASE="${RAMMS_PORT_BASE:-5559}"
PORT_STRIDE=20

log() { echo "[run_headless:$INSTANCE] $*"; }

# Ramms.sh, or Ramms-Arm64.sh in a LinuxArm64 package.
LAUNCHER="$PACKAGED/Ramms.sh"
[ -f "$LAUNCHER" ] || LAUNCHER="$PACKAGED/Ramms-Arm64.sh"
if [ ! -f "$LAUNCHER" ]; then
	log "ERROR: packaged build not found at '$PACKAGED' (run Scripts/package_linux.sh, or set RAMMS_PACKAGED)"
	exit 1
fi

# step/state/cam derive in-engine from index*stride (DerivePorts); ctrl/info
# are the legacy subscriber's slots at the top of the same block.
SLOT=$(( PORT_BASE + INSTANCE * PORT_STRIDE ))
CTRL_PORT=$(( SLOT + 10 ))
INFO_PORT=$(( SLOT + 11 ))

# The packaged tree for a build on a writable disk. A container's image is
# read-only (or, with --writable-tmpfs, a small in-memory overlay that is gone at
# exit), so there the working directory takes it.
if [ -n "${RAMMS_INSTANCE_DIR:-}" ]; then
	INSTANCE_DIR="$RAMMS_INSTANCE_DIR"
elif [ -n "${RAMMS_INSTANCE_ROOT:-}" ]; then
	INSTANCE_DIR="$RAMMS_INSTANCE_ROOT/inst$INSTANCE"
elif [ -n "${APPTAINER_CONTAINER:-${SINGULARITY_CONTAINER:-}}" ] || [ ! -w "$PACKAGED" ]; then
	INSTANCE_DIR="$PWD/RammsInstances/inst$INSTANCE"
else
	INSTANCE_DIR="$PACKAGED/Instances/inst$INSTANCE"
fi
mkdir -p "$INSTANCE_DIR"
INSTANCE_DIR="$(cd "$INSTANCE_DIR" && pwd)"
SAVED_DIR="$INSTANCE_DIR/Saved"

# Puts a section (its header, then its Key=Value lines) into one of the
# instance's config files, in place of the section of that name if it has one.
# The config folder is named for the platform: Linux, or LinuxArm64 on arm64.
set_config() {
	local FILE="$1" SECTION="$2" PLATFORM_DIR INI
	shift 2
	for PLATFORM_DIR in Linux LinuxArm64; do
		INI="$SAVED_DIR/Config/$PLATFORM_DIR/$FILE"
		mkdir -p "$(dirname "$INI")"
		touch "$INI"
		awk -v section="$SECTION" '/^\[/ { skip = (index($0, section) == 1) } !skip' "$INI" > "$INI.tmp"
		printf '%s\n' "$SECTION" "$@" "" >> "$INI.tmp"
		mv "$INI.tmp" "$INI"
	done
}

if compgen -G "$PACKAGED/Ramms/Binaries/Linux*/Ramms-*-Shipping" > /dev/null; then
	# The default map has to be a full package path. The package's manifest has
	# every map it holds; a full path (/Game/...) is taken as it is.
	MAP_NAME="${MAP%%\?*}"
	MAP_OPTIONS="${MAP#"$MAP_NAME"}"
	if [[ "$MAP_NAME" != /* ]]; then
		# (No match, or no manifest, is the message below rather than set -e's silent exit.)
		MAP_PATH="$(cat "$PACKAGED"/Manifest_UFSFiles_*.txt 2> /dev/null | tr -d '\r' \
			| sed -n "s#^Ramms/Content/\(\(.*/\)\{0,1\}$MAP_NAME\)\.umap.*#/Game/\1#p" | head -n 1 || true)"
		if [ -z "$MAP_PATH" ]; then
			log "ERROR: no map '$MAP_NAME' in the Shipping package at '$PACKAGED' (give its full path, /Game/..., if its manifest is gone)"
			exit 1
		fi
		MAP_NAME="$MAP_PATH"
	fi
	set_config Engine.ini '[/Script/EngineSettings.GameMapsSettings]' \
		"GameDefaultMap=$MAP_NAME.${MAP_NAME##*/}" "LocalMapOptions=$MAP_OPTIONS"
fi

OPTIONAL=()
SUMMARY=""
if [ "${RAMMS_REMOTE_CONTROL:-0}" = 1 ]; then
	RC_HTTP=$(( ${RAMMS_RC_PORT_BASE:-30010} + INSTANCE * 100 ))
	RC_WS=$(( RC_HTTP + 10 ))
	RC_SECTION='[/Script/RemoteControlCommon.RemoteControlSettings]'
	set_config RemoteControl.ini "$RC_SECTION" \
		"RemoteControlHttpServerPort=$RC_HTTP" "RemoteControlWebSocketServerPort=$RC_WS"
	OPTIONAL+=(-RCWebControlEnable
		"-ini:RemoteControl:$RC_SECTION:RemoteControlHttpServerPort=$RC_HTTP"
		"-ini:RemoteControl:$RC_SECTION:RemoteControlWebSocketServerPort=$RC_WS")
	SUMMARY+=" remote_control=$RC_HTTP/$RC_WS"
fi
if [ "${RAMMS_RTPS:-0}" = 1 ]; then
	DOMAIN=$(( ${RAMMS_RTPS_DOMAIN_BASE:-46} + INSTANCE ))
	if [ "$DOMAIN" -gt 232 ]; then
		log "ERROR: RTPS domain $DOMAIN is past 232 (lower RAMMS_RTPS_DOMAIN_BASE)"
		exit 1
	fi
	OPTIONAL+=(-RammsRtps "-RammsRtpsDomain=$DOMAIN")
	SUMMARY+=" rtps_domain=$DOMAIN"
fi

log "map=$MAP fps=$FPS step_port=$SLOT state_port=$(( SLOT + 1 )) cam_base=$(( SLOT + 2 ))$SUMMARY saved=$SAVED_DIR"
exec "$LAUNCHER" "$MAP" \
	-RenderOffscreen -Unattended -NoSound -stdout -UTF8Output \
	-UseFixedTimeStep -FPS="$FPS" -Deterministic \
	-userdir="$INSTANCE_DIR" \
	-URLabInstanceIndex="$INSTANCE" -URLabPortBase="$PORT_BASE" -URLabPortStride="$PORT_STRIDE" \
	-URLabCtrlPort="$CTRL_PORT" -URLabInfoPort="$INFO_PORT" \
	${OPTIONAL[@]+"${OPTIONAL[@]}"} \
	"$@"
