# MouseChord user guide

[Download for Windows](https://github.com/shdra06/MouseChord/releases/latest/download/MouseChord.exe) · [Quick start](../README.md#quick-start) · [Build from source](../CONTRIBUTING.md)

## Live test

Open **Live test** in the header. The tester reads saved bindings across mice. It leaves unsaved edits alone. Check the mode badge before testing.

1. In **Preview**, move onto the dark pad. Press, release, scroll or draw with a button held. MouseChord temporarily suspends output, including its keyboard shortcuts. Windows still receives native clicks. Events outside the pad do not start a preview test.
2. Choose **Test as** for an app-specific rule. **All apps** checks global rules. Each change starts a fresh history. The actual connected mouse determines the profile.
3. Inspect the result card. **Would run** identifies the chosen action without executing it. Select a history row to see more detail. **Follow latest** resumes scrolling.
4. To check actual execution, choose **Run live** and confirm. Real bindings are active across Windows, including launchers and macros. Use the intended app, then return to the tester. The foreground process determines the app scope. Primary clicks and shortcuts in the editor may be protected.
5. **Back to preview** stops live output. **Done** or Escape closes the tester and restores the previous enabled or paused state. **Ctrl+Alt+F8** stops testing and keeps bindings paused after close.

![Example of a simulated Forward upward gesture in Preview](live-test.png)

The example uses a simulated gesture. Device reports and hook events are separate observations, so their order can vary. Times in the history are seconds since opening the current session. A report copied to the clipboard uses elapsed milliseconds.

| History stage | What to check |
| --- | --- |
| Device | Windows sent a raw report. A device row alone does not establish that a binding ran. A driver can expose a standard click without a separate device report. |
| Down, Up, Wheel | Check the button name, modifiers, duration and scroll direction. Try Left first if nothing appears. A proprietary button may be converted into a keyboard shortcut by mouse software. |
| Motion, Gesture | Motion describes pointer movement, even on an unbound button. Gesture shows the actual path recognized by the binding engine. Per-device profiles can use raw motion units. Check the saved directions and **Timing**. |
| Rules, Waiting, Timing | Check which profile or app won and whether the engine is waiting for more clicks. Release after the hold threshold for a long press. |
| Unbound, Fallback, Native | Check the app and modifier combination, or whether the original click is allowed through. |
| Would run, Matched, Sent | Preview predicts the action. Live reports the selected rule and then playback completion. The receiving app or display can still ignore output. |
| Blocked, Skipped, Failed | Look for editor protection, focus changes, missing device reports, stale queued actions, permission errors or unavailable brightness controls. |

With the volume combo saved, hold Left on the pad and tap Forward, then Back. Expect two decisions for **Left · Chord Forward** and **Left · Chord Back**. Release Left before trying a standalone Forward gesture.

The last 200 events are visible in memory. **Clear** resets the display. **Copy report** puts the displayed history on the clipboard. Review device names, identifiers, shortcuts and app names before sharing. The tester does not record typing, copy text macro contents or store a diagnostic log on disk.

## Customize from the mouse

Select a button on the illustration or its label. A green dot marks an assigned button and the number counts its bindings. The highlighted region follows your selection. Scroll and tilt directions appear along the bottom of the map. With keyboard focus on the diagram, use arrow keys and Enter to select.

- For an unassigned button, pick a template or record a macro and choose **Save & enable**.
- For a button with multiple bindings, the map opens its primary mapping first. Use the list below to edit a specific hold, gesture, app or chord. **+ New** starts another binding for the selected control.
- **Mouse**, **Keyboard** and **Mixed** expose only the relevant fields. Selecting a different mapping warns before discarding unsaved changes.

## Device detection and profiles

1. Plug in your mice. Open the selector above the diagram. **All mice** combines available controls and edits the shared profile. When discovery is unavailable it shows the standard controls for offline editing.
2. Choose a device by its name and short identifier. If two mice look identical, click **Identify**, then move the mouse you want within six seconds. Windows may list a touchpad, receiver or virtual pointer as another mouse.
3. Choose a control and save. The first save copies shared mouse bindings and timing into that mouse's own profile. Changes to **All mice** then leave this profile alone. Keyboard-only shortcuts stay global. **Mixed** works in either scope.
4. Select **Use shared** to remove the selected mouse's custom profile after confirmation. Unplugging a mouse keeps its profile. Reconnecting it restores the profile if Windows reports the same device path. A new USB port or pairing can change that path.

The diagram represents the inputs Windows reports. Button numbers do not describe the physical positions of extra controls. A green dot beside a numbered control such as **B6** means MouseChord has observed its signal this session. Some drivers advertise buttons that never send distinct events. To check, pause, leave the editor open and press the button. If it never registers, try assigning it an unused keyboard shortcut in your mouse software and binding that shortcut in **All mice → Keyboard**. Buttons with no distinct Windows signal cannot be independently mapped. A receiver that combines mice into one Windows input cannot be split here.

**Export** from All mice backs up the shared layout and device profiles. Device identifiers are truncated hashes of Windows paths. A single-device export contains just its mouse bindings and timing. Import a full backup in All mice to replace all profiles, or import a single layout with a specific mouse selected. Keep a backup before importing or changing layouts.

## Create a combo

Click **+ Create combo**. The starting choices let you hold Left and tap Forward for volume up or Back for volume down. Pick another held button or change either action if you like. Set the second row to **None** for a single combo. Use `*` for all programs, or enter a process name like `chrome.exe`.

**Save combos & enable** adds the rules together without loading a replacement layout. Review any occupied triggers before confirming. Ordinary Forward and Back bindings stay in place. To edit one combo later, select the corresponding **Chord** row in the table. This also lets you give a combo a custom sequence or recording.

Left and Right keep their native click and drag when their only assignments are chords. Hold over a blank area to avoid activating a control. Another mapping such as Left + Tap can still intercept normal dragging. Use Ctrl+Alt+F8 to pause.

## Choose the action

The top tabs describe what triggers the binding. The lower tabs set what happens when it runs.

| Action source | How to use it |
| --- | --- |
| Preset | Select an action or use **Search presets** (**Ctrl+K**). Read the preview before saving. |
| Key combo | Click **Press keys…** (or type `alt+c`, `ctrl+shift+k`, `f5`) for single shortcuts without leaving your chair. |
| Custom steps | Start from the current steps and edit them. **Add step…** inserts a preset, shortcut, **Focus tab or window** (`focus`), click, delay, text, brightness change or launcher. |
| Record macro | Capture keyboard keys and screen clicks (ignoring Start/Stop), pick playback speed, and click **Use recording**. **Edit steps** turns the recording into editable custom steps. |

In the editor, **Keep delays** preserves recorded or manually entered waits. **Instant** skips them. Select **Save & enable** to make a draft live. Custom steps and recordings retain their source in 1.2 profiles. Older hand-written sequences and recordings with no source label open as editable custom actions unless they match a preset.

## Try a gesture

Choose the button, set **Trigger → Gesture**, and click **Draw path**. Drag with the left button in the pad, release and choose **Use this path**. This sets the path without running an action. You can also type U, D, L or R in the Path field.

For a quick check, use Forward, path `U` and the **Volume up** preset. Save the binding, hold Forward, move up at least one gesture step and release. Look at the footer for the recognized path or an unmatched gesture. Adjust **Timing → Gesture step** to change the threshold. Long presses and repeats can fire before a gesture if you wait too long to move. If volume works but brightness fails, your display may lack Windows WMI brightness controls.

For safety, the editor accepts media, brightness and app switching from thumb buttons. Test actions that type, click, send other shortcuts or launch programs in another app. If the app reports a recognized binding but no output, check the selected device, app scope and whether the target runs elevated. Pressing a button while paused shows the observed device input. Click **Enable** to resume.

## Find or change an action

- Open **Search presets** with **Ctrl+K** or start typing in the Action field. Search `alt tab enter`, `brightness up`, a combination such as `ctrl shift t`, or part of a category name. Press Enter to use the first result. Review the steps before saving.
- Use **Ctrl+F** in the editor to filter saved bindings in this profile. Try `forward triple`, `chrome.exe` or part of a macro. Escape clears the filter.
- **Review conflict** appears if a trigger is occupied. Select a current row to compare its steps with the proposed steps. **Keep editing** preserves your draft. **View existing** opens the current row after any unsaved changes are confirmed. **Replace & enable** updates the destination. Changing Back to an occupied Forward tap and approving replacement keeps Back unchanged.
- **Instant** takes over a button for the selected app and modifiers. **Hold** and **Repeat** use the same timer. Review all affected rows before using **Replace all**. To keep both actions, choose another trigger, modifier or app. An app-specific rule takes precedence over the matching shared button inside that app.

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

## Configs, timing, and reset

- **Custom Configs:** Saving updates your active custom configuration (**Config 1**, **Config 2**, ...). Use the **Config** bar or **Configs** in the top menu to create, rename, inspect compact **Changed** vs **Normal (default)** summaries, and switch cleanly between setups.
- **Timing & Hold:** Click **Timing** (or the inline `Hold: … ms · Change…` link) to switch between **Snappy (280 ms)**, **Standard (480 ms)**, and **Relaxed (700 ms)** or fine-tune Hold, Tap gap, Repeat interval, and Gesture step.
- **Reset…:** Reset a single binding row, clear all rules on a single button (**Reset button**), clear the active profile, or run **Total reset** back to empty defaults.

### Why the app switch commits

A normal switch sends Alt down, Tab down, Tab up and **Alt up** in one Windows SendInput batch. A tap with no multi-click binding does not wait for a double-click timeout. The Instant trigger skips the wait for button release as well.

**Switch + guarded Enter** sends that batch immediately. After 120 ms, if a recognized Windows switcher is still foreground, it checks the same window again 45 ms later. It only tries Enter if the switcher is still recognized and no modifier is down. This reduces the risk of submitting something in the destination app. Window classes differ by Windows version and focus can race the check. Choose **Switch apps** for strict Alt+Tab without any Enter. Task View (Win+Tab) is a separate action that intentionally stays open.

## Make a binding

Use **+ New** or select a row to edit. Choose the source, pick an action from **Search presets**, then click **Save & enable**. A template replaces the current steps. The text box shows what will run.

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

Trigger inputs can include Left, Right, Middle, Back, Forward, additional numbered buttons, scroll and tilt. Wheel inputs use Tap or act as the second input of a chord. A mapped button usually intercepts its native down/up events. A chord-only Left or Right is passed through. Missing tap bindings can replay a click on release. Avoid remapping Left or Right if you need native dragging or selection.

## Record Alt+Tab or a longer macro

1. Choose the binding and click **Record macro**. This pauses normal remapping.
2. Pick **Keyboard only**, **Mouse only** or **Keyboard + mouse**. Click the dark pad to start. The pad turns red.
3. Hold Alt, tap Tab and release Alt. The focused pad intercepts supported keys so the shortcut can be captured without having to follow focus into another app. Click **Stop**.
4. Pick **Instant** for no programmed pauses or **Recorded** for the original timing. **2x faster** halves the waits and **Half speed** doubles them.
5. Click **Use recording**, inspect the key presses and releases, then **Save & enable**. You can change Timing later without re-recording. Closing the recorder restores previously active saved bindings.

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
| `focus Meet - | Google Meet` | Jump to a matching browser tab or top-level window |
| `noop` | Suppress the trigger |

Use up to 200 steps. See [engine.py](../mousechord/engine.py) for key names. Instant playback skips wait steps. OS processing, app launch, switcher checks and hardware access still take time. Playback is serialized. Under load, pending actions older than 800 ms are discarded to limit stale clicks.

## Privacy and limits

- Bindings live in `%LOCALAPPDATA%\MouseChord\bindings.json` as plain text. Export and import JSON for backups. Review every imported step. A profile can open programs, type text and click.
- Global keyboard triggers use Windows RegisterHotKey. A temporary keyboard hook is used only while capturing in the recorder. Mouse mappings use a low-level mouse hook. No telemetry, auto-updater or background service is included.
- MouseChord uses Windows Raw Input to identify mice and a hook to intercept candidate buttons. Pointers with identical effective mappings share a single button and gesture state. Use the same mouse throughout a gesture or chord. When active profiles differ, MouseChord matches each button event to a device by edge and timing. Nearly simultaneous identical edges can be ambiguous. When the source packet is missing, it passes through a native input after a short timeout. Games reading raw input, proprietary controls and elevated apps may behave differently. Disable competing remaps for the same button. A vendor tool may be able to expose an extra button as a keyboard shortcut.
- Brightness uses Windows WMI through a fixed PowerShell command on demand. Many external displays do not support this. There is no DDC/CI support in this release.
- Test in a disposable document first. Pause cancels pending playback but cannot undo an action already sent. To reset a broken configuration, exit MouseChord and rename the settings file.
