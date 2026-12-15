"""Capture only the client area of the isolated default editor on the CI runner."""
import ctypes as C
from ctypes import wintypes as W
import tkinter as tk
from PIL import Image

from mousechord.editor import Editor
from mousechord.winio import user, api, HANDLE

root = tk.Tk()
editor = Editor(root, check=True)
root.geometry("1170x810+0+0")
editor.message.set("Ctrl + Alt + F8 pauses all bindings.")
root.update()
editor.live_test()
root.update()
demo = editor.tester
demo.w.geometry("910x690+0+0")
root.update()
from mousechord.engine import Engine, DEFAULT
session = demo.session
session.state = "Preview"
engine = Engine(DEFAULT,lambda _: None)
session.bind(engine,"Shared")
x,y = session.bounds[:2]
session.input("Forward",True,0,x+100,y+143,"*","")
engine.event("Forward",True,0,x+100,y+143)
session.motion(x+105,y+63,100)
engine.move(x+105,y+63)
session.input("Forward",False,200,x+105,y+63,"*","")
engine.event("Forward",False,200)
root.after(140,root.quit)
root.mainloop()
hwnd = demo.w.winfo_id()
width, height = demo.w.winfo_width(), demo.w.winfo_height()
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
if not ok or lines != height:
    raise RuntimeError("Could not capture editor")
preview = Image.frombytes("RGB", (width, height), bits.raw, "raw", "BGRX")
if len(preview.quantize(128).getcolors()) < 30:
    raise RuntimeError("Editor preview looks blank")
preview.save("Editor.png")
print(f"Editor preview {width} x {height}")
import base64
payload = base64.b64encode(open("Editor.png","rb").read()).decode()
for i in range(0,len(payload),4096):
    print("VIEWDATA="+payload[i:i+4096])
