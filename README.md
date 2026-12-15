# MouseChord

**Turn your mouse buttons into shortcuts for Windows.** Switch apps with one thumb press, hold a button and scroll to change volume, or record a sequence of keys and clicks.

[![Windows checks](https://github.com/shdra06/MouseChord/actions/workflows/windows.yml/badge.svg)](https://github.com/shdra06/MouseChord/actions/workflows/windows.yml)
[![Latest release](https://img.shields.io/github/v/release/shdra06/MouseChord?label=download&color=5847dc)](https://github.com/shdra06/MouseChord/releases/latest)
[![License](https://img.shields.io/badge/license-MIT-087667)](LICENSE)

**[Download MouseChord.exe for Windows x64](https://github.com/shdra06/MouseChord/releases/latest/download/MouseChord.exe)** · [Release notes](https://github.com/shdra06/MouseChord/releases/latest) · [SHA-256](https://github.com/shdra06/MouseChord/releases/latest/download/SHA256SUMS.txt)

Portable for Windows 10 and 11. The executable includes Python. No account, installer or vendor driver is required for a standard five-button mouse.

![MouseChord editor with Back selected on the interactive button map](https://github.com/shdra06/MouseChord/releases/download/v1.3.0/Editor.png)

## Quick start

1. Download the executable and [verify its checksum](#verify-a-download). Quit any older copy before launching the new one.
2. Start MouseChord. Click a button on the mouse diagram, pick an action (**Preset**, **Key combo**, **Custom steps**, or **Record macro**), then click **Save & enable** (auto-saves as **Config 1**).
3. Click **Hide to tray**. Use **Configs** or the **Config** picker to create, rename, and switch custom button layouts cleanly.

**Want a button trigger to jump straight to an open browser tab (such as Google Meet)?** Pick **Jump to Google Meet** in **Preset** or add **`focus <tab or window>`** in **Custom steps**.

**Ctrl + Alt + F8** pauses all bindings. Closing the editor leaves MouseChord running. Right-click its tray icon to resume or quit. Enable **Start with Windows** after moving the executable to its permanent folder.

## Check a button or gesture

Open **Live test** in the top bar. **Preview** uses saved bindings and keeps MouseChord actions off. Press a button on the dark pad, turn the wheel or hold a button and draw. The history shows which device reported input, the button, modifiers, timing, recognized path and matching action. Choose **Test as** to check a saved app rule.

**Run live** enables real actions across Windows after confirmation. Test in the target app and inspect the results back in MouseChord. Press **Ctrl + Alt + F8** to stop and stay paused. [Read the testing guide](docs/guide.md#live-test) or [see an example](docs/live-test.png).

## Control volume with two thumb buttons

Click **+ Create combo → Save combos & enable**. Hold Left over an empty area, then press Forward to raise volume or Back to lower it. Keep holding Left to repeat either action. Release Left and the thumb buttons return to their usual mappings.

The combo builder adds both rules to the selected profile. A primary button used only for combos still clicks and drags normally. Choose a different held button in the builder to avoid sending that native click.

Choose **Preset** for a ready-made action, **Custom action → Add step** for your own sequence or **Record macro** to capture input. For mouse gestures, select **Gesture → Draw path**, draw the movement, then choose an action and save.

## Make each mouse your own

- **Identify** selects the next mouse you move. The diagram uses controls reported by Windows. Plugging in another mouse refreshes the list.
- **All mice** sets the shared layout. Pick one mouse and save a binding to give it a separate profile. Choose **Use shared** to go back.
- **Ctrl+K** finds presets by name, shortcut or category. Try `alt tab enter`, `meet` or `brightness up`. **Ctrl+F** filters saved bindings by button, trigger, action or app. **Ctrl+N** adds a binding and **Ctrl+S** saves.
- **Review conflict** shows the current and proposed assignments, including their macro steps. You can keep editing, open the existing binding or explicitly replace the affected rows.

The diagram is a schematic. Extra buttons depend on the device driver sending distinct input. See [device detection and profiles](docs/guide.md#device-detection-and-profiles) for limitations.

## Build your own custom configs

MouseChord starts cleanly with no hardcoded bindings or forced layouts. Your first **Save & enable** saves into **Config 1**, and you can create, rename, inspect compact per-button summaries (**Changed** vs **Normal (default)**), and switch between multiple configs (**Config 1**, **Config 2**, ...) at any time.

Choose from curated presets (including **Jump to Google Meet** across open browsers), custom **Key combo** capture (`Press keys…`), editable **Custom steps** (`focus`, `keys`, `click`, `text`, `open`, `wait`, `light`), per-button multi-triggers (`Tap`, `Double`, `Triple`, `Hold`, `Repeat`, `Chord`, `Gesture`, `Instant`), customizable **Timing** presets (**Snappy 280 ms**, **Standard 480 ms**, **Relaxed 700 ms**), or **Record macro** for keys and screen clicks.

## Verify a download

The executable is unsigned. Download `SHA256SUMS.txt` alongside `MouseChord.exe`, open PowerShell in that folder and run the following check.

```powershell
$expected = ((Get-Content .\SHA256SUMS.txt -First 1) -split '\s+')[0]
if ((Get-FileHash .\MouseChord.exe -Algorithm SHA256).Hash -ne $expected) {
    throw "Checksum mismatch. Do not run the file."
}
"Checksum matches"
```

A matching checksum confirms that the file matches the published build. It does not authenticate the publisher.

## Privacy and compatibility

Profiles are stored locally in `%LOCALAPPDATA%\MouseChord\bindings.json`. Review imported actions before enabling them. They can type text, open files and launch programs. Never record passwords. MouseChord includes no telemetry or automatic updater.

Windows exposes different controls on different hardware. Proprietary buttons, games that read raw input, elevated windows and external monitor brightness may need other support.

## Documentation

- [User guide](docs/guide.md) covers shortcuts, timing, gestures, the tray and macro commands.
- [Verification](docs/verification.md) describes the automated checks and manual hardware checklist.
- [Contributing](CONTRIBUTING.md) explains how to run, test and build from source.
- [Changelog](CHANGELOG.md) tracks releases. [Report a bug](https://github.com/shdra06/MouseChord/issues/new/choose) or read the [security policy](.github/SECURITY.md).

Released under the [MIT license](LICENSE).
