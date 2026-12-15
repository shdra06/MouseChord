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
        self.counts, self.points = {}, {}
        self.bind("<Configure>", self.draw)
        self.bind("<Button-1>", self.pick)
        self.bind("<Motion>", self.move)
        self.bind("<Leave>", lambda e: self.highlight(None))
        self.bind("<FocusOut>", lambda e: self.highlight(None))
        for key in ("Right", "Down", "Left", "Up"):
            self.bind("<" + key + ">", self.traverse)
        for key in ("space", "Return"):
            self.bind("<" + key + ">", lambda e: self.choose(self.hover or self.target or "Left"))

    def traverse(self, event):
        order = BUTTONS + WHEEL
        i = order.index(self.hover or self.target or "Left")
        self.highlight(order[(i + (1 if event.keysym in ("Right", "Down") else -1)) % len(order)])

    def hit(self, event):
        for item in reversed(self.find_overlapping(event.x, event.y, event.x, event.y)):
            for tag in self.gettags(item):
                if tag in LABELS:
                    return tag
        return None

    def pick(self, event):
        key = self.hit(event)
        if key:
            self.focus_set()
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
        self.counts = {b: sum(not row[1].startswith("Key ") and
                              row[1].split("+")[-1] == b for row in rules) for b in LABELS}
        self.colors()

    def colors(self):
        for name in LABELS:
            on, over = name == self.target, name == self.hover
            self.itemconfigure("card"+name, fill="#393570" if on else "#313755" if over else "#22263e",
                               outline=LILAC if on or over else "#363b57")
            self.itemconfigure("lead"+name, fill=LILAC if on or over else "#646b8f")
            self.itemconfigure("dot"+name, fill=MINT if self.counts.get(name) else "#77809e")
            self.itemconfigure("count"+name, text=str(self.counts.get(name) or ""))
            small = name in ("Back", "Forward", "Middle")
            face = "#8374ff" if on else "#beb7ff" if over else "#444964" if small else "#dce0ee"
            self.itemconfigure("face"+name, fill=face)
            self.itemconfigure("pin"+name, fill="white" if on else "#6c60ec")

    def draw(self, event=None):
        w, h = self.winfo_width(), self.winfo_height()
        if min(w, h) < 60:
            return
        self.delete("all")
        # Center the device separately from captions, allowing the panel to stretch.
        s = min((w-20)/548, (h-48)/258, 1.55)
        ox, oy = w/2, (h-46)/2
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
            curve([(x*sign,y) for x,y in shape], "#dce0ee","#80869f", tags=(name,"face"+name))
        pill(self, *xy(-11,-88), 22*s, 70*s, 10*s, fill="#2b3047", tags="Middle")
        pill(self, *xy(-8,-83), 16*s, 53*s, 8*s, fill="#5b607a", tags=("Middle","faceMiddle"))
        for y in range(-77,-33,4):
            line([(-5,y),(5,y)], "#9599b4", max(1,s), ("Middle",))
        for name,y in (("Forward",-27),("Back",10)):
            pill(self, *xy(-76,y), 13*s, 33*s, 5*s, fill="#444964", outline="#aab0c8",
                 tags=(name,"face"+name))
        # Engraved M mark and center LED.
        line([(-3,2),(3,2)],"#6760dd",3)
        line([(-10,70),(-10,55),(0,65),(10,55),(10,70)],"#939bb6",max(2,3*s))
        title_font = ("Segoe UI", -min(16,max(12,round(13*s))), "bold")
        for name, side, y, x0, y0 in (("Left",-1,-77,-39,-66), ("Forward",-1,-11,-70,-11),
                                       ("Back",-1,55,-70,26), ("Right",1,-77,39,-66),
                                       ("Middle",1,1,0,-54)):
            x = -265 if side < 0 else 139
            line([(x0,y0),(side*93,y0),(side*119,y),(side*140,y)],
                 "#626a86", 1.5, (name,"lead"+name))
            oval(x0,y0,4,4, fill=LILAC, outline="#f0eefe", tags=(name,"pin"+name))
            pill(self, *xy(x,y-18),126*s,36*s,10*s, fill="#22263e", tags=(name,"card"+name))
            oval(x+13,y,3,3,fill=MINT,outline="",tags=(name,"dot"+name))
            self.create_text(*xy(x+24,y), text=LABELS[name], font=title_font,
                             fill="#f7f7ff", anchor="w", tags=(name,))
            self.create_text(*xy(x+113,y), font=("Segoe UI",-11,"bold"),
                             fill=MINT, tags=(name,"count"+name))
            self.points[name] = xy(x+63,y)
        width = (w-52)/4
        for i,name in enumerate(WHEEL):
            x = 14+i*(width+8)
            pill(self,x,h-45,width,32,9,fill="#22263e",tags=(name,"card"+name))
            self.create_text(x+width/2,h-29, text=("↑","↓","←","→")[i]+"   "+LABELS[name],
                             fill="#e5e7fc", font=("Segoe UI",-12,"bold"), tags=(name,))
            self.points[name] = (x+width/2,h-29)
        self.colors()
