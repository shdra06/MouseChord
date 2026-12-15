# Contributing to MouseChord

For a bug, include the Windows build, mouse model, exact trigger, expected result and actual result. Use a minimal example with invented text. Keep personal macros, paths and private data out of public reports.

## Run the app

Use Python 3.12 x64 with Tcl/Tk on Windows 10 or 11. Run commands from the repository root. The application uses the standard library at runtime.

```powershell
py -3.12 -m mousechord
```

For a windowed launch without a console, open `launch.pyw`. To stop remapping, press **Ctrl + Alt + F8** or choose **Quit** in the tray menu.

| Directory | Responsibility |
| --- | --- |
| [mousechord](mousechord/) | Input engine, Windows integration, binding editor, recorder and presets |
| [tests](tests/) | Regression tests for the engine, Windows APIs and desktop lifecycle |
| [tools](tools/) | Packaging, GUI smoke tests and screenshot generation |
| [docs](docs/) | User guide and hardware verification |
| [.github](.github/) | CI, releases and issue forms |

## Test a change

```powershell
py -3.12 -m unittest discover -v
py -3.12 -m mousechord --check
py -3.12 -m tools.smoke
```

On other platforms, run `python -m unittest discover -v` to exercise the portable engine. Windows tests will be skipped. The GUI checks require an interactive Windows desktop. Consult the [manual checks](docs/verification.md) before changing input handling or startup behavior.

## Build the portable executable

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r tools/requirements-build.txt
.\.venv\Scripts\python.exe -m tools.build
Get-FileHash .\dist\MouseChord.exe -Algorithm SHA256
```

The build uses the version in `mousechord/__init__.py` and the tray icon artwork. Build tools are separate from the app. Generated files belong in `build/` and `dist/`.

## Submit a pull request

Keep the change focused. Add a regression test for a bug fix and update the guide for user-facing changes. Include screenshots for visual changes. Describe any hardware checks you could not run.

## Maintainer releases

Update the three-part application version and add a matching section to [CHANGELOG.md](CHANGELOG.md). After reviewing Windows checks, use a commit on main whose entire message is `Release MouseChord vX.Y.Z`, substituting the new version. The [workflow](.github/workflows/windows.yml) publishes only after tests and packaging pass. It verifies the public Latest release and compares all three downloaded assets with the built files. Use a new version for corrections to a published build.
