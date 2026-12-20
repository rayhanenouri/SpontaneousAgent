"""In-memory stand-in for the Gmail API client (googleapiclient `service` object).

It implements only the call chains the scripts use, e.g.
``service.users().drafts().create(userId="me", body=...).execute()``,
and records every write so tests can assert that nothing was created or sent.
"""

from __future__ import annotations

import base64
import itertools
import re
from dataclasses import dataclass, field
from email import message_from_bytes
from email.message import Message

import httplib2
from googleapiclient.errors import HttpError


class _Call:
    def __init__(self, fn):
        self._fn = fn

    def execute(self):
        return self._fn()


def make_message(
    mid: str,
    thread_id: str,
    sender: str,
    to: str,
    subject: str,
    text: str,
    *,
    labels: tuple[str, ...] = (),
    ts: int = 1_765_000_000_000,
) -> dict:
    """A Gmail API message resource (format=full) with a text/plain body."""
    return {
        "id": mid,
        "threadId": thread_id,
        "labelIds": list(labels),
        "internalDate": str(ts),
        "payload": {
            "mimeType": "text/plain",
            "headers": [
                {"name": "From", "value": sender},
                {"name": "To", "value": to},
                {"name": "Subject", "value": subject},
            ],
            "body": {"data": base64.urlsafe_b64encode(text.encode()).decode()},
        },
    }


def not_found() -> HttpError:
    return HttpError(httplib2.Response({"status": 404}), b"Requested entity was not found.")


@dataclass
class FakeGmail:
    inbox: dict[str, dict] = field(default_factory=dict)  # message id -> message
    saved_drafts: dict[str, dict] = field(default_factory=dict)  # draft id -> draft
    send_as: list[dict] = field(default_factory=lambda: [{"isDefault": True, "signature": "<b>Jane Doe</b>"}])
    created: list[dict] = field(default_factory=list)  # bodies passed to drafts.create
    sent: list[dict] = field(default_factory=list)  # bodies passed to drafts.send
    queries: list[str] = field(default_factory=list)  # q= of messages.list
    _ids: itertools.count = field(default_factory=lambda: itertools.count(1))

    # --- fixtures helpers ---------------------------------------------------
    def add_message(self, *args, **kwargs) -> dict:
        msg = make_message(*args, **kwargs)
        self.inbox[msg["id"]] = msg
        return msg

    def add_draft(self, draft_id: str, to: str, subject: str, cc: str = "", bcc: str = "") -> None:
        msg = make_message(f"m-{draft_id}", f"t-{draft_id}", "me@example.com", to, subject, "body")
        for name, value in (("Cc", cc), ("Bcc", bcc)):
            if value:
                msg["payload"]["headers"].append({"name": name, "value": value})
        self.saved_drafts[draft_id] = {"id": draft_id, "message": msg}

    # --- API surface --------------------------------------------------------
    def users(self):
        return self

    def settings(self):
        return self

    def sendAs(self):  # noqa: N802 (Gmail API name)
        return _SendAs(self)

    def messages(self):
        return _Messages(self)

    def threads(self):
        return _Threads(self)

    def drafts(self):
        return _Drafts(self)

    # --- inspection ---------------------------------------------------------
    def created_mime(self, index: int = 0) -> Message:
        raw = self.created[index]["message"]["raw"]
        return message_from_bytes(base64.urlsafe_b64decode(raw))


def _header(msg: dict, name: str) -> str:
    for h in msg["payload"]["headers"]:
        if h["name"].lower() == name.lower():
            return h["value"]
    return ""


class _SendAs:
    def __init__(self, gmail: FakeGmail):
        self.g = gmail

    def list(self, userId):  # noqa: N803
        return _Call(lambda: {"sendAs": self.g.send_as})


class _Messages:
    """Understands the two query shapes check_history.py sends."""

    def __init__(self, gmail: FakeGmail):
        self.g = gmail

    def _search(self, q: str) -> list[str]:
        self.g.queries.append(q)
        msgs = self.g.inbox.values()
        if q.startswith("in:sent to:"):
            to = q.removeprefix("in:sent to:").lower()
            return [m["id"] for m in msgs if "SENT" in m["labelIds"] and to in _header(m, "To").lower()]
        if "-in:sent" in q:
            terms = re.findall(r"from:(\S+?)(?=\s|\)|$)", q)
            return [
                m["id"]
                for m in msgs
                if "SENT" not in m["labelIds"] and any(t.lower() in _header(m, "From").lower() for t in terms)
            ]
        raise AssertionError(f"unexpected Gmail query: {q}")

    def list(self, userId, q, pageToken=None):  # noqa: N803
        return _Call(lambda: {"messages": [{"id": i} for i in self._search(q)]})

    def get(self, userId, id, format="full"):  # noqa: A002, N803
        return _Call(lambda: self.g.inbox[id])


class _Threads:
    def __init__(self, gmail: FakeGmail):
        self.g = gmail

    def get(self, userId, id, format="full"):  # noqa: A002, N803
        return _Call(lambda: {"messages": [m for m in self.g.inbox.values() if m["threadId"] == id]})


class _Drafts:
    def __init__(self, gmail: FakeGmail):
        self.g = gmail

    def create(self, userId, body):  # noqa: N803
        def run():
            self.g.created.append(body)
            n = next(self.g._ids)
            return {"id": f"draft-{n}", "message": {"id": f"msg-{n}", "threadId": f"thread-{n}"}}

        return _Call(run)

    def get(self, userId, id, format="full"):  # noqa: A002, N803
        def run():
            if id not in self.g.saved_drafts:
                raise not_found()
            return self.g.saved_drafts[id]

        return _Call(run)

    def list(self, userId, q="", pageToken=None):  # noqa: N803
        return _Call(lambda: {"drafts": [{"id": d} for d in self.g.saved_drafts]})

    def send(self, userId, body):  # noqa: N803
        def run():
            self.g.sent.append(body)
            return {"id": "sent-1", "threadId": "thread-sent-1"}

        return _Call(run)
