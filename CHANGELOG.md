# Changelog

## 1.3.0 — 2026-12-15

**[Download MouseChord.exe for Windows x64](https://github.com/shdra06/MouseChord/releases/download/v1.3.0/MouseChord.exe)** · [SHA-256](https://github.com/shdra06/MouseChord/releases/download/v1.3.0/SHA256SUMS.txt) · [Live test screenshot](https://github.com/shdra06/MouseChord/blob/v1.3.0/docs/live-test.png)

### Live test

- Open **Live test** and try buttons, chords, scrolling or gestures on the pad. Preview shows which saved action would run while MouseChord output is suspended.
- See device signals, button presses and releases, modifiers, hold duration, motion, recognized gesture paths and the rule that won. Simulate saved application scopes with **Test as**.
- Confirm **Run live** to check real actions in another app. Inspect playback errors, editor protection and focus changes. **Ctrl+Alt+F8** stops testing and leaves bindings paused.
- Select a row for details, clear the history or copy the last 200 events for troubleshooting. Review device and app names before sharing a report.

Quit older copies from the tray before upgrading. Saved profiles carry over. The portable build is unsigned. [Verify your download](https://github.com/shdra06/MouseChord#verify-a-download) · [Testing guide](https://github.com/shdra06/MouseChord/blob/v1.3.0/docs/guide.md#live-test) · [Hardware limits](https://github.com/shdra06/MouseChord/blob/v1.3.0/docs/verification.md)

## 1.2.0 — 2026-12-15

**[Download MouseChord.exe for Windows x64](https://github.com/shdra06/MouseChord/releases/download/v1.2.0/MouseChord.exe)** · [Checksum](https://github.com/shdra06/MouseChord/releases/download/v1.2.0/SHA256SUMS.txt) · [Editor preview](https://github.com/shdra06/MouseChord/releases/download/v1.2.0/Editor.png)

### Try the new volume combo

Choose **+ Create combo → Save combos & enable**. Hold Left over empty space, then tap Forward for volume up or Back for volume down. Change either assignment in the builder. A chord-only Left or Right still sends its ordinary click and drag.

### Fixes and editor changes

- Shared bindings no longer wait for raw device matching when another pointer uses the same mapping. Different profiles still use device-specific routing.
- Test media controls and app switching with the editor in focus. The footer reports recognized gestures and actions. Test typing and launcher macros in another app.
- Choose **Preset**, **Custom action** or **Record macro**. Add individual steps or capture a sequence and select its playback speed.
- Draw gestures on a practice pad and apply the recognized direction sequence to a binding.
- Closing the macro recorder restores previously active saved bindings.

Quit the old version from its tray icon before starting this one. Existing profiles carry over. Export a backup before editing, as older releases cannot read the new custom and recorded action labels. The portable build is unsigned. [Verify the download](https://github.com/shdra06/MouseChord#verify-a-download) · [Setup guide](https://github.com/shdra06/MouseChord/blob/v1.2.0/docs/guide.md) · [Hardware testing limits](https://github.com/shdra06/MouseChord/blob/v1.2.0/docs/verification.md)

## 1.1.0 — 2026-12-15

**[Download MouseChord.exe for Windows x64](https://github.com/shdra06/MouseChord/releases/download/v1.1.0/MouseChord.exe)** · [SHA-256](https://github.com/shdra06/MouseChord/releases/download/v1.1.0/SHA256SUMS.txt) · [Editor preview](https://github.com/shdra06/MouseChord/releases/download/v1.1.0/Editor.png)

### Multiple mice, searchable actions and conflict review

- Select a connected mouse or click **Identify** and move it. Plugging in or unplugging a mouse updates the list. The map adapts to reported buttons, scroll and tilt.
- Save separate bindings and timing for each mouse. **Use shared** restores the shared layout after confirmation. Global keyboard shortcuts remain available across mice.
- Compare current and proposed actions side by side before replacing a conflicting binding. Other buttons keep their assignments.
- Use **Ctrl+K** for presets and **Ctrl+F** for saved bindings. Search by shortcut, category, app, control or action.
- Updated Windows DPI handling, text sizes, dropdown chevrons and scroll arrows.

### Upgrading and hardware limits

Quit the previous copy from the tray before launching this build. Existing 1.0 profiles load as shared bindings. Export a backup before editing. If you move the executable, update **Start with Windows**.

The executable is unsigned. [Verify the checksum](https://github.com/shdra06/MouseChord#verify-a-download). The map is schematic and extra buttons require distinct driver events. Multi-mouse routing uses timing to match raw reports. Identical simultaneous events can be ambiguous. Automated tests use simulated devices. [Device setup](https://github.com/shdra06/MouseChord/blob/v1.1.0/docs/guide.md#device-detection-and-profiles) · [Verification and hardware checklist](https://github.com/shdra06/MouseChord/blob/v1.1.0/docs/verification.md)

## 1.0.0 — 2026-12-15

**[Download MouseChord.exe](https://github.com/shdra06/MouseChord/releases/download/v1.0.0/MouseChord.exe)** for Windows 10 and 11 x64. This portable application runs without installation.

### First public versioned release

- Click a button on the mouse diagram to configure taps, multiple clicks, long presses, repeats, chords or gestures.
- Pick one of seven layouts or search 127 templates. Combine keyboard shortcuts with mouse controls and per-app overrides.
- Switch apps with a thumb button. The default releases Alt explicitly and checks for a persistent Windows switcher before attempting Enter.
- Record keys, mouse clicks or both. Preserve the delays or choose instant, double-speed or half-speed playback.
- Close to the tray, pause with **Ctrl + Alt + F8**, and optionally launch at sign-in.

### Upgrading from a preview

Quit the previous copy. Keep your existing profile and launch the new executable. If you move it, update **Start with Windows**. The executable now includes a product version and the MouseChord icon.

### Downloads and limitations

The build is unsigned. Check the executable against [SHA256SUMS.txt](https://github.com/shdra06/MouseChord/releases/download/v1.0.0/SHA256SUMS.txt) using the [verification instructions](https://github.com/shdra06/MouseChord#verify-a-download). Brightness depends on Windows WMI support. Some proprietary mouse inputs and elevated applications may not accept remapping.

[Editor screenshot](https://github.com/shdra06/MouseChord/releases/download/v1.0.0/Editor.png) · [User guide](https://github.com/shdra06/MouseChord/blob/v1.0.0/docs/guide.md) · [Testing and known limits](https://github.com/shdra06/MouseChord/blob/v1.0.0/docs/verification.md)

## Earlier previews

- [Visual editor and system tray](https://github.com/shdra06/MouseChord/releases/tag/preview-6c709fcd)
- [Initial portable build](https://github.com/shdra06/MouseChord/releases/tag/preview-6e59c031)
