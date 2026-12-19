"""Email goals: compose in Gmail through a prefilled URL, then let freefall click Send.

freefall filling Gmail from screenshots put a whole poem into the Subject line,
dropped its line breaks and left the mail as a draft. Gmail's compose URL takes the
recipient, subject and body directly (line breaks included), so the only screen
action left is pressing Send.

Gemini writes the subject and body. Recipients must appear verbatim in the user's
goal: a model never chooses who receives mail.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import quote, urlencode

import httpx

from services import credentials

MODEL = os.getenv("TASKEY_EMAIL_MODEL", "gemini-3.5-flash-lite")
ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
MAIL_WORD = re.compile(r"\b(g?mail|e-?mail)\b", re.I)
BROWSERS = {"brave": "brave.exe", "chrome": "chrome.exe", "edge": "msedge.exe"}

SEND_PROMPT = ("A Gmail compose window is open in the browser with the recipient, subject and message "
               "already filled in. Do not type or change anything in it. Click the blue Send button, or "
               "press ctrl+enter while the compose window has focus. Then confirm the email was sent.")

PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "to": {"type": "array", "items": {"type": "string"},
               "description": "Recipient addresses exactly as written in the request"},
        "subject": {"type": "string"},
        "body": {"type": "string", "description": "The full message body, with line breaks"},
        "browser": {"type": "string", "enum": ["brave", "chrome", "edge", "default"]},
        "send": {"type": "boolean", "description": "true if the request says to send it"},
        "send_again_after_minutes": {
            "type": "array", "items": {"type": "number"},
            "description": "Delays in minutes for any requests to send the same email again later, "
                           "only if explicitly requested. A reminder is not a send. Empty if none."},
    },
    "required": ["to", "subject", "body", "browser", "send", "send_again_after_minutes"],
}

INSTRUCTIONS = ("Turn the user's request into one email. Write the subject and body the request asks for "
                "(for example, an actual poem when it asks for one). Put each line of a poem on its own line. "
                "Copy recipient addresses exactly; never add one that is not in the request.")


@dataclass
class EmailPlan:
    to: list[str]
    subject: str
    body: str
    browser: str = "default"
    send: bool = False
    send_again_after_minutes: list[float] = field(default_factory=list)

    def summary(self) -> str:
        return f"{', '.join(self.to)}: \"{self.subject}\""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def looks_like_email(goal: str) -> bool:
    outgoing = re.search(r"\b(send|resend|draft|write|compose|forward|reply)\b", goal, re.I)
    return bool((MAIL_WORD.search(goal) and (ADDRESS.search(goal) or outgoing))
                or (ADDRESS.search(goal) and re.search(r"\b(send|resend|forward)\b", goal, re.I)))


def plan(goal: str) -> EmailPlan | None:
    """Ask Gemini for the email. None when the request names no usable recipient."""
    response = httpx.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
        headers={"x-goog-api-key": credentials.get("GEMINI_API_KEY")},
        json={"systemInstruction": {"parts": [{"text": INSTRUCTIONS}]},
              "contents": [{"role": "user", "parts": [{"text": goal}]}],
              "generationConfig": {"responseMimeType": "application/json", "responseSchema": PLAN_SCHEMA,
                                   "temperature": 0.7}},
        timeout=60,
    )
    response.raise_for_status()
    # A blocked or empty Gemini reply has no candidates/content; treat any
    # unreadable reply as "no plan" instead of crashing the goal thread.
    try:
        payload = response.json()
        text = payload["candidates"][0]["content"]["parts"][0]["text"]
        data = json.loads(text)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        return None
    if not isinstance(data, dict):
        return None
    return validate(goal, data)


def validate(goal: str, data: dict[str, Any]) -> EmailPlan | None:
    if not isinstance(data, dict) or not isinstance(data.get("to"), list):
        return None
    written = {a.casefold(): a for a in ADDRESS.findall(goal)}
    to = list(dict.fromkeys(written[a.strip().casefold()] for a in data["to"]
                            if isinstance(a, str) and a.strip().casefold() in written))
    body, subject = data.get("body"), data.get("subject", "")
    if (not to or not isinstance(body, str) or not body.strip() or len(body) > 8000
            or not isinstance(subject, str) or "\x00" in body):
        return None
    subject = " ".join(subject.split())[:200] or "(no subject)"
    text = ADDRESS.sub(" ", goal.casefold()).replace("’", "'")
    negative = re.search(r"\b(?:don'?t|do not|never|without|no|not)\s+(?:\w+\s+){0,2}(?:re)?send(?:ing)?\b", text)
    request = re.split(r"\b(?:remind(?:er)?s?|reminder)\b", text, 1)[0]
    send = (data.get("send") is True and not negative and
            bool(re.search(r"\b(?:send|resend|forward)\b", request)))
    delays = []
    if send and not re.search(r"\bremind(?:er)?s?\b", text):
        repeat = re.search(r"\b(?:resend|send\b.{0,80}?\bagain|send\b.{0,40}?\bonce more)\b", text)
        proposed = data.get("send_again_after_minutes")
        if repeat and isinstance(proposed, list):
            for value, unit in re.findall(r"\b(\d{1,4}(?:\.\d{1,2})?)\s*(min(?:ute)?s?|hours?|hrs?)\b",
                                          text[repeat.start():]):
                minutes = float(value) * (60 if unit.startswith("h") else 1)
                if (0 < minutes <= 1440 and minutes not in delays
                        and any(type(m) in (int, float) and m == minutes for m in proposed)):
                    delays.append(minutes)
    browser = data.get("browser")
    return EmailPlan(to=to, subject=subject, body=body.strip(),
                     browser=browser if isinstance(browser, str) and browser in BROWSERS else "default",
                     send=send, send_again_after_minutes=delays[:3])


def compose_url(p: EmailPlan) -> str:
    query = urlencode({"view": "cm", "fs": "1", "to": ",".join(p.to), "su": p.subject, "body": p.body},
                      quote_via=quote)
    return "https://mail.google.com/mail/?" + query


def browser_exe(name: str) -> str | None:
    """A browser's path from Windows' App Paths registration."""
    exe = BROWSERS.get(name)
    if not exe:
        return None
    try:
        import winreg
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as key:
                    path = winreg.QueryValue(key, None)
                    if path and os.path.exists(path.strip('"')):
                        return path.strip('"')
            except OSError:
                continue
    except ImportError:
        pass
    return None


def open_compose(p: EmailPlan) -> None:
    url = compose_url(p)
    exe = browser_exe(p.browser)
    if exe:
        subprocess.Popen([exe, url], env=credentials.child_env(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        os.startfile(url)  # the default browser
