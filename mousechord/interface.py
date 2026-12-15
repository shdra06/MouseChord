"""Display scaling and vector dropdown indicators for the desktop editor."""
import ctypes as C
import tkinter as tk
from tkinter import ttk
from tkinter import font


def enable_dpi():
    # Call before creating any HWND. Windows otherwise stretches the entire client.
    user = C.windll.user32
    try:
        user.SetProcessDpiAwarenessContext(C.c_void_p(-4))
    except AttributeError:
        user.SetProcessDPIAware()


def scale_for(root):
    try:
        dpi = C.windll.user32.GetDpiForSystem()
    except AttributeError:
        dpi = root.winfo_fpixels("1i")
    return max(1, min(dpi/96, (root.winfo_screenwidth()-44)/1000,
                      (root.winfo_screenheight()-80)/715, 2.5))


def apply_style(editor):
    z = editor.scale
    root = editor.root
    style = ttk.Style(root)
    px = lambda n: round(n*z)
    editor.device.scale = z
    editor.steps.master.configure(width=px(410))
    editor.hint.configure(wraplength=px(362))
    editor.table.master.master.master.rowconfigure(0, minsize=px(335))
    for key, size in zip(editor.table["columns"], (100, 116, 181, 70)):
        editor.table.column(key, width=px(size))
    style.configure("Treeview", rowheight=px(35), font=("Segoe UI",-px(14)))
    style.configure("Treeview.Heading", font=("Segoe UI",-px(12),"bold"))
    style.configure("Vertical.TScrollbar", arrowsize=px(15))
    root.option_add("*TCombobox*Listbox.font", f"{{Segoe UI}} -{px(14)}")
    def adjust(widget):
        if isinstance(widget, (tk.Label, tk.Text, tk.Button, tk.Checkbutton)):
            f = font.Font(font=widget.cget("font"))
            size = int(f.cget("size"))
            if size < 0:
                widget.configure(font=(f.cget("family"),-px(size*-1 + int(size in (-13,-12,-11))),
                                       f.cget("weight")))
        if isinstance(widget, (ttk.Combobox, ttk.Entry)):
            widget.configure(font=("Segoe UI",-px(14)))
        for child in widget.winfo_children():
            adjust(child)
    adjust(root)
    # A full-height hit area with an open chevron instead of the stock tiny arrow.
    w, h = px(28), px(19)
    img = tk.PhotoImage(width=w, height=h)
    for x in range(w):
        y = round(h*.66 - abs(x-w/2)*.84)
        if abs(x-w/2) <= px(5):
            img.put("#4c5277", to=(x, y, x+1, y+max(2,px(2))))
    editor.dropdown_icon = img
    style.element_create("MC.downarrow", "image", img, sticky="")
    style.layout("TCombobox", [("Combobox.field", {"sticky":"nswe", "children":[
        ("MC.downarrow", {"side":"right", "sticky":"ns"}),
        ("Combobox.padding", {"expand":1,"sticky":"nswe","children":[
            ("Combobox.textarea",{"sticky":"nswe"})]})]})])
