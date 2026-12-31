"""HTTPS clients for three different wire protocols. No SDK or shared credentials."""

import contextlib
import json
import os
import re
import sqlite3
import urllib.parse
import urllib.request

import picker

BASES = {
    "GPT": "https://api.openai.com/v1",
    "CLAUDE": "https://api.anthropic.com/v1",
    "GEMINI": "https://generativelanguage.googleapis.com/v1beta",
}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Unavailable(Exception):
    """Only fixed, public error messages may be exposed to the hook."""


def request_for(name, model, prompt, high=False, strict=False):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}", model):
        raise Unavailable("Invalid model ID")
    prefix = "ROUNDTABLE_" + name
    key = os.environ.get(prefix + "_KEY", "").strip()
    if not key:
        raise Unavailable("Missing " + prefix + "_KEY")
    base = os.environ.get(prefix + "_BASE", BASES[name]).rstrip("/")
    url = urllib.parse.urlsplit(base)
    if (
        url.scheme != "https"
        or not url.hostname
        or url.username
        or url.password
        or url.query
        or url.fragment
    ):
        raise Unavailable("Invalid HTTPS endpoint")
    headers = {"Content-Type": "application/json"}
    limit = 4096 if strict else 1400
    if name == "GPT":
        path = "/responses"
        headers["Authorization"] = "Bearer " + key
        body = dict(
            model=model,
            input=prompt,
            store=False,
            stream=False,
            max_output_tokens=limit,
        )
        if high and not model.startswith(("gpt-4.", "gpt-4o")):
            body.update(reasoning={"effort": "high"}, max_output_tokens=limit + 2048)
    elif name == "CLAUDE":
        path = "/messages"
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
        body = dict(
            model=model, messages=[dict(role="user", content=prompt)], max_tokens=limit
        )
        if high:
            body["max_tokens"] += 2048
            if model.startswith(("claude-sonnet-4-6", "claude-opus-4-6")):
                body.update(
                    thinking={"type": "adaptive"}, output_config={"effort": "high"}
                )
            else:
                body["thinking"] = {"type": "enabled", "budget_tokens": 2048}
    else:
        headers["x-goog-api-key"] = key
        path = "/models/" + model + ":generateContent"
        generation = {"maxOutputTokens": limit + 2048}
        if high:
            generation["thinkingConfig"] = (
                {"thinkingBudget": 2048}
                if model.startswith("gemini-2.5")
                else {"thinkingLevel": "HIGH"}
            )
        body = dict(
            contents=[dict(role="user", parts=[dict(text=prompt)])],
            generationConfig=generation,
        )
    return urllib.request.Request(base + path, json.dumps(body).encode(), headers)


def parse(name, data):
    if name == "GPT":
        if data.get("status") != "completed":
            raise Unavailable("Incomplete response")
        parts = [
            x
            for m in data["output"]
            if m.get("type") == "message"
            for x in m["content"]
            if x.get("type") == "output_text"
        ]
    elif name == "CLAUDE":
        if data.get("stop_reason") in ("max_tokens", "refusal", "tool_use"):
            raise Unavailable("Incomplete response")
        parts = [x for x in data["content"] if x.get("type") == "text"]
    else:
        candidate = data["candidates"][0]
        if candidate.get("finishReason") != "STOP":
            raise Unavailable("Incomplete response")
        parts = [x for x in candidate["content"]["parts"] if not x.get("thought")]
    text = "".join(x.get("text", "") for x in parts).strip()
    if not text:
        raise Unavailable("Empty response")
    return text


def usage(name, data):
    z = data.get("usageMetadata" if name == "GEMINI" else "usage") or {}
    if name == "GEMINI":
        n = z.get("promptTokenCount")
        if n is None or z.get("totalTokenCount") is None:
            return None
        return n, max(0, z["totalTokenCount"] - n)
    if "input_tokens" not in z or "output_tokens" not in z:
        return None
    return sum(
        z.get(k, 0)
        for k in (
            "input_tokens",
            "cache_creation_input_tokens",
            "cache_read_input_tokens",
        )
    ), z["output_tokens"]


def database():
    picker.DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(str(picker.DATA / "usage.sqlite"), timeout=3)
    db.execute(
        "CREATE TABLE IF NOT EXISTS calls (sid TEXT, family TEXT, model TEXT, incoming INTEGER, outgoing INTEGER)"
    )
    return db


def log_usage(sid, name, model, data):
    if not picker.valid(sid):
        return
    with contextlib.closing(database()) as db, db:
        db.execute(
            "INSERT INTO calls VALUES (?,?,?,?,?)",
            (sid, name, model, *(usage(name, data) or (None, None))),
        )


def totals(sid):
    if not picker.valid(sid):
        return {}
    with contextlib.closing(database()) as db:
        return {
            model: dict(
                calls=n, input_tokens=i or 0, output_tokens=o or 0, unknown=missing
            )
            for model, n, i, o, missing in db.execute(
                "SELECT model,count(*),sum(incoming),sum(outgoing),count(*)-count(incoming) FROM calls WHERE sid=? GROUP BY model",
                (sid,),
            )
        }


def clear(sid):
    with contextlib.closing(database()) as db, db:
        db.execute("DELETE FROM calls WHERE sid=?", (sid,))


def ask(name, model, prompt, high, strict, sid):
    req = request_for(name, model, prompt, high, strict)
    with urllib.request.build_opener(NoRedirect).open(req, timeout=35) as response:
        raw = json.load(response)
    try:
        log_usage(sid, name, model, raw)
    except (OSError, sqlite3.Error, TypeError, ValueError):
        pass
    reported = raw.get("model") or raw.get("modelVersion") or ""
    if strict and reported.split("/")[-1] != model:
        raise Unavailable("Model ID missing or different")
    return parse(name, raw)
