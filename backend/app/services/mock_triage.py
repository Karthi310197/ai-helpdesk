"""Keyword-based triage baseline. Needs no model, no memory and no network."""

import re

CATEGORY_KEYWORDS = {
    "network": [
        "wifi",
        "wi-fi",
        "vpn",
        "internet",
        "network",
        "dns",
        "shared drive",
        "mapped drive",
        "connect",
        "disconnect",
        "connection",
        "ethernet",
        "router",
    ],
    "account": [
        "password",
        "locked",
        "lockout",
        "login",
        "log in",
        "sign in",
        "mfa",
        "2fa",
        "authenticator",
        "permission",
        "access to",
        "admin rights",
        "account",
        "compromised",
    ],
    "hardware": [
        "laptop",
        "monitor",
        "printer",
        "keyboard",
        "mouse",
        "screen",
        "battery",
        "docking",
        "server",
        "hardware",
        "turn on",
        "headset",
    ],
    "software": [
        "install",
        "crash",
        "license",
        "update",
        "excel",
        "word",
        "teams",
        "zoom",
        "application",
        "software",
        "freeze",
    ],
    "email": ["outlook", "email", "e-mail", "mailbox", "calendar", "invite", "inbox"],
}

URGENT = [
    "everyone",
    "all users",
    "whole floor",
    "entire",
    "outage",
    "many people",
    "multiple people",
    "compromised",
    "someone has",
    "ransomware",
    "data loss",
    "company-wide",
    "nobody can",
    "no one can",
]
HIGH = [
    "cannot work",
    "can't work",
    "unable to work",
    "blocked",
    "deadline",
    "client",
    "meeting",
    "presentation",
    "completely dead",
    "won't turn on",
    "will not turn on",
    "locked out",
    "today",
    "in an hour",
]
LOW = [
    "no rush",
    "when convenient",
    "not urgent",
    "whenever",
    "question",
    "where can",
    "how do i",
    "request",
    "thanks",
    "thank you",
    "cosmetic",
    "would like",
]


def _hits(text: str, keywords: list[str]) -> int:
    # Match at the start of a word, so "connect" also matches "connection"
    return sum(1 for k in keywords if re.search(r"\b" + re.escape(k), text))


def mock_triage(title: str, description: str) -> dict:
    title_l, desc_l = title.lower(), description.lower()
    full = f"{title_l} {desc_l}"

    # Title matches count double
    scores = {
        category: 2 * _hits(title_l, words) + _hits(desc_l, words)
        for category, words in CATEGORY_KEYWORDS.items()
    }
    ranked = sorted(scores.values(), reverse=True)
    top, second = ranked[0], ranked[1]

    if top == 0:
        category, confidence = "other", 0.3
    else:
        category = max(scores, key=scores.get)
        margin = top - second
        confidence = 0.85 if margin >= 2 else 0.65 if margin >= 1 else 0.4

    if _hits(full, URGENT):
        priority = "urgent"
    elif _hits(full, LOW) and not _hits(full, HIGH):
        priority = "low"
    elif _hits(full, HIGH):
        priority = "high"
    else:
        priority = "medium"

    first_sentence = re.split(r"(?<=[.!?])\s", description.strip())[0]
    summary = (first_sentence or title.strip())[:200]

    return {
        "category": category,
        "priority": priority,
        "summary": summary,
        "confidence": confidence,
    }
