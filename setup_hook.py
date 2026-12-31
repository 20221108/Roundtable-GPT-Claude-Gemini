"""Install or remove one Codex hook while preserving unrelated entries."""

import argparse
import json
import os
import shlex
import shutil
import sys
import time
from pathlib import Path

import picker

TAG = "Roundtable (GPT-Claude-Gemini)"
HOOKS = picker.HOME / "hooks.json"


def command():
    parts = [
        sys.executable,
        "-I",
        "-B",
        str(Path(__file__).resolve().with_name("hook.py")),
    ]
    if os.name == "nt":
        parts = [s.replace("\\", "/") for s in parts]
        if any(any(c in s for c in '"%$&|;<>^()!') for s in parts):
            raise ValueError("Use a simple installation path")
        return " ".join('"' + s + '"' if " " in s else s for s in parts)
    return " ".join(shlex.quote(s) for s in parts)


def update(remove=False):
    if HOOKS.is_symlink():
        raise ValueError("Edit your linked hooks.json manually")
    old = HOOKS.read_bytes() if HOOKS.exists() else None
    doc = json.loads(old.decode("utf-8-sig")) if old else {}
    groups = doc.setdefault("hooks", {}).setdefault("UserPromptSubmit", [])
    entry = {
        "type": "command",
        "command": command(),
        "timeout": 95,
        "statusMessage": TAG,
    }
    found = False
    for group in list(groups):
        hooks = group["hooks"]
        for h in list(hooks):
            if h.get("statusMessage") == TAG:
                if h.get("command") != entry["command"]:
                    raise ValueError(
                        "Remove the previous Roundtable installation from its original directory first."
                    )
                if remove:
                    hooks.remove(h)
                else:
                    h.update(entry)
                found = True
                if not hooks:
                    groups.remove(group)
    if remove and not found:
        return False
    if not remove and not found:
        groups.append({"hooks": [entry]})
    new = (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode()
    if old == new:
        return False
    if old is not None:
        backup = HOOKS.with_name(
            "hooks.before-roundtable-" + str(time.time_ns()) + ".json"
        )
        shutil.copy2(HOOKS, backup)
        if HOOKS.read_bytes() != old:
            raise RuntimeError("hooks.json changed, retry")
    picker.atomic(HOOKS, new)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "install", "remove", "check"])
    action = parser.parse_args().action
    if action == "init":
        if not picker.SETTINGS.exists():
            picker.atomic(
                picker.SETTINGS, (picker.ROOT / "config.example.json").read_bytes()
            )
        print("Settings:", picker.SETTINGS)
    elif action == "check":
        cfg = picker.load()
        for name in picker.KEYS:
            present = bool(os.environ.get("ROUNDTABLE_" + name + "_KEY", "").strip())
            print(name, cfg[name], "key present" if present else "key missing")
        print("No API requests sent.")
    else:
        if action == "install":
            if not picker.SETTINGS.is_file():
                parser.error("Run init first")
            picker.load()
        print("Updated" if update(action == "remove") else "No change", HOOKS)
        if action == "install":
            print("Review and trust the Roundtable hook in Codex before use.")


if __name__ == "__main__":
    main()
