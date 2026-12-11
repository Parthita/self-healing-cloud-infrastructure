"""Google Chat alerts and recovery reports through a space's incoming webhook.

Notifications never delay or block recovery: they are sent in the background and
a failure is only recorded.
"""
from __future__ import annotations

import html
import re
import threading
import time
from datetime import UTC, datetime
from urllib.parse import quote

import requests

from .audit import record
from .config import AUDIT_PATH, GCHAT_WEBHOOK_URL

PREFIX = "https://chat.googleapis.com/"
REPEAT_SECONDS = 300
ACTIONS = {"restart": "Restart application", "scale": "Scale out", "rollback": "Roll back release", "none": "No action"}
RED, AMBER, YELLOW, GREEN, GREY = "#b3261e", "#b45f06", "#8a6d00", "#0b7a45", "#5f6368"
_sent: dict = {}


def _clean(value, limit: int = 300) -> str:
    # Cards read HTML, so log and model text is escaped to stay plain text.
    return html.escape(" ".join(str(value).split())[:limit], quote=False)


def _clock(moment: datetime | None = None) -> str:
    return (moment or datetime.now(UTC)).astimezone().strftime("%d %b %Y, %H:%M:%S")


def _evidence_line(line: str) -> str:
    """Drop the container timestamp and tidy the log level."""
    line = re.sub(r"^\d{4}-\d\d-\d\dT[\d:.]+Z\s+", "", str(line))
    return "• " + _clean(re.sub(r"^(ERROR|WARNING|INFO):\s+", r"\1: ", line), 160)


def _strong(value: str, colour: str) -> str:
    return f'<font color="{colour}"><b>{value}</b></font>'


def _fact(label: str, value: str) -> dict:
    return {"decoratedText": {"topLabel": label, "text": value, "wrapText": True}}


def _section(heading: str, widgets: list[dict]) -> dict:
    return {"header": f"<b>{heading}</b>", "widgets": widgets}


def _paragraph(text: str) -> dict:
    return {"textParagraph": {"text": text}}


def card(title: str, summary: str, sections: list[dict]) -> dict:
    """A message with a heading; ``summary`` is what a phone notification shows."""
    return {
        "fallbackText": f"{title}: {summary}",
        "cardsV2": [{"cardId": "selfheal", "card": {
            "header": {"title": title, "subtitle": f"demo-app  |  {_clock()}"},
            "sections": sections,
        }}],
    }


def post(message: dict, thread: str) -> bool:
    """Send one message. Returns False when notifications are off or the send fails."""
    if not GCHAT_WEBHOOK_URL.startswith(PREFIX):
        return False
    url = f"{GCHAT_WEBHOOK_URL}&messageReplyOption=REPLY_MESSAGE_FALLBACK_TO_NEW_THREAD"
    thread_key = {"threadKey": quote(thread)}
    try:
        response = requests.post(url, json={**message, "thread": thread_key}, timeout=10)
        if response.status_code == 400 and "cardsV2" in message:
            # An alert matters more than its layout: retry as plain text.
            record("notification_failed", {"error": "card rejected; sent as text"}, AUDIT_PATH)
            response = requests.post(url, json={"text": message["fallbackText"], "thread": thread_key}, timeout=10)
        response.raise_for_status()
    except requests.RequestException as exc:
        # The webhook URL is a secret, so only the kind of failure is recorded.
        status = getattr(getattr(exc, "response", None), "status_code", None)
        record("notification_failed", {"error": f"{type(exc).__name__} {status or ''}".strip()}, AUDIT_PATH)
        return False
    return True


def _background(message: dict, thread: str) -> None:
    if GCHAT_WEBHOOK_URL:
        threading.Thread(target=post, args=(message, thread)).start()


def _repeated(key: tuple) -> bool:
    """One incident spans many monitor cycles; do not post it every five seconds."""
    now = time.monotonic()
    if key in _sent and now - _sent[key] < REPEAT_SECONDS:
        return True
    _sent[key] = now
    return False


def detected(incident: dict, proposal=None, decision=None) -> None:
    """Announce a fault, or an early warning when no action is proposed."""
    if decision is not None and "Cooldown" in decision.reason:
        return
    action = proposal.action if proposal else None
    approval = bool(decision and decision.requires_approval)
    runs = bool(decision and decision.allowed)
    if not runs and _repeated(("detected", action, approval)):
        return
    if approval:
        title, colour = "🟠 Approval required", AMBER
    elif action == "none":
        title, colour = "🟡 Early warning", YELLOW
    else:
        title, colour = "🔴 Fault detected", RED
    signals = [_paragraph("• " + _clean(reason)) for reason in incident.get("anomaly_reasons", [])]
    sections = []
    summary = "; ".join(incident.get("anomaly_reasons", []))
    if proposal:
        summary = proposal.cause
        sections.append(_section("Root cause", [_paragraph(_strong(_clean(proposal.cause), colour))]))
        facts = [_fact("Proposed action", f"<b>{ACTIONS[proposal.action]}</b>"),
                 _fact("Confidence", f"<b>{proposal.confidence:.0%}</b>")]
        if decision:
            facts.append(_fact("Policy decision", _strong(_clean(decision.reason), GREEN if runs else colour)))
        sections.append(_section("Response", facts))
    if signals:
        sections.append(_section("What was observed", signals))
    if approval:
        sections.append(_section("Next step", [_paragraph(_strong("Open the console to approve this action.", AMBER))]))
    _background(card(title, _clean(summary, 150), sections), incident["incident_id"])


def report(incident_id: str, proposal, execution: dict, verification: dict, detected_at: str | None = None) -> None:
    """Close the thread with what was done and whether it worked."""
    verified = verification.get("verified")
    if execution.get("dry_run"):
        title, colour, outcome = "⚪ Recovery simulated", GREY, "Dry run: nothing was changed"
    else:
        title, colour, outcome = (("✅ Service recovered", GREEN, "Verified healthy") if verified
                                  else ("❌ Recovery not verified", RED, "Attention required"))
        _sent.clear()  # The next fault is a new one.
    facts = [_fact("Outcome", _strong(outcome, colour)),
             _fact("Action taken", f"<b>{ACTIONS[proposal.action]}</b>")]
    if detected_at:
        seconds = (datetime.now(UTC) - datetime.fromisoformat(detected_at)).total_seconds()
        facts.append(_fact("Time from detection to result", _strong(f"{seconds:.0f} seconds", colour)))
    if verification.get("http_5xx_per_second") is not None:
        facts.append(_fact("Error rate after action", f"<b>{verification['http_5xx_per_second']:.2f}</b> per second"))
    sections = [
        _section("Result", facts),
        _section("Root cause", [_paragraph(_clean(proposal.cause))]),
        _section("Evidence", [_paragraph(_evidence_line(line)) for line in proposal.evidence[:3]]),
    ]
    _background(card(title, f"{ACTIONS[proposal.action]} - {outcome}", sections), incident_id)


def suggestion(incident_id: str, fix: dict) -> None:
    """A proposed code change, in the same thread as the incident."""
    sections = [
        _section("Likely problem", [_paragraph(_strong(_clean(fix["problem"]), AMBER))]),
        _section("Explanation", [_paragraph(_clean(fix["explanation"], 600))]),
    ]
    changed = [line for line in (fix.get("diff") or "").splitlines()
               if line[:1] in "+-" and not line.startswith(("+++", "---"))]
    if changed:
        sections.append(_section("Suggested change", [_paragraph(_clean(line, 160)) for line in changed[:8]]))
    sections.append(_section("Status", [_paragraph(f"<b>Unverified.</b> {_clean(fix['check'])}")]))
    _background(card("🛠️ Suggested code fix", _clean(fix["problem"], 150), sections), incident_id)


if __name__ == "__main__":
    sample = card("🔵 Notification test", "Notifications are working",
                  [_section("Status", [_paragraph(_strong("Notifications are working.", GREEN))])])
    ok = post(sample, "setup-test")
    print("sent" if ok else "not sent: check GCHAT_WEBHOOK_URL in .env, and data/audit.jsonl for the error")
