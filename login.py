"""Get an Alexa refresh token for echo-lyrics, no Home Assistant needed.

    python3 login.py [amazon.com]

Opens nothing by itself: it prints an Amazon login link, you sign in in your
own browser (password + 2FA happen on Amazon's real page, never here), then
paste back the address of the page you land on. It registers a new "device"
on your Amazon account and prints its refresh token.

Protocol details (PKCE login + /auth/register) follow alexapy's secureauth.py
(Apache-2.0, https://gitlab.com/keatontaylor/alexapy).
"""
import base64
import hashlib
import json
import secrets
import sys
import urllib.parse
import urllib.request
import uuid

APP_NAME = "Amazon Alexa"
APP_VERSION = "2.2.556530.0"
DEVICE_ID_SUFFIX = "23413249564c5635564d32573831"  # already hex; appended as-is
DOMAINS = {"amazon.com": "en_US", "amazon.co.uk": "en_GB", "amazon.de": "de_DE", "amazon.fr": "fr_FR",
           "amazon.it": "it_IT", "amazon.es": "es_ES", "amazon.com.au": "en_AU", "amazon.co.jp": "ja_JP",
           "amazon.com.br": "pt_BR", "amazon.ca": "en_CA", "amazon.com.mx": "es_MX", "amazon.in": "en_IN"}


def b64url(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def login_url(domain, device_id, verifier):
    challenge = b64url(hashlib.sha256(verifier.encode()).digest())
    q = {
        "openid.return_to": f"https://www.{domain}/ap/maplanding",
        "openid.assoc_handle": "amzn_dp_project_dee_ios",
        "openid.identity": "http://specs.openid.net/auth/2.0/identifier_select",
        "pageId": "amzn_dp_project_dee_ios",
        "accountStatusPolicy": "P1",
        "openid.claimed_id": "http://specs.openid.net/auth/2.0/identifier_select",
        "openid.mode": "checkid_setup",
        "openid.ns.oa2": "http://www.amazon.com/ap/ext/oauth/2",
        "openid.oa2.client_id": f"device:{device_id}",
        "openid.ns.pape": "http://specs.openid.net/extensions/pape/1.0",
        "openid.oa2.response_type": "code",
        "openid.ns": "http://specs.openid.net/auth/2.0",
        "openid.pape.max_auth_age": "0",
        "openid.oa2.scope": "device_auth_access offline_access",
        "openid.oa2.code_challenge_method": "S256",
        "openid.oa2.code_challenge": challenge,
        "language": DOMAINS[domain],
    }
    return f"https://www.{domain}/ap/register?" + urllib.parse.urlencode(q)


def auth_code(pasted, domain):
    u = urllib.parse.urlsplit(pasted.strip())
    if u.scheme != "https" or u.netloc != f"www.{domain}" or u.path != "/ap/maplanding":
        sys.exit(f"That isn't the https://www.{domain}/ap/maplanding... address. Try again.")
    code = urllib.parse.parse_qs(u.query).get("openid.oa2.authorization_code", [""])[0]
    if not code:
        sys.exit("No authorization code in that address. Try again.")
    return code


def register(domain, serial, device_id, verifier, code):
    frc = base64.b64encode(secrets.token_bytes(313)).decode().rstrip("=")
    map_md = base64.b64encode(json.dumps({
        "device_user_dictionary": [],
        "device_registration_data": {"software_version": "1"},
        "app_identifier": {"app_version": APP_VERSION, "bundle_id": "com.amazon.echo"},
    }).encode()).decode().rstrip("=")
    body = json.dumps({
        "requested_extensions": ["device_info", "customer_info"],
        "cookies": {"website_cookies": [], "domain": f".{domain}"},
        "registration_data": {
            "domain": "Device", "app_version": APP_VERSION, "device_type": "A2IVLV5VM2W81",
            "device_name": f"%FIRST_NAME%'s%DUPE_STRATEGY_1ST%{APP_NAME}", "os_version": "16.6",
            "device_serial": serial, "device_model": "iPhone", "app_name": APP_NAME, "software_version": "1",
        },
        "auth_data": {
            "client_id": device_id, "authorization_code": code, "code_verifier": verifier,
            "code_algorithm": "SHA-256", "client_domain": "DeviceLegacy",
        },
        "user_context_map": {"frc": frc},
        "requested_token_type": ["bearer", "mac_dms", "website_cookies"],
    }).encode()
    req = urllib.request.Request(f"https://api.{domain}/auth/register", data=body, headers={
        "Content-Type": "application/json", "Cookie": f"frc={frc}; map-md={map_md}"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            resp = json.load(r)["response"]
    except urllib.error.HTTPError as e:
        sys.exit(f"Amazon rejected the registration (HTTP {e.code}). Run login.py again for a fresh link.")
    if "success" not in resp:
        sys.exit(f"Amazon rejected the registration: {resp.get('error')}")
    return resp["success"]["tokens"]["bearer"]["refresh_token"]


def main():
    domain = sys.argv[1] if len(sys.argv) > 1 else "amazon.com"
    if domain not in DOMAINS:
        sys.exit(f"Unknown domain {domain}. Use one of: {', '.join(DOMAINS)}")
    serial = uuid.uuid4().hex.upper()
    device_id = serial.encode().hex() + DEVICE_ID_SUFFIX
    verifier = b64url(secrets.token_bytes(32))

    print(f"1. Open this link in your browser and sign in to {domain}:\n\n{login_url(domain, device_id, verifier)}\n")
    print("2. You'll land on an Amazon page that may look broken or say 'page not found'. That's expected.")
    print("   Copy that page's full address from the address bar.\n")
    code = auth_code(input("3. Paste it here: "), domain)
    token = register(domain, serial, device_id, verifier, code)
    print(f"\nYour refresh token (keep it secret):\n\n{token}\n")
    print("It gives full access to your Alexa account: treat it like a password.")
    print("Deploy without saving it in your shell history:\n")
    print(f"  read -rs AMAZON_REFRESH_TOKEN && export AMAZON_REFRESH_TOKEN   # paste the token, press Enter")
    print(f"  AMAZON_DOMAIN={domain} ./deploy.sh")


if __name__ == "__main__":
    main()
