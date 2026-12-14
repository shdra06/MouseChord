"""Capture only the client area of the isolated default editor on the CI runner."""
import base64
import ctypes as C
from ctypes import wintypes as W
import io
import tkinter as tk
from PIL import Image

from mousechord import Editor
from winio import user, api, HANDLE

root = tk.Tk()
editor = Editor(root, check=True)
root.geometry("1170x810+0+0")
editor.message.set("Ctrl + Alt + F8 pauses all bindings.")
root.update()
hwnd = root.winfo_id()
width, height = root.winfo_width(), root.winfo_height()
gdi = C.WinDLL("gdi32")
dc = api(user, "GetDC", HANDLE, HANDLE)(hwnd)
dest = api(gdi, "CreateCompatibleDC", HANDLE, HANDLE)(dc)
bitmap = api(gdi, "CreateCompatibleBitmap", HANDLE, HANDLE, C.c_int, C.c_int)(dc, width, height)
select = api(gdi, "SelectObject", HANDLE, HANDLE, HANDLE)
old = select(dest, bitmap)
ok = api(user, "PrintWindow", W.BOOL, HANDLE, HANDLE, W.UINT)(hwnd, dest, 3)
select(dest, old)
bits = C.create_string_buffer(4*width*height)
header = (C.c_int*10)(40, width, -height, 32*65536+1)
read = api(gdi, "GetDIBits", C.c_int, HANDLE, HANDLE, W.UINT, W.UINT, HANDLE, HANDLE, W.UINT)
lines = read(dest, bitmap, 0, height, bits, C.byref(header), 0)
api(gdi, "DeleteObject", W.BOOL, HANDLE)(bitmap)
api(gdi, "DeleteDC", W.BOOL, HANDLE)(dest)
api(user, "ReleaseDC", C.c_int, HANDLE, HANDLE)(hwnd, dc)
editor.exit()
if ok and lines:
    preview = Image.frombytes("RGB", (width, height), bits.raw, "raw", "BGRX")
    preview = preview.quantize(128)
    if len(preview.getcolors()) > 30:
        preview.save("Editor.png")
        buf = io.BytesIO()
        preview.thumbnail((850, 650))
        preview.save(buf, format="PNG")
        data = base64.b64encode(buf.getvalue()).decode()
        for n in range(0, len(data), 2048):
            print("UI-PREVIEW", data[n:n+2048])
