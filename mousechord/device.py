"""Scalable mouse control. Shapes, leaders and text share the same click targets."""
import tkinter as tk

from mousechord.engine import BUTTONS, WHEEL

PANEL = "#15182b"
LILAC = "#aaa1ff"
MINT = "#65efd4"
LABELS = {"Left": "Left click", "Right": "Right click", "Middle": "Wheel click",
          "Forward": "Forward", "Back": "Back", "WheelUp": "Scroll up",
          "WheelDown": "Scroll down", "WheelLeft": "Tilt left", "WheelRight": "Tilt right"}


def pill(c, x, y, w, h, r, **attrs):
    return c.create_polygon(x+r, y, x+w-r, y, x+w, y, x+w, y+r, x+w, y+h-r,
                            x+w, y+h, x+w-r, y+h, x+r, y+h, x, y+h, x, y+h-r,
                            x, y+r, x, y, smooth=True, splinesteps=16, **attrs)


def mix(a, b, t):
    return "#" + "".join(f"{round(int(a[i:i+2],16)*(1-t)+int(b[i:i+2],16)*t):02x}"
                         for i in (1, 3, 5))


class DeviceMap(tk.Canvas):
    def __init__(self, master, choose):
        super().__init__(master, bg=PANEL, width=1, height=1, bd=0, highlightthickness=0,
                         takefocus=True)
        self.choose = choose
        self.target = self.hover = None
        self.controls = BUTTONS + WHEEL
        self.seen = set()
        self.page = 0
        self.scale = 1.0
        self.counts, self.points = {}, {}
        self.bind("<Configure>", self.draw)
        self.bind("<Button-1>", self.pick)
        self.bind("<Motion>", self.move)
        self.bind("<Leave>", lambda e: self.highlight(None))
        self.bind("<FocusOut>", lambda e: self.highlight(None))
        for key in ("Right", "Down", "Left", "Up"):
            self.bind("<" + key + ">", self.traverse)
        for key in ("space", "Return"):
            self.bind("<" + key + ">", self.enter)

    def configure_mouse(self, controls, seen=()):
        self.controls = tuple(controls)
        self.seen = set(seen)
        self.hover = None
        self.page = 0
        self.draw()

    def traverse(self, event):
        order = tuple(self.points)
        if not order:
            return
        choice = self.hover or self.target
        i = order.index(choice) if choice in order else -1
        self.highlight(order[(i + (1 if event.keysym in ("Right", "Down") else -1)) % len(order)])

    def enter(self, event):
        key = self.hover or self.target
        if key in self.points:
            self.choose(key)
        elif self.points:
            self.choose(next(iter(self.points)))

    def hit(self, event):
        for item in reversed(self.find_overlapping(event.x, event.y, event.x, event.y)):
            for tag in self.gettags(item):
                if tag in self.points or tag in ("nextPage","prevPage"):
                    return tag
        return None

    def pick(self, event):
        key = self.hit(event)
        if key:
            self.focus_set()
            if key in ("nextPage", "prevPage"):
                self.page += 1 if key == "nextPage" else -1
                self.hover = None
                self.draw()
            else:
                self.choose(key)

    def move(self, event):
        self.highlight(self.hit(event))

    def highlight(self, key):
        if self.hover != key:
            self.hover = key
            self.configure(cursor="hand2" if key else "")
            self.colors()

    def select(self, target, rules):
        self.target = target
        self.counts = {}
        for row in rules:
            if not row[1].startswith("Key "):
                b = row[1].split("+")[-1]
                self.counts[b] = self.counts.get(b,0)+1
        if target and target.startswith("Button") and target in self.controls and target not in self.points:
            self.page = [b for b in self.controls if b.startswith("Button")].index(target)//6
            self.draw()
        self.colors()

    def colors(self):
        for name in self.points:
            on, over = name == self.target, name == self.hover
            self.itemconfigure("card"+name, fill="#393570" if on else "#313755" if over else "#22263e",
                               outline=LILAC if on or over else "#363b57")
            self.itemconfigure("lead"+name, fill=LILAC if on or over else "#646b8f")
            self.itemconfigure("dot"+name, fill=MINT if self.counts.get(name) else "#77809e")
            self.itemconfigure("count"+name, text=str(self.counts.get(name) or ""))
            small = name not in ("Left", "Right")
            face = "#8374ff" if on else "#beb7ff" if over else "#444964" if small else "#dce0ee"
            self.itemconfigure("face"+name, fill=face)
            self.itemconfigure("pin"+name, fill="white" if on else "#6c60ec")

    def draw(self, event=None):
        w, h = self.winfo_width(), self.winfo_height()
        if min(w, h) < 60:
            return
        self.delete("all")
        self.points.clear()
        z = self.scale
        extras = [b for b in self.controls if b.startswith("Button")]
        wheels = [b for b in WHEEL if b in self.controls]
        bottom = (48 if wheels else 8) + (44 if extras else 0)
        bottom *= z
        # Center the device separately from captions, allowing the panel to stretch.
        s = min((w-20)/548, (h-bottom)/246, 1.85)
        ox, oy = w/2, (h-bottom)/2
        if s <= 0:
            return
        def xy(x, y):
            return ox+x*s, oy+y*s

        def points(coords):
            return [v for x, y in coords for v in xy(x, y)]

        def curve(coords, fill, outline="", width=1, tags=()):
            self.create_polygon(*points(coords), smooth="raw", splinesteps=26, fill=fill,
                                outline=outline, width=width, tags=tags)

        def oval(x, y, a, b, **kw):
            self.create_oval(*xy(x-a, y-b), *xy(x+a, y+b), **kw)

        def line(coords, color, width=1, tags=()):
            self.create_line(*points(coords), fill=color, width=width, capstyle="round", tags=tags)

        for r in range(156, 58, -3):
            oval(0, -3, r, r, fill=mix(PANEL, "#35345f", (156-r)/98), outline="")
        for r in (100, 124):
            oval(0, 0, r, r, outline="#36385a", dash=(2, 6))
        for r in range(14, 0, -2):
            oval(0, 8, 66+r, 111+r*.5, fill=mix("#27284a", "#0a0d1c", 1-r/14), outline="")
        shell = [(0,-113), (51,-113), (66,-91), (68,-43),
                 (68,1), (78,32), (68,72), (60,104), (35,115), (0,115),
                 (-35,115), (-60,104), (-68,72), (-78,32), (-68,1), (-68,-43),
                 (-66,-91), (-51,-113), (0,-113)]
        curve(shell, "#313751", "#838aa3", 1.2)
        for i in range(13):
            scale = 1 - .005*i
            curve([(x*scale, y*scale-2) for x,y in shell],
                  mix("#676f89", "#c2c9dc", i/12))
        palm = [(0,-12),(27,-12),(50,-12),(61,-22),(61,7),(72,38),(60,75),
                (52,98),(28,106),(0,106),(-28,106),(-52,98),(-60,75),
                (-72,38),(-61,7),(-61,-22),(-50,-12),(-27,-12),(0,-12)]
        for i in range(20):
            curve([(x*(1-i*.022), (y-32)*(1-i*.026)+32-i*.8) for x,y in palm],
                  mix("#cbd0e1","#edf0f8",i/19))
        for sign, name in ((-1, "Left"), (1, "Right")):
            shape = [(2,-109),(41,-109),(64,-94),(64,-46),(64,-37),(64,-29),(63,-22),
                     (48,-12),(29,-12),(13,-13),(11,-25),(12,-81),(2,-91),
                     (2,-98),(2,-104),(2,-109)]
            if name in self.controls:
                curve([(x*sign,y) for x,y in shape], "#dce0ee","#80869f", tags=(name,"face"+name))
        if "Middle" in self.controls or wheels:
            pill(self, *xy(-11,-88), 22*s, 70*s, 10*s, fill="#2b3047", tags="Middle")
            pill(self, *xy(-8,-83), 16*s, 53*s, 8*s, fill="#5b607a", tags=("Middle","faceMiddle"))
            for y in range(-77,-33,4):
                line([(-5,y),(5,y)], "#9599b4", max(1,s), ("Middle",))
        for name,y in (("Forward",-27),("Back",10)):
            if name not in self.controls:
                continue
            pill(self, *xy(-76,y), 13*s, 33*s, 5*s, fill="#444964", outline="#aab0c8",
                 tags=(name,"face"+name))
        # Engraved M mark and center LED.
        line([(-3,2),(3,2)],"#6760dd",3)
        line([(-10,70),(-10,55),(0,65),(10,55),(10,70)],"#939bb6",max(2,3*s))
        fs = max(12, min(round(15*z), int(w/37)))
        title_font = ("Segoe UI", -fs, "bold")
        card = min(w*.27, 162*z)
        for name, side, y, x0, y0 in (("Left",-1,-77,-39,-66), ("Forward",-1,-11,-70,-11),
                                       ("Back",-1,55,-70,26), ("Right",1,-77,39,-66),
                                       ("Middle",1,1,0,-54)):
            if name not in self.controls:
                continue
            x = 16*z if side < 0 else w-16*z-card
            cy = oy+y*s
            cx = x+card if side < 0 else x
            pin = xy(x0,y0)
            bend = ox + side*92*s
            self.create_line(*pin, bend, pin[1], (bend+cx)/2, cy, cx, cy, width=max(2,2*z),
                             fill="#858cad", tags=(name,"lead"+name))
            oval(x0,y0,4.5,4.5, fill=LILAC, outline="#f0eefe", tags=(name,"pin"+name))
            height = min(42*z,54*s)
            pill(self, x, cy-height/2,card,height,10*z, fill="#22263e", tags=(name,"card"+name))
            self.create_oval(x+10*z,cy-3*z,x+16*z,cy+3*z, fill=MINT, outline="",tags=(name,"dot"+name))
            self.create_text(x+23*z,cy, text=LABELS[name], font=title_font,
                             fill="#f7f7ff", anchor="w", tags=(name,))
            self.create_text(x+card-14*z,cy, font=("Segoe UI",-max(11,fs-2),"bold"),
                             fill=MINT, tags=(name,"count"+name))
            self.points[name] = (x+card/2,cy)
        if extras:
            pages = (len(extras)+5)//6
            self.page %= pages
            page = extras[self.page*6:self.page*6+6]
            if pages > 1:
                page = ["prevPage", *page, "nextPage"]
            cy = h-bottom+20*z
            width = (w-24*z)/len(page)
            for i,name in enumerate(page):
                cx = 12*z+(i+.5)*width
                glyph = {"nextPage":"More", "prevPage":"Prev"}.get(name)
                if not glyph:
                    self.points[name] = (cx,cy)
                pill(self,cx-width/2+3*z,cy-17*z,width-6*z,34*z,8*z,
                     fill="#272d49",tags=(name,"card"+name))
                text = glyph or ("B"+name[6:]+(" •" if name in self.seen else ""))
                self.create_text(cx,cy,text=text, fill=MINT if name in self.seen else "white",
                                 font=title_font, tags=(name,"text"+name))
        if wheels:
            width = (w-24*z)/len(wheels)
            for i,name in enumerate(wheels):
                cx,cy = 12*z+(i+.5)*width,h-29*z
                pill(self,cx-width/2+4*z,cy-18*z,width-8*z,36*z,9*z,
                     fill="#22263e",tags=(name,"card"+name))
                dx, dy = {"WheelUp":(0,-1),"WheelDown":(0,1),"WheelLeft":(-1,0),
                          "WheelRight":(1,0)}[name]
                ax = cx - fs*3.05
                self.create_line(ax-dx*7*z,cy-dy*7*z,ax+dx*7*z,cy+dy*7*z,
                                 fill=LILAC,width=max(2,2*z), capstyle="round", tags=(name,))
                self.create_line(ax+dy*5*z,cy-dx*5*z,ax+dx*7*z,cy+dy*7*z,
                                 ax-dy*5*z,cy+dx*5*z, fill=LILAC,width=max(2,2*z),
                                 joinstyle="round",capstyle="round",tags=(name,))
                self.create_text(cx+fs*.75,cy,text=LABELS[name],fill="#f1f2ff",
                                 font=("Segoe UI", -max(12,fs-1),"bold"),tags=(name,))
                self.points[name] = (cx,cy)
        self.colors()
