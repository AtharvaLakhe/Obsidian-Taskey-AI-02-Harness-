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
                           "including 'set a reminder to send it again in N minutes'. Empty if none."},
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
    send: bool = True
    send_again_after_minutes: list[float] = field(default_factory=list)

    def summary(self) -> str:
        return f"{', '.join(self.to)}: \"{self.subject}\""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def looks_like_email(goal: str) -> bool:
    return bool(ADDRESS.search(goal) and MAIL_WORD.search(goal))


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
    data = json.loads(response.json()["candidates"][0]["content"]["parts"][0]["text"])
    return validate(goal, data)


def validate(goal: str, data: dict[str, Any]) -> EmailPlan | None:
    written = {a.lower() for a in ADDRESS.findall(goal)}
    to = [a.strip() for a in data.get("to", []) if a.strip().lower() in written]
    subject = str(data.get("subject", "")).strip()[:200]
    body = str(data.get("body", "")).strip()
    if not to or not body:
        return None
    delays = [float(m) for m in data.get("send_again_after_minutes", [])
              if isinstance(m, (int, float)) and 0 < m <= 24 * 60][:3]
    browser = str(data.get("browser") or "")
    browser = browser if browser in BROWSERS else "default"
    return EmailPlan(to=to, subject=subject or "(no subject)", body=body, browser=browser,
                     send=bool(data.get("send", True)), send_again_after_minutes=delays)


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
