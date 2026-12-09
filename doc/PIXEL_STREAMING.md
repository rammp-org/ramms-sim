# Pixel Streaming — Setup & Usage

View and drive the RAMMS sim from any web browser (desktop, tablet, phone —
mouse/keyboard/touch/gamepad all forward into the sim). Built on Unreal's
**Pixel Streaming 2** engine plugin (WebRTC): the sim encodes its viewport
with the GPU's hardware encoder and streams it to browsers; browser input
streams back over the same connection.

This is the practical how-to. Watching headless cluster instances is planned work in
[Parallel simulation](PARALLEL_SIM_PLAN.md#live-viewing-of-cluster-instances). The operator
interface, RammpUI, streams itself another way: see
[RammpUI: the operator interface](#rammpui-the-operator-interface).

Status by platform (2026-12-09):

| Platform | Status |
|----------|--------|
| Windows | **Checked end to end** 2026-08-05 (RTX, NVENC H264): view and drive, reconnects |
| macOS | `-game` streaming confirmed 2026-08-19 with VP8 (`Scripts/ps_probe`). H264 through VideoToolbox was not confirmed. Packaged runs: see [Packaged-build gotchas](#packaged-build-gotchas-mac-test-campaign-2026-08-19) |
| Linux | Not checked. Linux builds include Pixel Streaming, but no Linux run has been recorded |
| LinuxArm64 | Not available: Pixel Streaming 2 has no LinuxArm64 build, so RAMMS leaves it out there. On the Jetson, the operator interface streams with its own streamer, which works there: see [RammpUI](#rammpui-the-operator-interface) |

## Architecture (30 seconds)

Two processes plus a browser:

```
┌──────────────┐   ws://host:8888    ┌───────────────────┐    http://host:8080
│  RAMMS sim   │ ──────────────────► │ Signalling server │ ◄──────────────────  Browser(s)
│  (streamer)  │                     │  (Node, + web UI) │
└──────┬───────┘                     └───────────────────┘
       │                WebRTC (video out / input back, UDP, peer-to-peer)
       └────────────────────────────────────────────────────────────────────►  Browser(s)
```

The signalling server only brokers the connection; video flows directly
sim → browser. Multiple browsers can watch the same streamer.

## One-time setup: signalling server

Requires **Node.js** (18+). Clone Epic's infrastructure at the branch
matching the engine (**UE5.8**) and build it:

```bash
git clone -b UE5.8 https://github.com/EpicGamesExt/PixelStreamingInfrastructure
cd PixelStreamingInfrastructure
npm install && npm run build
```

The PixelStreaming2 plugin is already enabled in `Ramms.uproject` — no
project setup is needed on the UE side.

## Running

### 1. Start the signalling server

```bash
cd PixelStreamingInfrastructure/SignallingWebServer
node ./dist/index.js --serve --http_root ./www --player_port 8080 --streamer_port 8888
```

Leave it running. Order doesn't matter — the sim reconnects automatically.

### 2. Launch the sim with streaming enabled

Add `-PixelStreamingConnectionURL=ws://127.0.0.1:8888` to any `-game` (or
packaged) launch. Any map works; `Map_Demo` shown here.

**Windows (PowerShell):**

```powershell
$UE = "C:\Program Files\Epic Games\UE_5.8"
& "$UE\Engine\Binaries\Win64\UnrealEditor.exe" "$PWD\Ramms.uproject" Map_Demo `
  -game -windowed -resx=1280 -resy=720 `
  -PixelStreamingConnectionURL=ws://127.0.0.1:8888 -log
```

**macOS:**

```bash
UE="/Users/Shared/Epic Games/UE_5.8"
"$UE/Engine/Binaries/Mac/UnrealEditor.app/Contents/MacOS/UnrealEditor" \
  "$PWD/Ramms.uproject" Map_Demo -game -windowed -resx=1280 -resy=720 \
  -PixelStreamingConnectionURL=ws://127.0.0.1:8888 -log
```

> macOS gotchas: launch the binary **inside**
> `UnrealEditor.app/Contents/MacOS/` (the bare `Engine/Binaries/Mac/
> UnrealEditor` stub fails with "Failed to find game directory"), and `-game`
> logs go to `~/Library/Logs/Ramms/Ramms.log`, not the project's Saved dir.
> The first `-game` boot compiles shaders for many minutes; later boots are
> ~a minute. If the video stays black on a Mac, add
> `-PixelStreamingEncoderCodec=VP8`: the 2026-08-19 check streamed with VP8.

**Linux (packaged build, headless):**

```bash
./Ramms.sh Map_Demo -RenderOffscreen \
  -PixelStreamingConnectionURL=ws://<signalling-host>:8888 -log
```

`-RenderOffscreen` renders without a window — the cluster mode. Not yet run on
Linux. `Scripts/run_headless.sh` has no Pixel Streaming option of its own, but
it passes extra arguments through:
`Scripts/run_headless.sh Map_GraspTestURL 0 -PixelStreamingConnectionURL=ws://<signalling-host>:8888`.

Successful connection shows in the sim log as
`LogEpicRtcWebsocket: Websocket connection made to: ws://...`, and in the
signalling log as a `DefaultStreamer` registration. RAMMS also logs
`Pixel Streaming: switched default streamer to the viewport MediaCapture
producer` — see [Hardening](#how-ramms-hardens-the-video-path).

### 3. View and drive

Open **http://127.0.0.1:8080** and click into the page. Video streams out;
mouse/keyboard/touch stream back in (WASD drives the chair). From other
devices on the LAN use this machine's IP instead of `127.0.0.1`. More
viewers would be more tabs/devices pointed at the same URL (untried with RAMMS; see
[Multiple viewers and demos](#multiple-viewers-and-demos)).

The ⓘ button on the player page opens live session stats (codec, bitrate,
RTT, resolution) — the first place to look when something seems off.

## Useful flags

| Flag | Effect |
|------|--------|
| `-PixelStreamingConnectionURL=ws://host:8888` | Enable streaming and point at the signalling server (required — must be on the command line at boot) |
| `-RenderOffscreen` | Render with no local window (headless nodes) |
| `-resx=1920 -resy=1080` | Stream resolution follows the viewport size |
| `-PixelStreamingEncoderCodec=H264\|AV1\|VP9\|VP8` | Encoder codec; default H264 (hardware). Leave at default unless you have a reason |
| `-PixelStreamingHudStats` | On-screen per-peer streaming stats in the sim |
| `-PixelStreamingLogStats=true` | Per-second WebRTC stats to the log |

Security defaults for shared or pipeline-watching pages: leave
`-AllowPixelStreamingCommands` off, and give watch-only viewers a frontend
with input turned off.

## Multiple viewers and demos

Each browser on the player page is its own WebRTC peer of the same streamer,
so every extra tab or device gets the same view. Pixel Streaming supports
this; several viewers of one RAMMS stream have not been tried. For a booth or a demo you
need a machine running the sim, the signalling server, and any number of
screens, tablets or phones pointed at `http://<host>:8080`. Turn input off on
the frontends of watch-only screens, so only one device drives.

Beyond a handful of viewers, or on weak conference Wi-Fi, Epic's
PixelStreamingInfrastructure includes an SFU (selective forwarding unit). It
fans one stream out to many peers, with simulcast quality tiers for H264 and
VP8. The SFU has not been set up or tested with RAMMS. There is no
one-command booth kit (view-only frontend config, SFU and compose file) yet.

## How RAMMS hardens the video path

Stock Pixel Streaming 2 (UE 5.8) captures **every Slate window's backbuffer,
unfiltered**. Any extra window — e.g. a persistent notification toast such
as the AssetGuideline "Missing Project Settings!" popup — alternates with
the game viewport in the capture pipeline, forcing it to rebuild every frame.
Result: signalling, input, and audio work but video stays **permanently
black with zero errors logged**, on every platform. This bit both Mac and
Windows dev runs of RAMMS before it was root-caused (see
[Background](#background-why-the-video-went-black)).

RAMMS therefore swaps the default streamer's video producer to the
**viewport MediaCapture producer**, which captures only the scene viewport
and is immune to extra windows. This happens automatically at startup
(`Source/Ramms/RammsPixelStreamingSetup.cpp`) whenever a connection URL is
given; it is a no-op in editor/PIE and on platforms without the plugin.
Packaged builds were never affected (the toast is editor-module-only).

In the editor, Pixel Streaming 2 logs `LogPixelStreaming2RTC: Error: Cannot
set target window - GEngine is not valid.` every time it creates a streamer
(the editor's own streamer at startup, and the PIE streamer on each Play):
its input handler looks for the game viewport through `UGameEngine`, and the
editor's engine is a `UEditorEngine`. The streamers pick their window later,
so the error is harmless. RAMMS mutes that log category only while those
streamers are created and then restores it (`InstallEditorStreamerLogFilter`
in the same file); `-game` and packaged runs are untouched.

## Troubleshooting

**"WebRTC connected, waiting for video" (input works, screen black):**

1. Confirm the RAMMS producer-swap log line appeared
   (`Pixel Streaming: switched default streamer to the viewport MediaCapture
   producer`). If it's missing, the hardening didn't run — check that the
   connection URL was on the command line (not added later) and the log for
   `LogRamms` warnings.
2. Open `chrome://webrtc-internals` in the viewing browser: if there is **no
   inbound-rtp video stat at all**, the encoder never produced a packet —
   sim-side capture problem. If frames are received but the page is black,
   it's a frontend/browser issue (click into the page; check autoplay).
3. Check the sim log for `LogAVCodecs` errors (encoder init failures) and
   repeated `PixelCaptureMediaCapture_N will be destroyed` warnings during
   the session (capture-pipeline churn — the extra-window symptom).
4. Verbose logging for the whole video path:
   `-LogCmds="LogPixelStreaming2RTC Verbose, LogPixelCapture Verbose,
   LogMediaIOCore Verbose, LogAVCodecs Verbose"`.

**Browser says "gave up waiting for DefaultStreamer":** the sim wasn't
connected yet (first boot compiles shaders for minutes). Click to retry once
the sim log shows the websocket connection.

**No connection from other devices:** open TCP 8080/8888 on the host
firewall; WebRTC media needs UDP reachability between browser and sim
machine (on typical LANs this is direct; across networks a TURN relay may
be needed. For clusters that is an open question in
[Parallel simulation](PARALLEL_SIM_PLAN.md#open-questions)).

**NPCs T-posing in `-game` (historical):** unrelated to streaming — an anim
graph node lived in an Editor-type module and broke crowd anim blueprints in
uncooked `-game` runs. Fixed 2026-08-05 in the RammsCrowd plugin
(`RammsCrowdUncooked` UncookedOnly module + CoreRedirect). If it recurs,
check the log for `LoadErrors` naming `AnimGraphNode_RammsFootPlacement`.

## Headless verification without a browser (`Scripts/ps_probe/`)

A real WebRTC player (pure-TS stack, no native deps) that subscribes to the
first streamer and counts received video RTP — the cluster instance-health
check, CI-able:

```bash
cd Scripts/ps_probe && npm install
node ps_probe.mjs ws://<signalling-host>:<player-port> 10
```

Exit codes: **0** = video flowing (prints packet/byte counts), **2** =
connected but no video received, **1** = no streamer registered / handshake
failed. On exit 2, read the sim-side log next: `Starting media capture`
present but only an *audio* (Opus) encoder line at player join ⇒ the video
encoder never initialized — on cluster nodes that almost always means NVENC
is not visible in the container (`apptainer exec --nv ramms.sif sh -c
'ldconfig -p | grep -i nvidia-encode'`; retest with
`-PixelStreamingEncoderCodec=VP8` to confirm the rest of the chain via
software encode). `No viewport could be found` or `capture hit an error` ⇒
producer-side; note the engine does NOT retry capture after an error.

## Packaged-build gotchas (Mac test campaign, 2026-08-19)

- The Mac `-archive` output is a bare `.app` without staged content; run
  the real package from `Saved/StagedBuilds/Mac/Ramms.app`.
- URLab's third-party dylibs (libzmq/mujoco/coacd) were **not staged** into
  Mac packages in that campaign: an instant dyld abort on `libzmq.5.dylib`.
  Our URLab fork now adds them as runtime dependencies on Mac
  (`URLab.Build.cs`, branch `ramms/v0.6.0-beta`, commit 41fd7cc,
  2026-09-11). A Mac package has not been tested since. If the abort comes
  back, copy `third_party/install/*/lib/*.dylib` into `Contents/MacOS/`.
- Cooked Metal SM6 is hard-disabled on M1 chips (`MetalRHI`:
  `bSupportsSM6 = !AdapterName.Contains("M1")`, macOS 15+) and we cook
  SM6-only, so **packaged runs are impossible on M1 Macs** even windowed;
  the editor is unaffected. Do packaged validation on Linux/Windows (or an
  M2+ Mac).

## RammpUI: the operator interface

**Status: done, and tested on the Jetson.**
[RammpUI](https://github.com/rammp-org/rammp-ui), the operator interface on
the chair's Jetson AGX Orin, streams its screen to phones, tablets and laptops
on the robot's network, and one viewer at a time can drive it.
- **On the Jetson** (2026-12-07, rammp-org/rammp-ui#115): with fingers sent from
  a WebRTC viewer, a tap opened Settings, one-finger drags scrolled it and
  orbited the 3D view, and a two-finger spread zoomed in. The browser clip in
  RammpUI's README was recorded from a Jetson running v0.3.0.
- **On a test bench** (`Scripts/UIStream/test/run.sh`, headless Chromium
  viewers): the picture, taps and drags to the pixel, two viewers and handing
  control over, and dropped connections.

It does not use Unreal's Pixel Streaming, because Pixel Streaming 2 cannot
ship in a LinuxArm64 build:
- its modules allow Win64, Linux (x86_64), Mac, Android and iOS only;
- its WebRTC library, EpicRtc, ships no Linux aarch64 build, and its source
  is not public;
- its hardware encoders are the desktop NVENC/AMF paths, not the Jetson's.

So RammpUI streams its own screen.
- **Frames.** `rammpui-stream.sh` takes the frames RammpUI hands it over a
  local link (`127.0.0.1:30040`), with or without a screen.
- **Encode and send.** It encodes them with the Jetson's hardware H.264
  encoder (`nvv4l2h264enc`) in GStreamer and sends them to each browser
  through its own `webrtcbin`. Viewers (four by default) share one capture and
  one encode, which run only while someone watches.
- **Page and signalling** are served on port 8080.
- **Control.** One viewer at a time can take control: fingers are applied as
  touches, and mouse and scroll events as the mouse.

How to run it: rammp-ui's
[Streaming the UI to other devices](https://github.com/rammp-org/rammp-ui/blob/main/doc/jetson.md#streaming-the-ui-to-other-devices).

| What | PR |
|---|---|
| The streamer: GStreamer, hardware H.264, viewer page, optional single-viewer control | rammp-org/rammp-ui#100 (2026-12-04) |
| `/status` and the UI stream row in Settings › Connections | rammp-org/rammp-ui#101 |
| Scrolling from the viewer | rammp-org/rammp-ui#102 |
| Frames and input over a local link from inside RammpUI, also with no screen | rammp-org/rammp-ui#105 |
| A phone's or tablet's fingers as touches (scroll, pinch) | rammp-org/rammp-ui#115 (2026-12-07) |

A RammpUI on Windows does not enable Pixel Streaming 2 either
(`RammpUI.uproject`). Every viewer sees the operator's screen: sessions of
their own for caregivers or clinicians have not been built.

## Background: why the video went black

Found 2026-08-05 on Windows and proven both ways. In `-game` launches of the
editor binaries, the Fab CitySampleCrowd pack's AssetGuideline
(`CitySampleCrowdAssetGuideline_VT_StaticLighting`) asks for
`r.VirtualTextures=True`. This project sets it False on purpose, so the
editor shows a persistent "Missing Project Settings!" toast: a second Slate
window. UE 5.8's `FVideoProducerBackBuffer` pushes every Slate window's
backbuffer. The 1146x161 toast then alternated with the 1280x720 viewport
each frame, and `FVideoCapturer` took each alternation for a resolution
change. It rebuilt the capture pipeline every frame: about five
`PixelCaptureMediaCapture` objects destroyed per frame. The encoder's "no
data yet" paths return success silently. The result: signalling, input and
audio worked, the video stayed black, and nothing was logged. Minimizing the
toast brought the video back within a second.

The 2026-08-04 conclusion that Pixel Streaming did not work on a Mac was the
same bug (confirmed 2026-08-19).

- **The fix** is the viewport producer swap
  ([How RAMMS hardens the video path](#how-ramms-hardens-the-video-path),
  rammp-org/ramms-sim#34).
- **Editor hygiene.** "Remove Guideline" on the toast strips the guideline
  from your local copy of the pack, and "Dismiss" hides it for the session.
  The pack is not in the repository, so each checkout has its own copy. Do
  not flip `r.VirtualTextures` to quiet the toast.
- **Upstream.** `FVideoProducerBackBuffer` needs a game-viewport window
  filter. No report to Epic has been recorded.
