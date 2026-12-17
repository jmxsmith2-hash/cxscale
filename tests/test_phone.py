"""A long build that finishes or stops says so on the phone, through an ntfy topic of the user's own.

Nothing here reaches the internet: alerts go to a stand-in server on this machine, or to a recorder.
"""

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

from cxscale import cli
from cxscale.app.server import create_app
from cxscale.core import phone
from cxscale.core import settings as settings_mod

H = {"X-CXscale": "1"}


@pytest.fixture
def sent(monkeypatch):
    """Each alert ``phone.send`` is asked to send, instead of sending it."""
    got: list[tuple] = []
    monkeypatch.setattr(phone, "send", lambda url, title, text, tags="": got.append((url, title, text, tags)))
    return got


def with_url(url="https://ntfy.sh/cx-test-topic", minutes=5.0):
    st = settings_mod.load()
    st.phone_alert_url, st.phone_alert_minutes = url, minutes
    settings_mod.save(st)


@pytest.mark.parametrize("url", ["https://ntfy.sh/topic", "http://127.0.0.1:8080/mine", "  https://ntfy.sh/t  "])
def test_an_ntfy_topic_address_is_taken(url):
    assert phone.check_url(url) == url.strip()


@pytest.mark.parametrize("url", ["", "ntfy.sh/topic", "https://ntfy.sh", "https://ntfy.sh/", "ftp://x/y", "file:///c/x"])
def test_anything_else_is_not(url):
    with pytest.raises(ValueError, match="ntfy"):
        phone.check_url(url)


def test_an_alert_is_a_post_with_its_title_and_tags():
    got = []

    class Stub(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"])).decode()
            got.append((self.path, self.headers["Title"], self.headers["Tags"], body))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=server.handle_request, daemon=True).start()
    try:
        phone.send(f"http://127.0.0.1:{server.server_port}/cx", "CXscale", "Vader at 4x is built (2.5 h).", "tada")
    finally:
        server.server_close()
    assert got == [("/cx", "CXscale", "tada", "Vader at 4x is built (2.5 h).")]


def test_nothing_is_sent_without_an_address(sent):
    assert not phone.build_ended("Vader at 4x", True, 9 * 3600, wait=True)
    assert sent == []


def test_a_short_build_stays_quiet(sent):
    with_url(minutes=5)
    assert not phone.build_ended("Vader at 4x", True, 4 * 60, wait=True)
    assert sent == []


def test_a_long_build_says_how_it_ended_and_how_long_it_took(sent):
    with_url(minutes=5)
    assert phone.build_ended("Vader at 4x", True, 2.5 * 3600, wait=True)
    assert phone.build_ended("The pre-build", False, 12 * 60, "the disk is nearly full", wait=True)
    assert phone.build_ended("Vader at 2x", False, 6 * 60, wait=True)
    assert [s[2:] for s in sent] == [
        ("Vader at 4x is built (2.5 h).", "white_check_mark"),
        ("The pre-build stopped after 12 min: the disk is nearly full", "warning"),
        ("Vader at 2x stopped after 6 min.", "warning")]
    assert {s[0] for s in sent} == {"https://ntfy.sh/cx-test-topic"}


def test_an_alert_that_cannot_be_sent_does_not_stop_anything(monkeypatch, caplog):
    with_url(minutes=0)

    def down(*a, **k):
        raise OSError("no network")
    monkeypatch.setattr(phone, "send", down)
    assert phone.build_ended("Vader at 4x", True, 1, wait=True)
    assert "could not be sent" in caplog.text


def test_the_window_keeps_the_address_and_sends_a_test(sent):
    c = TestClient(create_app())
    r = c.put("/api/settings/phone", json={"url": "https://ntfy.sh/cx-abc", "minutes": 20, "test": True}, headers=H)
    assert r.status_code == 200
    assert r.json()["printer"]["phone_alert_url"] == "https://ntfy.sh/cx-abc"
    assert r.json()["printer"]["phone_alert_minutes"] == 20
    assert sent == [("https://ntfy.sh/cx-abc", "CXscale", "A test: build alerts will come here.", "bell")]
    st = settings_mod.load()
    assert (st.phone_alert_url, st.phone_alert_minutes) == ("https://ntfy.sh/cx-abc", 20)

    assert c.put("/api/settings/phone", json={"url": "not an address"}, headers=H).status_code == 400
    assert c.put("/api/settings/phone", json={"url": "https://ntfy.sh/x", "minutes": -1}, headers=H).status_code == 400
    r = c.put("/api/settings/phone", json={"url": ""}, headers=H)
    assert r.json()["printer"]["phone_alert_url"] == "" and settings_mod.load().phone_alert_minutes == 20
    assert len(sent) == 1


def test_the_window_says_when_the_test_could_not_be_sent(monkeypatch):
    def down(*a, **k):
        raise OSError("refused")
    monkeypatch.setattr(phone, "send", down)
    r = TestClient(create_app()).put("/api/settings/phone", json={"url": "https://ntfy.sh/cx", "test": True}, headers=H)
    assert r.status_code == 502 and "saved" in r.json()["detail"]
    assert settings_mod.load().phone_alert_url == "https://ntfy.sh/cx"


def run(*argv) -> int:
    with pytest.raises(SystemExit) as e:
        cli.main(list(argv))
    return e.value.code


def test_the_phone_command(sent, capsys):
    assert run("phone") == 0
    assert "no phone alert" in capsys.readouterr().out
    assert run("phone", "https://ntfy.sh/cx-cmd", "--minutes", "30", "--test") == 0
    out = capsys.readouterr().out
    assert "30 min or more" in out and "https://ntfy.sh/cx-cmd" in out and "a test was sent" in out
    assert sent[-1][0] == "https://ntfy.sh/cx-cmd"
    assert run("phone", "nope") == 2
    assert run("phone", "--minutes", "-1") == 2
    assert run("phone", "--off") == 0
    assert settings_mod.load().phone_alert_url == "" and settings_mod.load().phone_alert_minutes == 30
    capsys.readouterr()
    assert run("phone", "--test") == 2
    assert len(sent) == 1


def test_the_phone_settings_do_not_make_a_set_build_again():
    from cxscale.sets.run import NOT_BUILT_FROM
    assert {"phone_alert_url", "phone_alert_minutes"} <= set(NOT_BUILT_FROM)
