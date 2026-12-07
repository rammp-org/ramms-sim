#!/usr/bin/env bash
# Builds the RammsRtps plugin's native library (espp's RTPS stack and the plugin's C++ facade) on a
# macOS or Linux host when its install is missing or no longer matches the plugin, so what you
# build or package has RTPS in it. setup_urlab.sh, build_linux.sh and package_linux.sh run it.
# (On Windows: Scripts\build_rtps_native.ps1.)
#
# Without an install the plugin still compiles, with RTPS left out: the build succeeds and the
# simulator has no RTPS ("RammsRtps: no native install for <Platform> ... Building without RTPS."
# in the build log). With a stale one (other pins in ThirdParty/versions.txt, or a changed
# ThirdParty/ramms_rtps_native) RammsRtps.Build.cs stops the build ("RammsRtps: the native install
# is stale"). This script makes the same checks and, when one fails, runs the plugin's own
# ThirdParty/build.sh, which fetches the pinned espp and rammp-rtps sources (network access).
# An install built from other sources on purpose (build.sh --allow-unpinned: UNPINNED=1 in its
# INSTALLED.txt) is left alone while Build.cs accepts it; --force rebuilds from the pins.
#
# Usage:
#   Scripts/build_rtps_native.sh [--platform Mac|Linux|LinuxArm64] [--force] [--check]
#
#   --platform  default: this host's (Mac on macOS; Linux, or LinuxArm64 on an arm64 host).
#               On an x86_64 Linux host, LinuxArm64 cross-compiles for aarch64 (a Jetson).
#   --force     build even when the install is current
#   --check     only report whether it is current: exit status 0 if so, 1 if not
#
# Environment:
#   UE_ROOT   Linux: the UE 5.8 root, whose bundled clang and libc++ build the library
#             (default: $HOME/UnrealEngine). Not used on macOS.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
THIRD_PARTY="$REPO_ROOT/Plugins/RammsRtps/ThirdParty"

PLATFORM=""
FORCE=0
CHECK=0
while [ $# -gt 0 ]; do
	case "$1" in
		--platform) PLATFORM="${2:-}"; shift 2 ;;
		--force) FORCE=1; shift ;;
		--check) CHECK=1; shift ;;
		*) echo "unknown argument: $1"; exit 2 ;;
	esac
done

log() { echo "[build_rtps_native] $*"; }

if [ ! -f "$THIRD_PARTY/build.sh" ]; then
	log "ERROR: Plugins/RammsRtps is not checked out ($THIRD_PARTY) - run: git submodule update --init --recursive"
	exit 1
fi

if [ -z "$PLATFORM" ]; then
	case "$(uname -s)" in
		Darwin) PLATFORM=Mac ;;
		Linux)
			case "$(uname -m)" in
				aarch64 | arm64) PLATFORM=LinuxArm64 ;;
				*) PLATFORM=Linux ;;
			esac
			;;
		*) log "ERROR: unsupported host $(uname -s) (on Windows run Scripts\\build_rtps_native.ps1)"; exit 2 ;;
	esac
fi

# The value of KEY in a KEY=VALUE file (versions.txt, INSTALLED.txt); empty when absent.
# (bash 3.2 compatible, macOS's own: no associative arrays.)
value_of() { # file key
	[ -f "$1" ] || return 0
	grep -E "^[[:space:]]*$2[[:space:]]*=" "$1" | head -1 | sed -E 's/^[^=]*=[[:space:]]*//; s/[[:space:]]+$//' || true
}

# The facade's source hash, as the plugin's ThirdParty/build.sh (facade_hash) and RammsRtps.Build.cs
# compute it: keep the three in step.
facade_hash() {
	local sha=sha256sum
	command -v sha256sum >/dev/null || sha="shasum -a 256"
	(cd "$1" && find . -type f | sed 's|^\./||' | grep -Ev '(^|/)\.' | LC_ALL=C sort |
		while IFS= read -r rel; do printf '%s\n' "$rel"; cat "$rel"; done) | $sha | cut -d' ' -f1
}

# --- the checks RammsRtps.Build.cs makes (CheckInstall there) ---
INSTALLED="$THIRD_PARTY/install/$PLATFORM/INSTALLED.txt"
REASONS=""
UNPINNED=0
FACADE_STALE=0
if [ ! -f "$INSTALLED" ]; then
	REASONS="no install for $PLATFORM"
else
	if [ "$(value_of "$INSTALLED" UNPINNED)" = 1 ]; then UNPINNED=1; fi
	for KEY in ESPP_REF RAMMP_RTPS_REF; do
		BUILT="$(value_of "$INSTALLED" "$KEY")"
		PINNED="$(value_of "$THIRD_PARTY/versions.txt" "$KEY")"
		if [ "$BUILT" != "$PINNED" ]; then
			REASONS="${REASONS:+$REASONS; }$KEY built ${BUILT:-(none)}, pinned ${PINNED:-(none)}"
		fi
	done
	if [ "$(value_of "$INSTALLED" FACADE_HASH)" != "$(facade_hash "$THIRD_PARTY/ramms_rtps_native")" ]; then
		FACADE_STALE=1
		REASONS="${REASONS:+$REASONS; }ramms_rtps_native changed since it was built"
	fi
fi
# Build.cs accepts an install built from other sources on purpose, as long as its facade is this one.
CURRENT=0
if [ -z "$REASONS" ]; then CURRENT=1; fi
if [ "$UNPINNED" = 1 ] && [ "$FACADE_STALE" = 0 ]; then CURRENT=1; fi

if [ "$CHECK" = 1 ]; then
	if [ "$CURRENT" = 1 ]; then log "$PLATFORM install is current"; exit 0; fi
	log "$PLATFORM install is not current: $REASONS"
	exit 1
fi
if [ "$CURRENT" = 1 ] && [ "$FORCE" = 0 ]; then
	if [ "$UNPINNED" = 1 ]; then
		log "$PLATFORM install was built from local sources (UNPINNED=1): left as it is (--force rebuilds it from the pins)"
	else
		log "$PLATFORM install is current - nothing to build"
	fi
	exit 0
fi

if [ "$FORCE" = 1 ]; then log "$PLATFORM - building (--force)"; else log "$PLATFORM - $REASONS: building"; fi
if [ "$PLATFORM" = Mac ]; then
	bash "$THIRD_PARTY/build.sh" --platform Mac
else
	# Unreal's bundled clang and libc++: the C++ runtime the Unreal module links.
	UE_ROOT="${UE_ROOT:-$HOME/UnrealEngine}"
	bash "$THIRD_PARTY/build.sh" --platform "$PLATFORM" --engine "$UE_ROOT"
fi
log "$PLATFORM - done; rebuild the target (and restart the editor) to compile RTPS in"
