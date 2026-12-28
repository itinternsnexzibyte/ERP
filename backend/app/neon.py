"""Sign-in through Neon Auth, used when NEON_AUTH_URL is set.

Neon Auth keeps the passwords and sends the codes. This module asks it on the person's behalf, then checks the
signed token it returns against Neon's public keys (JWKS). A Neon account alone opens nothing: the ERP user it
belongs to needs a role, which only the company's administrator can give."""
import logging
import os
from urllib.parse import urlsplit

import httpx
import jwt

from .core import fail
from .db import settings

log = logging.getLogger("erp.neon")
URL = os.environ.get("NEON_AUTH_URL", "").strip().rstrip("/")
JWKS = os.environ.get("NEON_AUTH_JWKS_URL", "").strip() or f"{URL}/.well-known/jwks.json"
_keys = None


def on():
    return bool(URL)


def origin():
    u = urlsplit(URL)
    return f"{u.scheme}://{u.netloc}"


def ask(method, path, body=None, cookies=None):
    """One call to Neon Auth. Returns the response; network trouble becomes a plain message."""
    head = {"origin": settings.public_url.rstrip("/"), "accept": "application/json"}
    if cookies:
        head["cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
    try:
        r = httpx.request(method, URL + path, json=body, headers=head, timeout=15)
    except httpx.HTTPError as e:
        log.warning("Neon Auth did not answer: %s", type(e).__name__)
        fail("The sign-in service is not answering. Please try again in a minute.", 503)
    if r.status_code == 429:
        fail("Too many attempts. Please wait a minute.", 429)
    if r.status_code >= 500:
        log.warning("Neon Auth answered %s on %s", r.status_code, path)
        fail("The sign-in service has a problem. Please try again in a minute.", 503)
    if code(r) in ("INVALID_ORIGIN", "MISSING_ORIGIN", "MISSING_OR_NULL_ORIGIN"):
        log.error("Neon Auth does not trust %s. Add it under Auth, Configuration, Domains.", settings.public_url)
        fail("Sign-in is not set up for this address yet. Ask your administrator.", 503)
    return r


def code(r):
    try:
        d = r.json()
        return (d.get("code") or "") if isinstance(d, dict) else ""
    except ValueError:
        return ""


def cookies_of(r):
    """Name and value of each cookie. Not http.cookies: before Python 3.14 it drops cookies marked Partitioned, as Neon's are."""
    pairs = (line.split(";", 1)[0].partition("=") for line in r.headers.get_list("set-cookie"))
    return {k.strip(): v.strip() for k, _, v in pairs if v.strip()}


def check(token):
    """The claims of a genuine, unexpired token from our Neon Auth. Anything else is refused."""
    global _keys
    _keys = _keys or jwt.PyJWKClient(JWKS, lifespan=3600, timeout=10)
    try:
        key = _keys.get_signing_key_from_jwt(token)
        return jwt.decode(token, key.key, algorithms=["EdDSA"], issuer=origin(), audience=origin(), leeway=30, options={"require": ["exp", "iat", "sub", "iss", "aud"]})
    except jwt.PyJWKClientConnectionError:
        log.warning("Could not read the JWKS address")
        fail("The sign-in service is not answering. Please try again in a minute.", 503)
    except jwt.PyJWTError as e:
        log.warning("Refused a sign-in token: %s", type(e).__name__)
        fail("This sign-in could not be confirmed. Please try again.", 401)


def sign_in(email, password):
    """Returns (claims, cookies), or None when the e-mail address still has to be confirmed."""
    r = ask("POST", "/sign-in/email", {"email": email, "password": password})
    if code(r) == "EMAIL_NOT_VERIFIED":
        return None
    if r.status_code != 200:
        fail("The e-mail or password is not right.", 401)
    jar = cookies_of(r)
    s = ask("GET", "/get-session", cookies=jar)
    token = s.headers.get("set-auth-jwt")
    if not token:
        t = ask("GET", "/token", cookies=jar)
        token = t.json().get("token") if t.status_code == 200 else None
    if not token:
        log.error("Neon Auth gave no token after sign-in")
        fail("The sign-in service has a problem. Please try again in a minute.", 503)
    claims = check(token)
    return (claims, jar) if claims.get("emailVerified") is True else None


def sign_out(jar):
    """The ERP has its own session, so Neon's is closed at once."""
    try:
        httpx.post(URL + "/sign-out", json={}, headers={"origin": settings.public_url.rstrip("/"), "cookie": "; ".join(f"{k}={v}" for k, v in jar.items())}, timeout=8)
    except httpx.HTTPError:
        pass


def join(email, password, name):
    """Create the account and send one code. Returns what that code is for.

    Anyone can register any address with Neon first, using their own password. Confirming such an account would let
    them in, so the password is tried: only if it is the one just chosen may the address simply be confirmed.
    Otherwise the code resets the password, which shuts the other person out."""
    r = ask("POST", "/sign-up/email", {"email": email, "password": password, "name": name})
    if r.status_code != 200 and not code(r).startswith("USER_ALREADY_EXISTS"):
        log.warning("Sign-up refused: %s %s", r.status_code, code(r))
        fail("Neon Auth refused this password. Try a longer one." if "PASSWORD" in code(r) else "The account could not be created. Ask your administrator.", 400)
    fresh = r.status_code == 200
    r = ask("POST", "/sign-in/email", {"email": email, "password": password})
    if r.status_code == 200:
        sign_out(cookies_of(r))
        if not fresh:
            return "signin"
    elif code(r) != "EMAIL_NOT_VERIFIED":
        send_code(email, "forget-password")
        return "reset"
    elif fresh:
        return "confirm"  # Neon sent the code when the account was made
    send_code(email)
    return "confirm"


def send_code(email, kind="email-verification"):
    ask("POST", "/email-otp/send-verification-otp", {"email": email, "type": kind})


def confirm(email, otp):
    if ask("POST", "/email-otp/verify-email", {"email": email, "otp": otp}).status_code != 200:
        fail("This code is not right or has expired.", 400)


def reset(email, otp, password):
    if ask("POST", "/email-otp/reset-password", {"email": email, "otp": otp, "password": password}).status_code != 200:
        fail("This code is not right or has expired.", 400)


def change(email, current, new):
    got = sign_in(email, current)
    if not got:
        fail("Confirm your e-mail address first.", 400)
    if ask("POST", "/change-password", {"currentPassword": current, "newPassword": new, "revokeOtherSessions": True}, got[1]).status_code != 200:
        fail("The password could not be changed. Please try again.", 400)
