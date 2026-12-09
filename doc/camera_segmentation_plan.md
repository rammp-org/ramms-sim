# Camera segmentation: class masks in CameraCapture

**Status (2026-12-09): built, except instance ids.** A per-camera semantic class mask beside colour, depth and motion landed 2026-10-28; the RMSS mask stream landed 2026-11-15. The living references are CameraCapture's README, [Segmentation](https://github.com/finger563/unreal-camera-capture#segmentation), RammsWorldGen's README, [Segmentation labels](https://github.com/rammp-org/ramms-worldgen#segmentation-labels), [SEGMENTATION.md](../Scripts/pie_tests/camera_capture/SEGMENTATION.md) (the PIE run and its results) and, for the stream, [remote_and_scripting.md](remote_and_scripting.md#ramms-tools-remote-control-api).

## Decisions

- **Its own capture, not a spare channel of the motion pass.** The plan of 2026-10-07 put the class id in the B channel of `M_DmvCapture`, which cannot be edited safely (below). Instead each camera has a second, unlit capture whose `M_SegStencil` writes the custom-depth stencil to R and 1 to G (a frame where the material did not run is dropped) into an `RTF_RGBA16f` target, exact for 0 to 255. One cheap render per camera; the mask is on the colour grid.
- **Labels are tags**: component tag `seg:<Class>`, else the actor's, else the first matching `ActorClassRules` entry, else `UntaggedClass`; otherwise 0, unlabelled. RammsWorldGen tags what it generates and does not depend on CameraCapture.
- **The class table is project config** (`Config/DefaultGame.ini`, `[/Script/CameraCapture.CameraCaptureSegmentationSettings]`): 149 fine classes with pinned values, rolling up to 29 coarse ones, so masks from different runs agree.
- **Exact values**: 8-bit PNG masks with `segmentation_classes.csv` / `.json` beside them, not float EXR. Nearest neighbour everywhere (render target, resampling, the RMSS sink), because interpolating a label invents classes; one colour per class in the UI (`M_SegmentationColormap`), never a ramp, because classes have no order.
- **The stream uses existing RMSS types**: `FrameData` (0x11), `fmt` `mono8`, channel C+300, `mask/<name>`, the table in the metadata (`classes`, `reserved`, `NumSegmentIDs`). The plan expected a `VERSION` bump; none was needed.
- **Custom depth with stencil** (`r.CustomDepth=3`): the subsystem raises it while segmentation is on. Since 2026-10-30 `Config/DefaultEngine.ini` sets it for the whole project (it came in with the UI branch), so in RAMMS it is always on.
- **Shared stencil**: while segmentation is on, every primitive renders custom depth with its class value, overwriting other stencils until it turns off; values in `ReservedStencilValues` are never handed out or overwritten.

## Editing M_DmvCapture

Edit it in the material editor only. Three scripted attempts to move the velocity between channels produced structurally identical graphs that returned scene colour: `SceneTexture:Velocity` is valid at one point in the post-process stack, and a duplicate does not inherit whatever makes it valid there. **Acceptance test for any change:** a static camera must read `|velocity|` near 0. On 2026-10-07 the material gave 0.00031 static and 0.01264 rotating at 60 deg/s, uncorrelated with luminance; every broken variant gave 0.48 static, correlating +0.9 with luminance (it was showing the picture).

## Why not instance ids (yet)

A post-process material is a full-screen pass with no primitive being shaded, so `PerInstanceCustomData` and `CustomPrimitiveData` mean nothing in it. More than 255 ids would need a material function in every mesh's material, or a pass overriding materials scene-wide. The planned route is the class mask plus the depth plane, matched against each instance's bounds.

## What landed

| Item | Where | PR |
|---|---|---|
| Segmentation pass, class table, tag labels, PNG masks | CameraCapture `UCameraCaptureSegmentationSubsystem`, `M_SegStencil` | finger563/unreal-camera-capture#15 |
| Labels on generated worlds | RammsWorldGen `URammsSegmentationLabels` | rammp-org/ramms-worldgen#5 |
| RAMMS class table, PIE run | `Config/DefaultGame.ini`, `Scripts/pie_tests/camera_capture/` | rammp-org/ramms-sim#94 |
| Classes and Coarse views in the camera capture panel | RammsUI | rammp-org/ramms-ui#43 |
| Mask over RMSS (`bStreamSegmentation`), sensor rigs, client | RammsStreaming, RammsCore, ramms-tools | rammp-org/ramms-streaming#7, rammp-org/ramms-core#62, rammp-org/ramms-tools#16 |
| Received masks sampled nearest, drawn only where there is a mask | RammsStreaming, RammsUI | rammp-org/ramms-streaming#11, rammp-org/ramms-ui#69 |

## Left open

- Instance ids: not started.
- Stencil coordination: the project reserves no values. RammsUI's `URammsCameraProjectorComponent` defaults to `TargetStencilValue` 200 and `PGMCustomStencilValue` 1, and 1 is the `Person` class.
- No rendered automation test (known stencils on known actors land on their pixels; no unassigned value appears). Today: `CameraCapture.Segmentation.*`, `Ramms.Sensing.Streams.Conventions` and the manual PIE run.
- Glass and water take the class of what is behind them.
- The ToF/Sonar and Lumen before/after check the plan asked for with custom depth on is not recorded.
