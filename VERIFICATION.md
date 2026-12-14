# Verification and release notes

MouseChord is a Windows preview. A green workflow checks the specific revision it ran on. Use the [Actions history](https://github.com/shdra06/MouseChord/actions/workflows/windows.yml) to find its log.

## Automated checks

| Check | Evidence | Scope |
| --- | --- | --- |
| Engine tests | [test_engine.py](test_engine.py) | Tap timing, ordered chords, gestures, mixed inputs, profile overrides, hotkey conflict checks, templates and layouts |
| Windows tests | [test_windows.py](test_windows.py) | Structure sizes, button decoding, mocked SendInput order and partial failure, switcher focus changes, interrupted macros and settings round-trip |
| Editor check | [mousechord.py](mousechord.py) with `--check` | Opens a hidden editor, loads defaults and exits without installing hooks |
| Smoke test | [smoke.py](smoke.py) | Creates dialogs and simulates 25,000 taps through the engine. On the CI runner it also attaches and detaches a mouse hook and hotkeys with output disabled |
| Package | [Windows checks](.github/workflows/windows.yml) | Starts the frozen program with `--check`, validates its exit code and records file size and SHA-256 |

The stress test measures the state machine with a counting callback. It cannot establish end-to-end switch latency, total resident memory, CPU use on a high-polling mouse or physical click reliability. Its allocation counter covers only traced Python allocations during the loop.

## Manual hardware checklist

These checks need a real interactive desktop. Record OS build, mouse model, display type, keyboard layout and any competing remappers.

1. Open two separate apps and minimize MouseChord. In Everyday, alternate between the apps with 20 short Back taps. Check that the expected window is active, Alt is released, and no extra line appears in a blank editor.
2. Switch to Instant app switch. Press and hold Back. Verify one switch on the press and no second action on release.
3. Restore Everyday. Hold Back past 480 ms and dismiss Task View with Escape. Check that releasing Back does not switch again.
4. Check one, two and three Forward clicks. Hold Forward and turn the wheel one step each way. Check volume and verify no extra Forward action on release.
5. Test up and down gestures on a supported laptop. Check the status message on an unsupported monitor. Try a two-segment gesture and a small accidental movement.
6. Record Alt+Tab on the focused pad. Inspect the order of the down/up steps. Compare Instant and Recorded. Verify the pad stops capturing on focus loss and that playback cancellation releases held keys.
7. Try a global hotkey and a modifier + side button. Verify that a duplicate or occupied hotkey produces a useful message. Test a browser-only binding and then an unrelated app.
8. Press Ctrl+Alt+F8 while a macro is waiting. Confirm native operation returns. Restart, export and import a trusted profile. Close the editor and verify that shortcuts are released.
9. Before reporting performance, measure the entire process with Task Manager at idle and under realistic mouse movement. Include polling rate, DPI, resolution and whether the editor is minimized.

## Design references

These product documents informed the feature selection. The list covers representative Windows utilities. It is not an exhaustive market ranking or a head-to-head performance benchmark.

| Reference | Feature considered |
| --- | --- |
| [X-Mouse Button Control](https://www.highrez.co.uk/Downloads/X-Mouse%20Button%20Control%20User%20Guide.pdf) | Chords and timed button actions |
| [Logi Options+](https://hub.sync.logitech.com/options/post/programming-buttons-and-keys-in-options-ntwM6VsAEKhHACY) | Gesture buttons and ready-made actions |
| [Razer Synapse](https://mysupport.razer.com/app/answers/detail/a_id/2003/) | Keyboard and mouse macros with delays |
| [PowerToys Keyboard Manager](https://learn.microsoft.com/en-us/windows/powertoys/keyboard-manager) | Keyboard and app-specific mappings |
| [reWASD](https://www.help.rewasd.com/installation-notes/basic-and-advanced-features.html) | Multi-press activators and modifier layers |
| [StrokesPlus](https://strokesplus.net/) | Gesture recognition |

Implementation references include Microsoft documentation on [SendInput](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput), [mouse hooks](https://learn.microsoft.com/en-us/windows/win32/winmsg/lowlevelmouseproc), [keyboard hooks](https://learn.microsoft.com/en-us/windows/win32/winmsg/lowlevelkeyboardproc), [RegisterHotKey](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-registerhotkey) and [WMI brightness](https://learn.microsoft.com/en-us/windows/win32/wmicoreprov/wmisetbrightness-method-in-class-wmimonitorbrightnessmethods).
