"""Build the portable Windows executable using the app's icon and version."""
from pathlib import Path
import struct
import subprocess
import sys

from mousechord import __version__
from mousechord.desktop import icon_pixels


def main():
    work = Path("build/resources")
    work.mkdir(parents=True, exist_ok=True)
    version = tuple(int(n) for n in __version__.split(".")) + (0,)
    if len(version) != 4:
        raise ValueError("Expected a three-part version")
    fields = {
        "FileDescription": "MouseChord for Windows",
        "FileVersion": __version__,
        "InternalName": "MouseChord",
        "OriginalFilename": "MouseChord.exe",
        "ProductName": "MouseChord",
        "ProductVersion": __version__,
        "LegalCopyright": "Copyright (c) 2026 MouseChord contributors",
    }
    entries = ", ".join(f"StringStruct({k!r}, {v!r})" for k, v in fields.items())
    info = work / "version.txt"
    resource = f"""VSVersionInfo(
        ffi=FixedFileInfo(filevers={version}, prodvers={version}, mask=63,
                          flags=0, OS=0x40004, fileType=1, subtype=0, date=(0, 0)),
        kids=[StringFileInfo([StringTable('040904B0', [{entries}])]),
              VarFileInfo([VarStruct('Translation', [1033, 1200])])])
    """.strip()
    compile(resource, str(info), "eval")
    info.write_text(resource, encoding="utf-8")
    # ICO stores the color bitmap above a monochrome mask, both bottom-up.
    icon = work / "MouseChord.ico"
    pixels = icon_pixels(True)
    dib = struct.pack("<IiiHHIIiiII", 40, 32, 64, 1, 32, 0, len(pixels), 0, 0, 0, 0)
    body = dib + pixels + bytes(128)
    icon.write_bytes(struct.pack("<HHHBBBBHHII", 0, 1, 1, 32, 32, 0, 0, 1, 32, len(body), 22) + body)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile",
                    "--windowed", "--name", "MouseChord", "--icon", str(icon),
                    "--version-file", str(info), "launch.pyw"], check=True)


if __name__ == "__main__":
    main()
