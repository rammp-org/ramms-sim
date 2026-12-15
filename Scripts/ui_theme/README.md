# The HUD's theme

The sim's HUD draws in the theme `/Game/UI/Themes/UI_RammsSimTheme` (a `URammsUIStyle` data asset),
named in `Config/DefaultGame.ini` as `Style` under `[/Script/RammsUI.RammsControlHUDSettings]`.
Edit its colours, type sizes, spacing and control sizes in the editor. The HUD uses it as it is,
since its Hud Look is Sim.

**Tools > RAMMS Theme Editor** is the place to do it:
- it shows the robot panel drawn in the theme;
- it lists every value of the theme with the C++ that reads it;
- it points a value out in magenta, in its preview and on the HUD in PIE.

An edit, there or in the asset's own editor, shows on the HUD in PIE at once. **Save** writes the
asset. The
[RammsUI README](https://github.com/rammp-org/ramms-ui#the-theme-editor--rammsuieditor) has the
details.

Without the asset (not cooked, moved) the HUD warns and looks the same: the plugin builds the Sim look in code
(`URammsUIStyle::CreateSimTheme`, over the fonts of the plugin's `UI_DarkTheme`). The asset was
made from exactly that and started out identical.

`sim_theme.py` makes the asset and compares it with the code-built look:

```powershell
$env:RAMMS_THEME_ACTION = "diff"   # or "make", which refuses to replace an existing asset
& "$UE\Engine\Binaries\Win64\UnrealEditor-Cmd.exe" "$PWD\Ramms.uproject" -run=pythonscript -script="$PWD\Scripts\ui_theme\sim_theme.py" -unattended -nullrhi
```

`diff` logs every value that differs from the code-built look to `Saved/Logs/Ramms.log`
(`LogPython: RAMMS theme: ...`), then a count. 0 means the asset still matches the code-built look.
Read the log, not the exit code: the commandlet exits 0 either way. A new `URammsUIStyle` property
must be added to `PROPERTIES` in the script.
