"""Window geometry and lifetime for the local council toolbar. Never sends input to other apps."""

import ctypes as C
import json
import os
import sys
import time
from ctypes import wintypes as W
from pathlib import Path

U = C.WinDLL("user32", use_last_error=True)
K = C.WinDLL("kernel32", use_last_error=True)


def signature(lib, name, res, *args):
    f = getattr(lib, name)
    f.restype = res
    f.argtypes = args
    return f


hw = W.HWND
fg = signature(U, "GetForegroundWindow", hw)
pidfn = signature(U, "GetWindowThreadProcessId", W.DWORD, hw, C.POINTER(W.DWORD))
getrect = signature(U, "GetWindowRect", W.BOOL, hw, C.POINTER(W.RECT))
visible = signature(U, "IsWindowVisible", W.BOOL, hw)
minimized = signature(U, "IsIconic", W.BOOL, hw)
openproc = signature(K, "OpenProcess", W.HANDLE, W.DWORD, W.BOOL, W.DWORD)
getname = signature(
    K,
    "QueryFullProcessImageNameW",
    W.BOOL,
    W.HANDLE,
    W.DWORD,
    W.LPWSTR,
    C.POINTER(W.DWORD),
)
close = signature(K, "CloseHandle", W.BOOL, W.HANDLE)
mutex = signature(K, "CreateMutexW", W.HANDLE, W.LPVOID, W.BOOL, W.LPCWSTR)
ancestor = signature(U, "GetAncestor", hw, hw, W.UINT)
position = signature(
    U, "SetWindowPos", W.BOOL, hw, hw, C.c_int, C.c_int, C.c_int, C.c_int, W.UINT
)
monitor = signature(U, "MonitorFromWindow", W.HANDLE, hw, W.DWORD)


class MI(C.Structure):
    _fields_ = [
        ("size", W.DWORD),
        ("bounds", W.RECT),
        ("work", W.RECT),
        ("flags", W.DWORD),
    ]


infofn = signature(U, "GetMonitorInfoW", W.BOOL, W.HANDLE, C.POINTER(MI))
try:
    U.SetProcessDpiAwarenessContext(C.c_void_p(-4))
except Exception:
    U.SetProcessDPIAware()


def pid(h):
    p = W.DWORD()
    pidfn(h, C.byref(p))
    return p.value


def is_host(h):
    p = openproc(0x1000, False, pid(h))
    if not p:
        return False
    try:
        b = C.create_unicode_buffer(2048)
        n = W.DWORD(len(b))
        if not getname(p, 0, b, C.byref(n)):
            return False
        path = b.value.lower()
        return path.endswith("\\codex.exe") or (
            path.endswith("\\chatgpt.exe") and "\\openai.codex_" in path
        )
    finally:
        close(p)


def bounds(h):
    r = W.RECT()
    if not getrect(h, C.byref(r)):
        return None
    mi = MI()
    mi.size = C.sizeof(mi)
    if infofn(monitor(h, 2), C.byref(mi)):
        a = mi.work
        r.left = max(a.left, r.left)
        r.top = max(a.top, r.top)
        r.right = min(a.right, r.right)
        r.bottom = min(a.bottom, r.bottom)
    if r.right - r.left < 270 or r.bottom - r.top < 160:
        return None
    return (r.left, r.top, r.right, r.bottom)


def appwindows():
    result = []
    fn = C.WINFUNCTYPE(W.BOOL, hw, W.LPARAM)

    @fn
    def enum(h, l):
        if visible(h) and is_host(h) and (minimized(h) or bounds(h)):
            result.append(h)
        return True

    U.EnumWindows(enum, 0)
    return result


ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import picker
import providers

TMP = picker.DATA
TMP.mkdir(parents=True, exist_ok=True)
STATE = TMP / "state.json"
ALIVE = TMP / "running.json"
OPTS = TMP / "bar.json"


def read(p):
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except (ValueError, OSError):
        return {}


def clamp(x, a, b):
    return max(a, min(x, b))


def place(rect, w, h, dx, dy):
    l, t, r, b = rect
    return clamp(r - w - dx, l + 4, r - w - 4), clamp(b - h - dy, t + 4, b - h - 4)


if __name__ == "__main__" and "--inspect" in sys.argv:
    print([(h, bounds(h), h == fg(), bool(minimized(h))) for h in appwindows()])
    sys.exit(0)
import tkinter as tk

tool = vars(picker)


def write(p, d):
    tool["atomic"](p, json.dumps(d, ensure_ascii=False).encode())


families = ("GPT", "CLAUDE", "GEMINI")
colors = {"GPT": "#64d4b1", "CLAUDE": "#ffad83", "GEMINI": "#96bcff"}


def pretty(m):
    s = m.replace("claude-", "").replace("gemini-", "").replace("gpt-", "GPT-")
    import re

    s = re.sub(r"(\d)-(\d)", r"\1.\2", s)
    return " ".join(x.capitalize() if x != "GPT" else x for x in s.split("-"))


def advisors(main):
    return [k for k in families if k != main]


class Bar:
    def __init__(self, test=False):
        self.test = test
        self.r = r = tk.Tk()
        r.withdraw()
        r.title("Roundtable | Advisors")
        r.overrideredirect(True)
        r.attributes("-topmost", True)
        r.configure(bg="#41454d")
        self.box = tk.Frame(r, bg="#23262b", padx=3, pady=3)
        self.box.pack(padx=1, pady=1)
        self.opt = read(OPTS)
        self.drag = None
        self.open = False
        self.host = None
        self.sid = None
        self.override = None
        self.bound_turn = None
        self.last = None
        self.mark = None
        self.displayed = False
        self.xy = None
        self.missing = 0
        self.lastscan = 0
        self.lastread = 0
        self.stamps = None
        self.refresh()
        r.update_idletasks()
        self.handle = ancestor(r.winfo_id(), 2)
        self.mapped = False
        r.bind("<Escape>", lambda e: self.fold())
        self.tick()

    def refresh(self):
        a = read(STATE)
        if self.bound_turn != a.get("turn_id"):
            self.override = None
            self.bound_turn = a.get("turn_id")
        self.sid = self.override or a.get("session_id")
        if not tool["valid"](self.sid):
            self.sid = None
        self.title, db_model = tool["initial"](self.sid)
        current = (
            (db_model if self.override else a.get("model"))
            or db_model
            or tool["main_model"]()
        )
        self.options = tool["catalog"]()
        self.prefs = tool["settings"](self.sid)
        self.main = picker.family(current or "") or "GPT"
        self.errors = a.get("errors", {}) if self.sid == a.get("session_id") else {}
        try:
            self.usage = providers.totals(self.sid)
        except Exception:
            self.usage = {}
        self.current = current
        key = (
            self.sid,
            self.title,
            self.main,
            self.current,
            str(self.prefs),
            str(self.errors),
            str(self.usage),
            self.opt.get("fold"),
        )
        if key != self.last:
            self.last = key
            self.draw()

    def btn(self, title, action, color="#e7eaf0", pad=8):
        w = tk.Label(
            self.box,
            text=title,
            bg="#23262b",
            fg=color,
            font=("Segoe UI", 9),
            padx=pad,
            pady=2,
            cursor="hand2",
            takefocus=1,
        )
        w.pack(side="left", fill="y")
        w.bind("<Enter>", lambda e: w.configure(bg="#393e46"))
        w.bind("<Leave>", lambda e: w.configure(bg="#23262b"))
        w.bind("<Button-1>", lambda e: action(w))
        w.bind("<Return>", lambda e: action(w))
        w.bind("<Button-3>", self.more)
        return w

    def draw(self):
        for w in self.box.winfo_children():
            w.destroy()
        grip = self.btn("⠿", lambda w: None, "#b0b9c6", 4)
        grip.configure(cursor="fleur")

        def start_drag(e):
            if self.xy:
                self.drag = (
                    e.x_root,
                    e.y_root,
                    self.opt.get("dx", 20),
                    self.opt.get("dy", 10),
                )

        grip.bind("<Button-1>", start_drag)
        grip.bind("<B1-Motion>", self.move)
        grip.bind("<ButtonRelease-1>", self.drop)
        if self.opt.get("fold"):
            self.btn("Roundtable  ‹", lambda w: self.fold())
        else:
            short = self.title[:12] + ("…" if len(self.title) > 12 else "")
            self.btn(short + " ▾", self.scope, "#cbd5e1", 6)
            self.btn(
                tool["MODES"][self.prefs["mode"]] + " ▾",
                lambda w: self.more(),
                "#8fe3bd",
                6,
            )
            total = sum(
                x.get("input_tokens", 0) + x.get("output_tokens", 0)
                for x in self.usage.values()
            )
            calls = sum(x.get("calls", 0) for x in self.usage.values())
            self.btn(
                ("~" if any(u["unknown"] for u in self.usage.values()) else "")
                + str(total)
                + " tok | "
                + str(calls)
                + " calls",
                lambda w: self.usage_menu(w),
                "#f4c98a",
                6,
            )
            for k in advisors(self.main):
                label = (
                    pretty(self.prefs[k]) + ("  !" if k in self.errors else "") + "  ▾"
                )
                self.btn(label, lambda w, f=k: self.choices(w, f), colors[k])
            self.btn(
                self.prefs["collab_reasoning"] + "  ⋯",
                lambda w: self.more(),
                "#c2cbd7",
                5,
            )
        for child in self.box.winfo_children():
            if child is not grip:
                child.bind("<Alt-Button-1>", start_drag)
                child.bind("<Alt-B1-Motion>", self.move)
                child.bind("<Alt-ButtonRelease-1>", self.drop)
        self.r.update_idletasks()
        self.wh = (self.r.winfo_reqwidth(), self.r.winfo_reqheight())
        self.xy = None

    def move(self, e):
        if self.drag and self.host:
            rect = bounds(self.host)
            if not rect:
                return
            sx, sy, old_dx, old_dy = self.drag
            self.opt["dx"] = old_dx - (e.x_root - sx)
            self.opt["dy"] = old_dy - (e.y_root - sy)
            self.align(rect)

    def drop(self, e):
        self.drag = None
        self.persist()

    def persist(self):
        if not self.test:
            write(OPTS, self.opt)

    def fold(self):
        self.opt["fold"] = not self.opt.get("fold", False)
        self.persist()
        self.refresh()

    def reset(self):
        self.opt = dict(enabled=True)
        self.persist()
        self.refresh()

    def menu(self):
        return tk.Menu(
            self.r,
            tearoff=False,
            font=("Segoe UI", 10),
            bg="#24272d",
            fg="#f3f5f9",
            activebackground="#385068",
            activeforeground="white",
        )

    def popup(self, w, m):
        self.open = True

        def cleanup(e=None):
            if e and e.widget != m:
                return
            self.open = False
            if m.winfo_exists():
                self.r.after_idle(m.destroy)

        m.bind("<Unmap>", cleanup)
        try:
            self.r.update_idletasks()
            x = w.winfo_rootx()
            y = w.winfo_rooty() - m.winfo_reqheight() - 4
            m.tk_popup(x, y)
        except Exception:
            cleanup()
            raise

    def choices(self, w, k):
        m = self.menu()
        title = {"GPT": "GPT", "CLAUDE": "Claude", "GEMINI": "Gemini"}[k]
        if not self.sid:
            return self.scope(w)
        m.add_command(label=self.title[:24] + " · " + self.sid[-5:], state="disabled")
        m.add_command(
            label=title + " | " + self.prefs["collab_reasoning"], state="disabled"
        )
        if k in self.errors:
            m.add_command(label="Last request  " + self.errors[k], state="disabled")
        m.add_separator()
        for model in self.options[k]:
            m.add_command(
                label=("✓  " if self.prefs[k] == model else "     ") + model,
                command=lambda v=model: self.change(k, v),
            )
        if k == "CLAUDE":
            m.add_separator()
            m.add_command(label="High effort may increase cost", state="disabled")
        self.popup(w, m)

    def usage_menu(self, w):
        m = self.menu()
        m.add_command(label="Peer usage for this chat", state="disabled")
        m.add_separator()
        for k, u in self.usage.items():
            m.add_command(
                label=f"{k}  {u.get('input_tokens', 0)} in + {u.get('output_tokens', 0)} out | {u.get('calls', 0)} calls (missing usage: {u.get('unknown', 0)})",
                state="disabled",
            )
        m.add_separator()
        m.add_command(label="Clear this chat’s counters", command=self.clear_usage)
        self.popup(w, m)

    def clear_usage(self):
        providers.clear(self.sid)
        self.last = None
        self.refresh()

    def choose_thread(self, sid):
        self.override = sid
        self.r.after_idle(self.refresh)

    def scope(self, w):
        m = self.menu()
        m.add_command(label="Choose a chat to configure", state="disabled")
        m.add_separator()
        for sid, (title, model) in tool["threads"]().items():
            label = (
                ("✓  " if self.sid == sid else "     ") + title[:25] + " · " + sid[-5:]
            )
            m.add_command(label=label, command=lambda i=sid: self.choose_thread(i))
        m.add_separator()
        m.add_command(
            label="Follow last submitted prompt",
            command=lambda: self.choose_thread(None),
        )
        self.popup(w, m)

    def change(self, k, v):
        if self.sid and not self.test:
            tool["change_for"](self.sid, k, v)
        self.last = None
        self.r.after_idle(self.refresh)

    def defaults(self):
        import subprocess

        subprocess.Popen(
            [
                str(Path(sys.executable).with_name("pythonw.exe")),
                "-I",
                "-B",
                str(ROOT / "picker.py"),
            ],
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

    def more(self, event=None):
        m = self.menu()
        m.add_command(
            label=self.title[:25] + (" · " + self.sid[-5:] if self.sid else ""),
            state="disabled",
        )
        if self.sid:
            m.add_command(label="Primary  " + pretty(self.current), state="disabled")
            m.add_separator()
            for k, label in [
                ("manual", "On demand"),
                ("quick", "Quick | 2 requests"),
                (
                    "full",
                    "Deep | Up to 6 requests",
                ),
            ]:
                m.add_command(
                    label=("✓  " if self.prefs["mode"] == k else "     ") + label,
                    command=lambda v=k: self.change("mode", v),
                )
            sub = tk.Menu(m, tearoff=False, font=("Segoe UI", 10))
            for n in (0, 1, 2, 4):
                sub.add_command(
                    label=("✓  " if self.prefs["history"] == n else "     ")
                    + str(n)
                    + " pairs",
                    command=lambda v=n: self.change("history", v),
                )
            m.add_cascade(label="History sharing", menu=sub)
            m.add_command(
                label="Reset this chat", command=lambda: self.change("reset", None)
            )
        m.add_separator()
        m.add_command(label="Defaults…", command=self.defaults)
        m.add_command(label="Collapse / expand", command=self.fold)
        m.add_command(label="Reset position", command=self.reset)
        m.add_command(label="Hide toolbar", command=self.stop)
        self.popup(self.box.winfo_children()[-1], m)

    def stop(self):
        self.opt["enabled"] = False
        self.persist()
        self.r.destroy()

    def align(self, rect):
        w, h = self.wh
        xy = place(rect, w, h, self.opt.get("dx", 20), self.opt.get("dy", 10))
        if self.test:
            return
        if xy != self.xy or not self.displayed:
            if not self.mapped:
                self.r.geometry("%dx%d%+d%+d" % (w, h, xy[0], xy[1]))
                self.r.update_idletasks()
                self.handle = ancestor(self.r.winfo_id(), 2)
                # Initial display must not take focus from the native editor.
                st = U.GetWindowLongW(self.handle, -20)
                U.SetWindowLongW(self.handle, -20, st | 0x08000000 | 0x80)
                self.r.deiconify()
                self.r.update_idletasks()
                U.SetWindowLongW(self.handle, -20, (st | 0x80) & ~0x08000000)
                self.mapped = True
            position(self.handle, -1, xy[0], xy[1], w, h, 0x10 | 0x40)
            self.xy = xy
            self.displayed = True

    def tick(self):
        if self.test:
            return
        try:
            now = time.monotonic()
            if not self.drag and not self.open:
                if now - self.lastread > 0.65:
                    self.lastread = now
                    self.opt = read(OPTS)
                    if not self.opt.get("enabled", True):
                        self.r.destroy()
                        return
                    paths = (
                        STATE,
                        OPTS,
                        tool["SETTINGS"],
                        tool["CFG"],
                        TMP / "usage.sqlite",
                    )
                    if self.sid:
                        paths = paths + (tool["location"](self.sid),)
                    stamps = tuple(
                        f.stat().st_mtime_ns if f.exists() else 0 for f in paths
                    )
                    if stamps != self.stamps:
                        self.refresh()
                        self.stamps = stamps
                h = fg()
                if (
                    h
                    and h != self.host
                    and pid(h) != os.getpid()
                    and is_host(h)
                    and bounds(h)
                ):
                    self.host = h
                if now - self.lastscan > 3:
                    self.lastscan = now
                    wins = appwindows()
                    if self.host not in wins:
                        self.host = wins[0] if wins else None
                    self.missing = 0 if wins else self.missing + 1
                    if self.missing >= 4:
                        self.r.destroy()
                        return
                show = bool(
                    self.host
                    and (h == self.host or pid(h) == os.getpid())
                    and visible(self.host)
                    and not minimized(self.host)
                )
                rect = bounds(self.host) if show else None
                if rect:
                    self.align(rect)
                elif self.displayed:
                    U.ShowWindow(self.handle, 0)
                    self.displayed = False
                status = (
                    self.host,
                    self.displayed,
                    self.xy,
                    self.wh,
                    self.current,
                    self.sid,
                    self.prefs["mode"],
                    str(self.usage),
                    tuple(advisors(self.main)),
                )
                if status != self.mark:
                    write(
                        ALIVE,
                        dict(
                            pid=os.getpid(),
                            host=self.host,
                            shown=self.displayed,
                            xy=self.xy,
                            size=self.wh,
                            main=self.current,
                            sid=self.sid,
                            mode=self.prefs["mode"],
                            advisors=advisors(self.main),
                        ),
                    )
                    self.mark = status
        except Exception as err:
            (TMP / "problem.txt").write_text(
                type(err).__name__ + " " + str(err)[:150], encoding="utf8"
            )
        self.r.after(180, self.tick)


if __name__ == "__main__":
    if "--test" in sys.argv:
        b = Bar(True)
        assert len(b.box.winfo_children()) >= 2
        print(b.current, b.wh, advisors(b.main), appwindows())
        b.r.destroy()
    else:
        if "--auto" not in sys.argv:
            write(OPTS, dict(read(OPTS), enabled=True, fold=False))
        lock = mutex(None, False, "Local\\RoundtableCommunity_v1")
        if not lock or C.get_last_error() == 183:
            sys.exit(0)
        if not read(OPTS).get("enabled", True):
            sys.exit(0)
        try:
            Bar().r.mainloop()
        finally:
            close(lock)
