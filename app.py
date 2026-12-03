"""echo-lyrics: tells a browser what an Amazon Echo is playing.

Runs as an AWS Lambda behind a Function URL (stdlib only, no layers).
  GET /            -> the lyrics page
  GET /now?k=KEY   -> {"title", "artist", "position", "duration", "playing"}

Env vars:
  AMAZON_REFRESH_TOKEN  long-lived token from an Alexa device registration
  AMAZON_DOMAIN         e.g. amazon.com (the account's domain, not your country's)
  ACCESS_KEY            shared secret; the page must be opened with ?k=ACCESS_KEY
  ECHO_NAME             optional: device name to follow (default: first Echo that is playing)
"""
import hmac
import json
import os
import time
import urllib.parse
import urllib.request
from http.cookiejar import Cookie, CookieJar

DOMAIN = os.environ.get("AMAZON_DOMAIN", "amazon.com")
UA = "AppleWebKit PitanguiBridge/2.2.785556.0-[HARDWARE=iPhone19_7][SOFTWARE=27.2.1][DEVICE=iPhone]"
SESSION_TTL = 6 * 3600  # ponytail: re-exchange every 6h; cookies live longer, but this is cheap

_jar, _opener, _session_at, _devices = None, None, 0, None


def _new_session():
    """Exchange the refresh token for Alexa web cookies (same call alexapy makes)."""
    global _jar, _opener, _session_at, _devices
    data = urllib.parse.urlencode({
        "app_name": "Amazon Alexa",
        "app_version": "2.2.556530.0",
        "di.sdk.version": "6.12.4",
        "domain": f".{DOMAIN}",
        "source_token": os.environ["AMAZON_REFRESH_TOKEN"],
        "package_name": "com.amazon.echo",
        "di.hw.version": "iPhone",
        "platform": "iOS",
        "requested_token_type": "auth_cookies",
        "source_token_type": "refresh_token",
        "di.os.name": "iOS",
        "di.os.version": "16.6",
        "current_version": "6.12.4",
        "previous_version": "6.12.4",
    }).encode()
    req = urllib.request.Request(f"https://www.{DOMAIN}/ap/exchangetoken/cookies", data=data)
    with urllib.request.urlopen(req, timeout=10) as r:
        tokens = json.load(r)["response"]["tokens"]["cookies"]
    jar = CookieJar()
    for domain, cookies in tokens.items():
        for c in cookies:
            value = c["Value"].strip('"')
            jar.set_cookie(Cookie(0, c["Name"], value, None, False, domain, True, domain.startswith("."),
                                  c.get("Path", "/"), True, bool(c.get("Secure")), None, False, None, None, {}))
    _jar, _session_at, _devices = jar, time.time(), None
    _opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def _get(path):
    if not _opener or time.time() - _session_at > SESSION_TTL:
        _new_session()
    req = urllib.request.Request(f"https://alexa.{DOMAIN}{path}", headers={"User-Agent": UA})
    try:
        with _opener.open(req, timeout=10) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code != 401:
            raise
        _new_session()  # session expired early: one retry with fresh cookies
        with _opener.open(req, timeout=10) as r:
            return json.load(r)


def _echos():
    global _devices
    if _devices is None:
        _devices = [d for d in _get("/api/devices-v2/device?cached=true")["devices"]
                    if "AUDIO_PLAYER" in d.get("capabilities", [])]
    return _devices


def _player(d):
    q = urllib.parse.urlencode({"deviceSerialNumber": d["serialNumber"], "deviceType": d["deviceType"]})
    return (_get(f"/api/np/player?{q}") or {}).get("playerInfo") or {}


def now_playing():
    wanted = os.environ.get("ECHO_NAME")
    for d in _echos():
        if wanted and d["accountName"] != wanted:
            continue
        p = _player(d)
        info, prog = p.get("infoText") or {}, p.get("progress") or {}
        if p.get("state") in ("PLAYING", "PAUSED") and info.get("title"):
            return {
                "device": d["accountName"],
                "title": info.get("title"),
                "artist": info.get("subText1"),
                "position": prog.get("mediaProgress"),
                "duration": prog.get("mediaLength"),
                "playing": p["state"] == "PLAYING",
            }
    return {"playing": False}


def _resp(status, body, ctype="application/json"):
    return {"statusCode": status, "headers": {"Content-Type": ctype, "Cache-Control": "no-store"},
            "body": body if isinstance(body, str) else json.dumps(body)}


def handler(event, _context):
    path = event.get("rawPath", "/")
    if path == "/":
        with open(os.path.join(os.path.dirname(__file__), "index.html")) as f:
            return _resp(200, f.read(), "text/html; charset=utf-8")
    if path == "/now":
        key = (event.get("queryStringParameters") or {}).get("k", "")
        expected = os.environ.get("ACCESS_KEY", "")
        if not expected or not hmac.compare_digest(key.encode(), expected.encode()):
            return _resp(403, {"error": "bad key"})
        return _resp(200, now_playing())
    return _resp(404, {"error": "not found"})


if __name__ == "__main__":
    # Local check:  AMAZON_REFRESH_TOKEN=... python3 app.py
    # Local server: AMAZON_REFRESH_TOKEN=... ACCESS_KEY=x python3 app.py serve  -> http://localhost:8000/?k=x
    import sys
    from http.server import BaseHTTPRequestHandler, HTTPServer

    if sys.argv[1:] != ["serve"]:
        print("echos:", [d["accountName"] for d in _echos()])
        print("now:", now_playing())
        sys.exit()

    class Dev(BaseHTTPRequestHandler):
        def do_GET(self):
            u = urllib.parse.urlsplit(self.path)
            r = handler({"rawPath": u.path, "queryStringParameters": dict(urllib.parse.parse_qsl(u.query))}, None)
            self.send_response(r["statusCode"])
            for k, v in r["headers"].items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(r["body"].encode())

    HTTPServer(("", 8000), Dev).serve_forever()
