# MouseChord user guide

[Download for Windows](https://github.com/shdra06/MouseChord/releases/latest/download/MouseChord.exe) · [Quick start](../README.md#quick-start) · [Build from source](../CONTRIBUTING.md)

## Customize from the mouse

Select a button on the illustration or its label. A green dot marks an assigned button and the number counts its bindings. The highlighted region follows your selection. Scroll and tilt directions appear along the bottom of the map. With keyboard focus on the diagram, use arrow keys and Enter to select.

- For an unassigned button, pick a template or record a macro and choose **Save & enable**.
- For a button with multiple bindings, the map opens its primary mapping first. Use the list below to edit a specific hold, gesture, app or chord. **+ New** starts another binding for the selected control.
- **Mouse**, **Keyboard** and **Mixed** expose only the relevant fields. Selecting a different mapping warns before discarding unsaved changes.

## System tray and startup

| Action | Result |
| --- | --- |
| Close the window or choose Hide to tray | Keep bindings active and remove the editor from the taskbar |
| Click the tray icon or launch the same app again | Reopen the editor |
| Right-click the tray icon | Open, pause or enable bindings, toggle startup, or quit |
| Check Start with Windows | Register the current installation to run hidden at your next Windows sign-in |
| Uncheck Start with Windows | Remove the sign-in entry |
| Quit | Stop the input service and remove the tray icon for this session |

Look in the notification area's hidden icons if necessary. If the icon cannot be created, the editor stays visible. MouseChord attempts to restore the icon when Explorer restarts. If you use a different build, quit the old copy before launching the new one.

Startup is optional and per user. Move the executable to its permanent folder **before** enabling startup. Moving it later requires updating the startup path from the new copy. The setting uses the MouseChord value in `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` and the `--tray` flag. Windows Startup Apps settings or organizational policy may override it. Disable startup before removing the executable. Profile exports exclude this machine-specific preference.

## What the side buttons do

| Everyday input | Action |
| --- | --- |
| Back tap | Switch apps on release with guarded Enter fallback |
| Back hold | Task View after 480 ms |
| Forward tap | Browser forward |
| Forward double-click | Play or pause |
| Forward triple-click | Mute or unmute |
| Hold Forward and scroll | Volume up or down |
| Hold Forward, move up or down, release | Brightness ±10 on supported displays |

All other buttons retain their native behavior in this layout. The other layouts are **Instant app switch**, **Browser**, **Music & brightness**, **Edit & write**, **Mixed • multitask** and **Keyboard only**. The layout picker previews the exact bindings before replacement.

### Why the app switch commits

A normal switch sends Alt down, Tab down, Tab up and **Alt up** in one Windows SendInput batch. A tap with no multi-click binding does not wait for a double-click timeout. The Instant trigger skips the wait for button release as well.

**Switch + guarded Enter** sends that batch immediately. After 120 ms, if a recognized Windows switcher is still foreground, it checks the same window again 45 ms later. It only tries Enter if the switcher is still recognized and no modifier is down. This reduces the risk of submitting something in the destination app. Window classes differ by Windows version and focus can race the check. Choose **Switch apps** for strict Alt+Tab without any Enter. Task View (Win+Tab) is a separate action that intentionally stays open.

## Make a binding

Use **+ New** or select a row to edit. Choose the source, pick an action from **Browse templates**, then click **Save & enable**. A template replaces the current steps. The text box shows what will run.

| Source | Example | Behavior |
| --- | --- | --- |
| Mouse | Back + Hold | Hold Back to open Task View |
| Keyboard | `ctrl+shift+j` | A registered system-wide shortcut |
| Mixed | Modifiers `ctrl+shift`, Button Forward | Hold both keys and press Forward |

Mouse and mixed bindings can coexist with keyboard shortcuts. Keyboard triggers require a modifier and a key. They are global and use Tap. Release physical modifiers promptly so they do not leak into the output. Keyboard and click playback waits up to 1.8 seconds for them. Mixed bindings take priority over plain buttons.

**App** accepts `*` or an executable name such as `chrome.exe`. A local mouse binding replaces the entire matching button configuration for that app. A globally defined modifier combination takes priority over an app's unmodified button. Launcher targets can be a path, app name or URL.

### Mouse triggers

- **Instant** fires on press and is exclusive to that input. **Tap** runs on release.
- **Double** and **Triple** share the click window. A shorter action waits only when a longer click count is configured. The default gap between releases is 260 ms.
- **Hold** runs once. **Repeat** starts at the hold threshold and repeats while held. Pick one per input. Use short actions for Repeat.
- **Chord** selects a second button or wheel direction. Hold the first input, then use the second. Reversing the order can perform another action.
- **Gesture** accepts 1–12 directional letters. For `UR`, hold the button, move up at least 48 pixels, then right, then release. The dominant axis wins. An unmatched gesture is consumed.
- **Timing** adjusts click window, hold threshold, repeat interval and gesture distance.

Trigger inputs include Left, Right, Middle, Back, Forward and four wheel directions. Wheel inputs use Tap or act as the second input of a chord. A mapped button intercepts its native down/up events. Missing tap bindings can replay a click on release. Avoid remapping Left or Right if you need native dragging or selection.

## Record Alt+Tab or a longer macro

1. Choose the binding and click **Record macro**. This pauses normal remapping.
2. Pick **Keyboard only**, **Mouse only** or **Keyboard + mouse**. Click the dark pad to start. The pad turns red.
3. Hold Alt, tap Tab and release Alt. The focused pad intercepts supported keys so the shortcut can be captured without having to follow focus into another app. Click **Stop**.
4. Pick **Instant** for no programmed pauses or **Recorded** for the original timing. **2x faster** halves the waits and **Half speed** doubles them.
5. Click **Use recording**, inspect the key presses and releases, then **Save & enable**. You can change Playback later without re-recording. After cancellation, click Enable to resume.

The recorder captures supported Windows virtual-key presses and releases, left/middle/right clicks and vertical scroll in the pad. It does not record the pointer path, drag duration, side buttons or activity in other windows. Clicks replay at the current pointer. Escape, loss of focus, 60 seconds or the step limit stops capture. Individual recorded pauses cap at 10 seconds. System-reserved combinations, IMEs and keyboard layouts can affect replay. Never record passwords.

### Edit a sequence

A sequence can mix keys, clicks, waits, Unicode text, brightness changes and launches. For example, copy a browser page address with these three steps.

```text
keys ctrl+l
wait 90
keys ctrl+c
```

| Example | Effect |
| --- | --- |
| `switch` or `confirm` | Balanced app switch or guarded fallback |
| `keys win+shift+s` | Press keys in order, release in reverse |
| `down lalt` and `up lalt` | Use separate lines and balance each held key |
| `click Middle` | Click at the pointer |
| `click WheelDown` | Send a wheel step |
| `text Hello!` | Type a line of text |
| `wait 250` | Wait 250 milliseconds at recorded speed |
| `light -5` | Reduce brightness by five points |
| `open calc.exe` | Open a trusted app, file or URL |
| `noop` | Suppress the trigger |

Use up to 200 steps. See [engine.py](../mousechord/engine.py) for key names. Instant playback skips wait steps. OS processing, app launch, switcher checks and hardware access still take time. Playback is serialized. Under load, pending actions older than 800 ms are discarded to limit stale clicks.

## Privacy and limits

- Bindings live in `%LOCALAPPDATA%\MouseChord\bindings.json` as plain text. Export and import JSON for backups. Review every imported step. A profile can open programs, type text and click.
- Global keyboard triggers use Windows RegisterHotKey. A temporary keyboard hook is used only while capturing in the recorder. Mouse mappings use a low-level mouse hook. No telemetry, auto-updater or background service is included.
- The app sees standard Windows mouse events across devices. Proprietary extra buttons, separate profiles per physical mouse, games using raw input and elevated windows may behave differently. Disable competing remaps for the same button. A vendor tool may be able to expose an extra button as a keyboard shortcut.
- Brightness uses Windows WMI through a fixed PowerShell command on demand. Many external displays do not support this. There is no DDC/CI support in this release.
- Test in a disposable document first. Pause cancels pending playback but cannot undo an action already sent. To reset a broken configuration, exit MouseChord and rename the settings file.
