"""A build finished alert on your phone: a long build (or the pre-build) that finishes or stops says so there.

It goes through ntfy (https://ntfy.sh, or a server of your own): install its app on the phone, subscribe to a topic
of your own (a long, unguessable name: anyone who knows it can read what is sent to it), and give CXscale the
topic's address, like ``https://ntfy.sh/cxscale-7f3k9q2m``. Nothing is sent until you do, and then only the build's
name and how it ended. ``phone_alert_minutes`` keeps short builds quiet.
"""

from __future__ import annotations

import logging
import threading
import urllib.error
import urllib.request
from urllib.parse import urlparse

from cxscale.core import settings as settings_mod

log = logging.getLogger(__name__)

TIMEOUT_S = 10


def check_url(url: str) -> str:
    """The address as given, stripped, if it can be one: http(s), a host and a topic. Raises ValueError."""
    url = (url or "").strip()
    u = urlparse(url)
    if u.scheme not in ("https", "http") or not u.netloc or u.path.strip("/") == "":
        raise ValueError("the alert address is an ntfy topic's, like https://ntfy.sh/your-own-topic")
    return url


def send(url: str, title: str, text: str, tags: str = "") -> None:
    """Post one alert to ``url`` (an ntfy topic), now. Raises OSError when it can't be sent."""
    req = urllib.request.Request(check_url(url), data=text.encode("utf-8"), method="POST",
                                 headers={"Title": title.encode("ascii", "replace").decode(), "Tags": tags,
                                          "User-Agent": "CXscale"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:      # noqa: S310 - the user's own address
        r.read()


def build_ended(what: str, ok: bool, seconds: float, why: str = "", wait: bool = False) -> bool:
    """Say on the phone that ``what`` finished (``ok``) or stopped (with ``why``), when an address is set and it
    ran at least ``phone_alert_minutes``. Sent in the background (``wait``: here, for a command that is about to
    end). Returns whether one was sent off."""
    st = settings_mod.load()
    if not st.phone_alert_url or seconds < 60 * st.phone_alert_minutes:
        return False
    took = f"{seconds / 3600:.1f} h" if seconds >= 3600 else f"{round(seconds / 60)} min"
    text = (f"{what} is built ({took})." if ok else f"{what} stopped after {took}" + (f": {why}" if why else "."))

    def go() -> None:
        try:
            send(st.phone_alert_url, "CXscale", text, "white_check_mark" if ok else "warning")
        except (OSError, ValueError) as e:
            log.warning("the phone alert could not be sent: %s", e)

    if wait:
        go()
    else:
        threading.Thread(target=go, daemon=True).start()
    return True
