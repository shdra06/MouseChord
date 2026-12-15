# Verification and release notes

A green workflow checks the specific revision it ran on. Use the [Actions history](https://github.com/shdra06/MouseChord/actions/workflows/windows.yml) to find its log.

## Automated checks

| Check | Evidence | Scope |
| --- | --- | --- |
| Engine tests | [test_engine.py](../tests/test_engine.py) | Tap timing, ordered chords, gestures, mixed inputs, profile overrides, hotkey conflict checks, templates and layouts. A fixed seed exercises 50,000 simulated events per layout to check that cancelled or released buttons clear their state |
| Device and conflict tests | [test_devices.py](../tests/test_devices.py) | Sparse button capabilities, overlapping devices, raw event matching, missing releases, same-device gestures and chords, shortcut search and replacement |
| Live test | [test_diagnostics.py](../tests/test_diagnostics.py) | Decisions from the real engine, modifier and app precedence, gesture thresholds, delayed and repeated actions, bounded history and redaction of text and launcher contents |
| Windows tests | [test_windows.py](../tests/test_windows.py) | Structure sizes, button decoding, mocked SendInput order and partial failure, switcher focus changes, interrupted macros and settings round-trip |
| Desktop tests | [test_desktop.py](../tests/test_desktop.py) | Native notification window and icon handles, simulated Explorer restarts and missing tray, quoted startup paths and mocked registry operations |
| Editor check | [Editor](../mousechord/editor.py) with `--check` | Opens a hidden editor, loads defaults and exits without installing hooks |
| Smoke test | [smoke.py](../tools/smoke.py) | Exercises the default map at two window sizes, simulated 2- and 14-button devices, 125% and 150% layout factors, the conflict dialog, compact macro editing, unsaved changes and tray restore, opens dialogs and simulates 25,000 engine taps. On the CI runner it also attaches and detaches a mouse hook and hotkeys with output disabled |
| Package | [Windows checks](../.github/workflows/windows.yml) | Starts the frozen program with `--check`, validates its exit code and records file size and SHA-256 |

The stress test measures the state machine with a counting callback. It cannot establish end-to-end switch latency, total resident memory, CPU use on a high-polling mouse or physical click reliability. Its allocation counter covers only traced Python allocations during the loop.

The Windows callback regression test uses two simulated devices, a focused editor and no matching raw packets. It feeds pointer messages into the production callback, checks the playback queue and inspects the volume key batches with Windows output mocked. The UI smoke test saves both combo rows, changes the action source and draws an up-right path. Neither test changes the runner's system volume.

Windows checks additionally exercise preview with simulated mouse callbacks, blocked output in the editor, playback failures and a panic pause racing a dialog close. A test using the Windows input thread transitions between preview, live observation and normal mode with playback mocked. The guide screenshot uses a simulated gesture in an isolated editor.

## Manual hardware checklist

These checks need a real interactive desktop. Record OS build, mouse model, display type, keyboard layout and any competing remappers.

1. Open two separate apps and minimize MouseChord. In Everyday, alternate between the apps with 20 short Back taps. Check that the expected window is active, Alt is released, and no extra line appears in a blank editor.
2. Switch to Instant app switch. Press and hold Back. Verify one switch on the press and no second action on release.
3. Restore Everyday. Hold Back past 480 ms and dismiss Task View with Escape. Check that releasing Back does not switch again.
4. Check one, two and three Forward clicks. Hold Forward and turn the wheel one step each way. Check volume and verify no extra Forward action on release.
5. Test up and down gestures on a supported laptop. Check the status message on an unsupported monitor. Try a two-segment gesture and a small accidental movement.
6. Record Alt+Tab on the focused pad. Inspect the order of the down/up steps. Compare Instant and Recorded. Verify the pad stops capturing on focus loss and that playback cancellation releases held keys.
7. Try a global hotkey and a modifier + side button. Verify that a duplicate or occupied hotkey produces a useful message. Test a browser-only binding and then an unrelated app.
8. Press Ctrl+Alt+F8 while a macro is waiting. Confirm native operation returns. Restart, export and import a trusted profile. Choose Quit and verify that shortcuts are released.
9. Before reporting performance, measure the entire process with Task Manager at idle and under realistic mouse movement. Include polling rate, DPI, resolution and whether the editor is minimized.
10. Hide to the tray, restore from its menu and open a second instance. Verify a single editor is present. Repeat with the icon in the overflow area. Check pause, resume and Quit. Verify Explorer restart recovery under normal use.
11. Enable Start with Windows from a permanent installation folder. Sign out and back in. Check for one tray icon and working shortcuts. Disable startup, sign in again and confirm the app stays closed. Verify both a portable build and the Python source launcher.
12. Test the device diagram, layout, macro and template dialogs at 100%, 125% and 150% scaling. Check text, hit targets, keyboard navigation and switching between monitors.
13. Connect two mice, use Identify for each and save different actions on their Back buttons. Interleave taps, hold one mouse and scroll the other, unplug during a hold, then reconnect. Verify keyboard triggers remain global and Use shared resets only one profile.
14. Check extra numbered buttons with the editor paused. Compare advertised controls and observed events. Verify that a receiver or driver reporting only standard events does not cause phantom extra mappings.
15. Search for `alt tab enter`, change Back to Forward and check that the review lists the previous Forward action. Cancel once, then replace. Verify Back is unchanged and verify the resulting profile after restarting.
16. On a PC with a touchpad and a USB mouse, select All mice. Create the prefilled volume combo. Hold Left on blank space and alternate Forward and Back. Release Left, test normal dragging, then verify the original thumb-button behavior.
17. Draw an upward gesture, assign Volume up, save it and test both with the editor focused and with a different app focused. Compare the footer with the actual volume indicator. Try an unassigned direction as well.
18. Open Live test with bindings paused, test a saved action in Preview and verify that system volume does not change. Check an app override with Test as. Confirm live output in a safe app, return to preview and close. Verify pause was restored. Repeat while active and verify Ctrl+Alt+F8 prevents reactivation.

Automated tests simulate device reports and layout factors. They do not certify routing on physical mice or rendering across real monitors. Device discovery uses [Raw Input](https://learn.microsoft.com/windows/win32/inputdev/about-raw-input), [HID capabilities](https://learn.microsoft.com/windows-hardware/drivers/ddi/hidpi/ns-hidpi-_hidp_caps) and [RAWMOUSE](https://learn.microsoft.com/windows/win32/api/winuser/ns-winuser-rawmouse).

CI mocks the shell notification API and startup registry. It cannot establish successful user login or actual placement in Explorer's tray. It uses an isolated editor populated with defaults for UI checks. The release screenshot captures only the editor client area in this paused test mode. Pillow is a CI-only dependency installed after the executable is built. The [Windows shell notification area](https://learn.microsoft.com/en-us/windows/win32/shell/taskbar) and [Run key](https://learn.microsoft.com/en-us/windows/win32/setupapi/run-and-runonce-registry-keys) documentation describe the interfaces used.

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
