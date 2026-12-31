"""User-owned settings. Credentials are never stored here."""

import contextlib
import json
import os
import re
import sqlite3
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOME = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
DATA = Path(os.environ.get("ROUNDTABLE_HOME") or HOME / "roundtable")
SETTINGS = DATA / "config.json"
CFG = HOME / "config.toml"
KEYS = ("GPT", "CLAUDE", "GEMINI")
PROFILE_DIR = DATA / "chats"
MODES = {"manual": "On demand", "quick": "Quick", "full": "Deep"}


def raw():
    return json.loads(
        (SETTINGS if SETTINGS.exists() else ROOT / "config.example.json").read_text(
            encoding="utf-8-sig"
        )
    )


def catalog():
    items = raw()["catalog"]
    for k in KEYS:
        if (
            not isinstance(items[k], list)
            or not items[k]
            or not all(
                isinstance(m, str)
                and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}", m)
                for m in items[k]
            )
        ):
            raise ValueError("Invalid model catalog")
    if len(set(m for k in KEYS for m in items[k])) != sum(len(items[k]) for k in KEYS):
        raise ValueError("Model names must be unique")
    return items


def family(model):
    for k, items in catalog().items():
        if model in items or model.lower().startswith(k.lower() + "-"):
            return k
    return None


def main_model():
    try:
        match = re.search(
            r'(?m)^model\s*=\s*"([^"]+)"', CFG.read_text(encoding="utf-8-sig")
        )
        return match[1] if match else ""
    except OSError:
        return ""


def load():
    d = raw()
    opts = catalog()
    if (
        any(d[k] not in opts[k] for k in KEYS)
        or d["mode"] not in MODES
        or d["history"] not in (0, 1, 2, 4)
        or d["collab_reasoning"] not in ("high", "default")
    ):
        raise ValueError("Invalid Roundtable configuration")
    return d


def atomic(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=str(path.parent), delete=False) as f:
        f.write(data)
        tmp = f.name
    os.replace(tmp, str(path))


def save(d):
    opts = catalog()
    if any(d[k] not in opts[k] for k in KEYS):
        raise ValueError("Unknown model")
    atomic(SETTINGS, json.dumps({**load(), **d}, indent=2).encode())


def valid(sid):
    return isinstance(sid, str) and bool(
        re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", sid)
    )


def location(sid):
    if not valid(sid):
        raise ValueError("Unrecognized session ID")
    return PROFILE_DIR / (sid + ".json")


def profile(sid):
    if not valid(sid):
        return {}
    try:
        return json.loads(location(sid).read_text(encoding="utf8"))
    except FileNotFoundError:
        return {}


def settings(sid):
    d = load()
    saved = profile(sid)
    for k in KEYS:
        if k in saved and saved[k] in d["catalog"][k]:
            d[k] = saved[k]
    if saved.get("mode") in MODES:
        d["mode"] = saved["mode"]
    if saved.get("history") in (0, 1, 2, 4):
        d["history"] = saved["history"]
    return d


def change_for(sid, key, value):
    p = location(sid)
    d = profile(sid)
    if key == "reset":
        d = {}
    elif key == "mode" and value in MODES:
        d[key] = value
    elif key == "history" and value in (0, 1, 2, 4):
        d[key] = value
    elif key in KEYS and value in catalog()[key]:
        d[key] = value
    else:
        raise ValueError("Invalid choice")
    atomic(p, json.dumps(d, indent=2).encode())


def threads(sid=None):
    """Optional, read-only title lookup. Codex's local schema can change."""
    try:
        uri = (HOME / "state_5.sqlite").resolve().as_uri() + "?mode=ro"
        with contextlib.closing(sqlite3.connect(uri, uri=True, timeout=0.15)) as db:
            sql = "SELECT id,substr(coalesce(nullif(name,''),title,''),1,64),model FROM threads WHERE archived=0 AND thread_source='user'"
            rows = (
                db.execute(sql + " AND id=?", (sid,))
                if sid
                else db.execute(sql + " ORDER BY updated_at DESC LIMIT 18")
            )
            return {
                i: (
                    " ".join(re.sub(r"sk-[\w-]{7,}", "***", t).split()) or "Untitled",
                    m,
                )
                for i, t, m in rows
                if valid(i)
            }
    except (OSError, sqlite3.Error):
        return {}


def initial(sid):
    row = threads(sid).get(sid) if valid(sid) else None
    return row or ("Chat " + sid[-6:] if valid(sid) else "No session", None)


def panel():
    import tkinter as tk
    from tkinter import messagebox, ttk

    d = load()
    opts = catalog()
    r = tk.Tk()
    r.title("Roundtable | Defaults")
    r.configure(bg="#f3f6fa")
    r.option_add("*Font", ("Segoe UI", 10))
    f = tk.Frame(r, bg="white", padx=26, pady=20)
    f.pack(padx=14, pady=14)

    def combo(row, title, values, value):
        tk.Label(f, text=title, bg="white", fg="#213348").grid(
            row=row, column=0, sticky="w", pady=9, padx=(0, 20)
        )
        v = ttk.Combobox(f, state="readonly", width=34, values=values)
        v.set(value)
        v.grid(row=row, column=1, sticky="ew")
        return v

    tk.Label(
        f, text="Roundtable defaults", bg="white", fg="#23415c", font=("Segoe UI", 17)
    ).grid(row=0, column=0, columnspan=2, sticky="w")
    tk.Label(
        f,
        text="Per-chat choices take priority over these defaults.",
        bg="white",
        fg="#23415c",
    ).grid(row=1, column=0, columnspan=2, sticky="w", pady=4)
    gpt = combo(2, "GPT advisor", opts["GPT"], d["GPT"])
    claude = combo(3, "Claude advisor", opts["CLAUDE"], d["CLAUDE"])
    gemini = combo(4, "Gemini advisor", opts["GEMINI"], d["GEMINI"])
    modes = {
        "manual": "On demand",
        "quick": "Quick | 2 requests",
        "full": "Deep | Up to 6 requests",
    }
    mode = combo(5, "Mode", list(modes.values()), modes[d["mode"]])
    hist = combo(6, "Recent pairs", ["0", "1", "2", "4"], str(d["history"]))
    effort = combo(7, "Advisor effort", ["high", "default"], d["collab_reasoning"])
    tk.Label(
        f,
        text="History sharing is optional. High effort can increase cost.",
        bg="white",
        fg="#51687c",
    ).grid(row=8, column=0, columnspan=2, sticky="w", pady=6)

    def apply():
        try:
            save(
                {
                    "GPT": gpt.get(),
                    "CLAUDE": claude.get(),
                    "GEMINI": gemini.get(),
                    "mode": next(k for k, v in modes.items() if v == mode.get()),
                    "history": int(hist.get()),
                    "collab_reasoning": effort.get(),
                }
            )
            messagebox.showinfo("Saved", "Defaults saved.")
            r.destroy()
        except Exception as e:
            messagebox.showerror("Save failed", str(e))

    tk.Button(
        f,
        text="Save settings",
        command=apply,
        bg="#105e67",
        fg="white",
        relief="flat",
        pady=8,
    ).grid(row=9, column=0, columnspan=2, sticky="ew", pady=(14, 0))
    if "--test" in __import__("sys").argv:
        r.after(100, r.destroy)
    r.mainloop()


if __name__ == "__main__":
    panel()
