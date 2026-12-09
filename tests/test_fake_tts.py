"""The fake table of the tests (tests/fake_tts.py) must survive a reply it cannot deliver: when its thread died, every later
message went unanswered and the test hung for good (08-09/12, WinError 10048 with the suite in parallel shards)."""
from __future__ import annotations

import json
import socket
import time

from tests.fake_tts import FakeTTS


def free_closed_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def send(port: int, payload: dict) -> None:
    with socket.create_connection(("127.0.0.1", port), timeout=2) as s:
        s.sendall(json.dumps(payload).encode("utf-8"))


def wait_for(cond, timeout=5.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_an_undeliverable_reply_does_not_kill_the_server_thread():
    fake = FakeTTS(reply_port=free_closed_port(), return_value={"ok": True})      # nobody listens there: the reply is refused
    try:
        send(fake.port, {"messageID": 3, "script": "local __rid = 1"})
        assert wait_for(lambda: len(fake.push_errors) == 1)
        send(fake.port, {"messageID": 3, "script": "local __rid = 2"})
        assert wait_for(lambda: len(fake.received) == 2 and len(fake.push_errors) == 2)
        assert fake._t.is_alive()
    finally:
        fake.close()
