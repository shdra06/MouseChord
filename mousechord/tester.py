"""Temporary preview and live diagnostics for the current saved configuration."""
import tkinter as tk
from tkinter import ttk, messagebox

from mousechord.diagnostics import TestSession

INK, MUTED, ACCENT = "#1d2237", "#5b637c", "#5945dc"
PANEL, MINT, BG = "#171b32", "#65efd4", "#eef0f7"
GOOD = {"Would run","Matched","Sent"}
ISSUE = {"Blocked","Failed","Unbound","Skipped","Warning","Ignored","Stopped"}
HIGHLIGHT = GOOD | ISSUE | {"Waiting","Fallback","Gesture","Focus","Native","Ready","Rules"}


class LiveTest:
    def __init__(self, editor):
        self.editor = editor
        self.resume = editor.active
        self.config = dict(editor.shared, devices=editor.profiles)
        self.session = self.timer = None
        self.items, self.follow = {}, True
        self.frame = None
        self.unsaved = editor.draft() != editor.original
        self.w = w = tk.Toplevel(editor.root, bg=BG)
        w.title("MouseChord  •  Live test")
        w.transient(editor.root)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Escape>", lambda event: self.close())
        w.bind("<Destroy>", self.destroyed, add="+")
        self.z = min(editor.scale, max(1,(w.winfo_screenheight()-90)/630))
        px = self.px
        width = min(px(910),w.winfo_screenwidth()-30)
        height = min(px(690),w.winfo_screenheight()-86)
        w.geometry(f"{width}x{height}")
        w.minsize(min(px(790),width),min(px(585),height))
        w.columnconfigure(0,weight=1)
        w.rowconfigure(3,weight=1)
        top = tk.Frame(w,bg="white",padx=px(18),pady=px(11))
        top.grid(row=0,column=0,sticky="ew")
        self.label(top,"Live test",21,bold=True).pack(side="left")
        self.badge = self.label(top,"Starting",13,ACCENT,True)
        self.badge.pack(side="left",padx=px(16))
        self.button(top,"Done",self.close,True).pack(side="right")
        self.switch = self.button(top,"Run live…",self.change_mode)
        self.switch.pack(side="right",padx=px(8))
        configs = [editor.shared,*editor.profiles.values()]
        scopes = sorted({a.lower() for c in configs for a,_,_,_ in c["rules"] if a!="*"})
        self.app = ttk.Combobox(top,values=["All apps", *scopes],state="readonly",width=17)
        self.app.current(0)
        self.app.pack(side="right",padx=(px(4),px(12)))
        self.app.bind("<<ComboboxSelected>>", lambda e:self.start(False))
        self.label(top,"Test as",13,MUTED).pack(side="right")
        self.banner = self.label(w,"",13,MUTED,anchor="w")
        self.banner.grid(row=1,column=0,sticky="ew",padx=px(18),pady=px(7))
        hero = tk.Frame(w,bg=BG,height=px(207))
        hero.grid(row=2,column=0,sticky="ew",padx=px(16))
        hero.grid_propagate(False)
        hero.columnconfigure(0,weight=5,uniform="pane")
        hero.columnconfigure(1,weight=6,uniform="pane")
        hero.rowconfigure(0,weight=1)
        self.pad = tk.Canvas(hero,bg=PANEL,highlightthickness=0,cursor="crosshair",width=1,height=1)
        self.pad.grid(row=0,column=0,sticky="nsew",padx=(0,px(10)))
        self.pad.bind("<Configure>", self.layout)
        w.bind("<Configure>",self.bounds,add="+")
        card = tk.Frame(hero,bg="white",padx=px(15),pady=px(11))
        card.grid(row=0,column=1,sticky="nsew")
        self.device = self.label(card,"",13,MUTED,anchor="w")
        self.device.pack(fill="x")
        self.stage = self.label(card,"",12,ACCENT,True,anchor="w")
        self.stage.pack(fill="x",pady=(px(12),0))
        self.subject = self.label(card,"",19,bold=True,anchor="w")
        self.subject.pack(fill="x")
        self.reason = self.label(card,"",14,MUTED,anchor="nw",justify="left",wraplength=px(365))
        self.reason.pack(fill="both",expand=True,pady=(px(4),0))
        card.bind("<Configure>",lambda e:self.reason.configure(wraplength=max(50,e.width-px(38))))
        pane = tk.Frame(w,bg="white",padx=px(12),pady=px(10))
        pane.grid(row=3,column=0,sticky="nsew",padx=px(16),pady=px(12))
        bar = tk.Frame(pane,bg="white")
        bar.pack(fill="x",pady=(0,px(6)))
        self.label(bar,"Event history",16,bold=True).pack(side="left")
        self.button(bar,"Clear",self.clear).pack(side="right")
        self.button(bar,"Copy report",self.copy).pack(side="right",padx=px(6))
        self.button(bar,"No signal?",self.help).pack(side="right")
        self.follow_button = self.button(bar,"Follow latest",self.latest)
        self.follow_button.pack(side="right",padx=px(6))
        self.follow_button.configure(state="disabled")
        self.detail = self.label(pane,"",13,MUTED,anchor="nw",justify="left",height=3)
        self.detail.pack(side="bottom",fill="x",pady=(px(7),0))
        pane.bind("<Configure>",lambda e:self.detail.configure(wraplength=max(50,e.width-px(32))))
        table = self.table = ttk.Treeview(pane,columns=("Time","Stage","Input","Details"),
                                         selectmode="browse",show="headings",height=2)
        for name, size in zip(table["columns"],(78,104,178,330)):
            table.column(name,width=px(size),minwidth=45,stretch=name in ("Input","Details"))
            table.heading(name,text=name.upper(),anchor="w")
        table.tag_configure("good",foreground="#006957",background="#e8faf5")
        table.tag_configure("issue",foreground="#934215",background="#fff3e7")
        table.tag_configure("device",foreground=MUTED)
        scroll = ttk.Scrollbar(pane,command=table.yview)
        scroll.pack(side="right",fill="y")
        table.configure(yscrollcommand=scroll.set)
        table.pack(fill="both",expand=True)
        table.bind("<<TreeviewSelect>>", self.inspect)
        w.grab_set()
        w.focus_set()
        self.start(False)
        self.update()

    def px(self,n):
        return round(n*self.z)

    def label(self,parent,text,size,color=INK,bold=False,**kwargs):
        return tk.Label(parent,text=text,bg=parent["bg"],fg=color,
                        font=("Segoe UI",-self.px(size),"bold" if bold else "normal"),**kwargs)

    def button(self,parent,text,fn,primary=False):
        return tk.Button(parent,text=text,command=fn,font=("Segoe UI",-self.px(13),"bold"),
                         cursor="hand2",bd=0,padx=self.px(10),pady=self.px(6),relief="flat",
                         bg=ACCENT if primary else "#eeedff",fg="white" if primary else "#403794")

    def bounds(self,event=None):
        if self.session:
            x,y = self.pad.winfo_rootx(), self.pad.winfo_rooty()
            self.session.bounds = (x,y,x+self.pad.winfo_width(),y+self.pad.winfo_height())

    def layout(self,event):
        pad, px = self.pad, self.px
        pad.delete("all")
        self.frame = None
        w,h = event.width,event.height
        for x in range(px(16),w,px(22)):
            for y in range(px(43),h-px(32),px(22)):
                pad.create_oval(x,y,x+2,y+2,fill="#353b5a",outline="")
        pad.create_text(px(15),px(18),anchor="w",text="TEST PAD",fill=MINT,font=("Segoe UI",-px(12),"bold"))
        pad.create_text(w/2,h/2,fill="white",text="Press a button here",tags="guide",
                        font=("Segoe UI",-px(18),"bold"))
        pad.create_text(w/2,h/2+px(26),fill="#ced2ed",text="Click, scroll or hold and draw",tags="guide",
                        font=("Segoe UI",-px(14)))
        pad.create_text(px(15),h-px(17),fill="#f2f1ff",text="",anchor="w",tags="last",
                        font=("Segoe UI",-px(13),"bold"))
        self.bounds()

    def start(self,live):
        old = self.session
        self.session = TestSession(live, self.app.get() if self.app.current()>0 else "*")
        self.bounds()
        self.app.configure(state="disabled" if live else "readonly")
        self.switch.configure(text="Back to preview" if live else "Run live…")
        message = ("Live output is ON. Test in the target app. Ctrl + Alt + F8 pauses all bindings."
                   if live else "Preview uses saved bindings in the pad. MouseChord actions are off.")
        if self.unsaved:
            message += " Unsaved changes excluded."
        self.mode_message = message
        self.banner.configure(text="Switching modes. Wait for the mode badge before testing.",fg=MUTED)
        self.clear()
        if self.editor.service:
            try:
                self.editor.service.request(self.config, test=self.session, ending=old)
            except (OSError, RuntimeError) as exc:
                self.session.state = "Stopped"
                self.session.emit("Failed","Input service",str(exc))

    def change_mode(self):
        if self.session.live:
            self.start(False)
        elif messagebox.askyesno("Run real bindings?",
                "Saved bindings will run throughout Windows, including macros, clicks and launchers. "
                "Test in a safe window. Press Ctrl+Alt+F8 to stop. Continue?",parent=self.w,default="no"):
            self.start(True)

    def clear(self):
        self.session.events.clear()
        self.session.trail.clear()
        self.frame = None
        self.items.clear()
        self.table.delete(*self.table.get_children())
        self.stage.configure(text="READY",fg=ACCENT)
        self.subject.configure(text="Waiting for input")
        self.reason.configure(text="Use the test pad to check the current mouse. Choose Test as for an app-specific rule.")
        self.pad.itemconfigure("last",text="")
        self.pad.itemconfigure("guide",state="normal")
        self.latest()

    def paint(self):
        points = list(self.session.trail)
        if self.frame == points:
            return
        self.frame = points
        pad = self.pad
        pad.delete("stroke")
        if not points:
            return
        pad.itemconfigure("guide",state="hidden")
        x0,y0,_,_ = self.session.bounds
        line = [(x-x0,y-y0) for x,y in points]
        # Show the shape even when testing in a different foreground app.
        if not self.session.inside(*points[0]):
            xs,ys = zip(*points)
            width,height = pad.winfo_width(),pad.winfo_height()
            scale = min(1, max(1,width-self.px(36))/max(1,max(xs)-min(xs)),
                        max(1,height-self.px(78))/max(1,max(ys)-min(ys)))
            midx,midy = (min(xs)+max(xs))/2,(min(ys)+max(ys))/2
            line = [(width/2+(x-midx)*scale, height/2+(y-midy)*scale) for x,y in points]
        if len(line)>1:
            pad.create_line(*line,fill=MINT,width=self.px(3),capstyle="round",tags="stroke")
        x,y = line[-1]
        r = self.px(5)
        pad.create_oval(x-r,y-r,x+r,y+r,fill="white",outline="#8f83ff",width=2,tags="stroke")
        pad.tag_raise("last")

    def append(self,event):
        stage, key, detail = event.stage, event.subject, event.detail
        tag = "good" if stage in GOOD else "issue" if stage in ISSUE else "device" if stage=="Device" else "plain"
        row = self.table.insert("","end",values=(f"{event.ms/1000:.3f}",stage,key,detail),tags=(tag,))
        self.items[row] = event
        if len(self.items)>200:
            first = next(iter(self.items))
            self.table.delete(first)
            del self.items[first]
        if stage in ("Down","Up","Wheel","Motion","Gesture"):
            self.pad.itemconfigure("last",text=f"{key}   ·   {stage}")
        if stage in HIGHLIGHT:
            color = "#00725d" if stage in GOOD else "#98430b" if stage in ISSUE else ACCENT
            self.stage.configure(text=stage.upper(),fg=color)
            self.subject.configure(text=key)
            self.reason.configure(text=detail)

    def update(self):
        session = self.session
        self.badge.configure(text=session.state.upper(),fg="#934215" if session.live else ACCENT)
        self.device.configure(text=session.device)
        if session.state in ("Live","Preview"):
            self.banner.configure(text=self.mode_message,fg="#934215" if session.live else MUTED)
        if session.state=="Stopped":
            self.banner.configure(text="Test stopped. Bindings are paused. Close this window to return to the editor.")
            self.switch.configure(state="disabled")
            self.app.configure(state="disabled")
        for _ in range(80):
            try:
                item = session.events.popleft()
            except IndexError:
                break
            self.append(item)
        if self.follow and self.items:
            self.table.see(next(reversed(self.items)))
        self.paint()
        self.timer = self.w.after(40,self.update)

    def inspect(self,event=None):
        selected = self.table.selection()
        if selected and selected[0] in self.items:
            self.follow = False
            self.follow_button.configure(state="normal")
            item = self.items[selected[0]]
            self.detail.configure(text=f"{item.stage}   ·   {item.subject}   ·   {item.detail}")

    def latest(self):
        self.follow = True
        self.table.selection_remove(*self.table.selection())
        self.follow_button.configure(state="disabled")
        self.detail.configure(text="Select any event for details and to stop scrolling. The latest 200 events are kept.")

    def copy(self):
        if not self.items:
            self.detail.configure(text="No events to copy yet.")
            return
        self.w.clipboard_clear()
        report = [f"MouseChord · {self.session.state} · elapsed milliseconds"]
        report.extend(f"{e.ms}  {e.stage}  {e.subject}  {e.detail}" for e in self.items.values())
        self.w.clipboard_append("\n".join(report))
        self.detail.configure(text="Copied to the clipboard. Review device and app names before sharing.")

    def help(self):
        messagebox.showinfo("Check a missing input",
            "Start in Preview. Move onto the dark pad and click Left to check detection.\n\n"
            "No Device row? Windows may only expose the standard button event. "
            "A Device row alone means a raw report arrived without a matching standard button event.\n\n"
            "If only one button is missing, check its mouse software. A driver may send a keyboard shortcut "
            "or expose no separate input. This tester does not record keyboard text.\n\n"
            "Check the device profile, app and modifier keys. Save any draft before testing. "
            "A Sent result confirms playback, not the response of the app or display.",parent=self.w)

    def close(self):
        self.w.destroy()

    def destroyed(self,event):
        if event.widget != self.w:
            return
        if self.timer:
            self.w.after_cancel(self.timer)
        self.editor.tester = None
        if self.editor.service and not self.editor.closed:
            try:
                self.editor.service.request(self.config if self.resume else None, ending=self.session)
            except (RuntimeError,OSError) as exc:
                self.editor.message.set(str(exc))
