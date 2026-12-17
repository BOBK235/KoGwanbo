"""Wikimedia OAuth 2.0. Only the web process holds user credentials."""
from base64 import urlsafe_b64encode
from dataclasses import dataclass, field
from hashlib import sha256
import hmac
import json
import os
import re
import secrets
from threading import Lock
import time
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from limits import TooMany

BASE = "https://meta.wikimedia.org/w/rest.php/oauth2"
PENDING = "__Host-kg-login"
SESSION = "__Host-kg-session"
LOGIN_TTL = 600
SESSION_TTL = 12 * 3600
IDLE_TTL = 1800
MAX_SESSIONS = 5000
USER_SESSIONS = 10
SUBJECT = re.compile(r"[1-9][0-9]{0,19}")
CALLBACK = re.compile(r"https://[a-z0-9][a-z0-9-]{0,62}\.toolforge\.org/oauth/callback")


class InvalidLogin(Exception):
    pass


class ProviderError(Exception):
    pass


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _request_json(endpoint, agent, data=None, bearer=None):
    headers = {"User-Agent": agent, "Accept": "application/json"}
    if bearer:
        headers["Authorization"] = "Bearer " + bearer
    body = urlencode(data).encode("ascii") if data is not None else None
    req = Request(BASE + endpoint, data=body, headers=headers)
    with build_opener(_NoRedirect()).open(req, timeout=8) as response:
        if response.status != 200 or response.headers.get_content_type() != "application/json":
            raise ValueError
        raw = response.read(65537)
    if len(raw) > 65536:
        raise ValueError
    obj = json.loads(raw)
    if not isinstance(obj, dict) or "error" in obj:
        raise ValueError
    return obj


def cookie(key, value="", age=0):
    return ("Set-Cookie", f"{key}={value}; Path=/; Max-Age={age}; Secure; HttpOnly; SameSite=Lax")


def _get_cookie(env, key):
    raw = env.get("HTTP_COOKIE", "")
    if len(raw) > 8192:
        return ""
    values = [v for k, sep, v in (s.strip().partition("=") for s in raw.split(";")) if k == key and sep]
    if len(values) == 1 and re.fullmatch(r"[A-Za-z0-9_-]{43}", values[0]):
        return values[0]
    return ""


@dataclass(repr=False)
class Identity:
    uid: str
    username: str
    created: float
    seen: float
    access: str
    expires: float
    approval: tuple | None = None
    csrf: str = field(default_factory=lambda: secrets.token_urlsafe(32))


class ReviewAuth:
    def __init__(self):
        self.client = os.getenv("MW_OAUTH_CLIENT_ID", "").strip()
        self.secret = os.environ.pop("MW_OAUTH_CLIENT_SECRET", "").strip()
        self.redirect = os.getenv("MW_OAUTH_REDIRECT_URI", "").strip()
        raw = os.getenv("KG_ADMIN_USER_IDS", "").strip()
        ids = {uid.strip() for uid in raw.split(",")} if raw else set()
        self.enabled = bool(self.client and self.secret and CALLBACK.fullmatch(self.redirect))
        self.admins = frozenset(ids) if all(SUBJECT.fullmatch(uid) for uid in ids) else frozenset()
        self.host = urlsplit(self.redirect).netloc if self.enabled else ""
        self.lock = Lock()
        self.pending = {}
        self.sessions = {}
        self.next_cleanup = 0

    def accepts(self, env):
        return self.enabled and env.get("HTTP_HOST", "").lower() in (self.host, self.host + ":443")

    def begin(self, env):
        if not self.accepts(env):
            raise InvalidLogin
        nonce, state, verifier = (secrets.token_urlsafe(n) for n in (32, 32, 64))
        challenge = urlsafe_b64encode(sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
        with self.lock:
            now = time.monotonic()
            self.pending = {k: v for k, v in self.pending.items() if v[0] > now}
            self.pending.pop(_get_cookie(env, PENDING), None)
            if len(self.pending) >= 256:
                raise TooMany(30)
            self.pending[nonce] = (now + LOGIN_TTL, state, verifier)
        url = BASE + "/authorize?" + urlencode({
            "client_id": self.client, "redirect_uri": self.redirect, "response_type": "code",
            "state": state, "code_challenge_method": "S256", "code_challenge": challenge,
        })
        return [("Location", url), cookie(PENDING, nonce, LOGIN_TTL)]

    def _profile(self, code, verifier):
        # Discard refresh tokens. Ask for a fresh login on access token expiry.
        agent = f"KoGwanbo/0.3.0 (https://{self.host}/)"
        try:
            token = _request_json("/access_token", agent, data={
                "grant_type": "authorization_code", "code": code, "redirect_uri": self.redirect,
                "client_id": self.client, "client_secret": self.secret, "code_verifier": verifier,
            })
            access = token["access_token"]
            if (str(token.get("token_type", "")).lower() != "bearer" or not isinstance(access, str)
                    or not re.fullmatch(r"[A-Za-z0-9._~+/=-]{1,16384}", access)):
                raise ValueError
            profile = _request_json("/resource/profile", agent, bearer=access)
            uid, name = str(profile["sub"]), profile["username"]
            if not SUBJECT.fullmatch(uid) or not isinstance(name, str) or not 1 <= len(name) <= 255:
                raise ValueError
            ttl = min(SESSION_TTL, int(token.get("expires_in", 3600))) - 15
            if ttl < 1:
                raise ValueError
            return uid, name, access, ttl
        except Exception:
            # Provider errors may include authorization codes or credentials.
            raise ProviderError from None

    def finish(self, env):
        query = env.get("QUERY_STRING", "")
        if not self.accepts(env) or len(query) > 8192:
            raise InvalidLogin
        try:
            params = parse_qs(query, keep_blank_values=True, strict_parsing=True, max_num_fields=10)
            state, = params["state"]
            code, = params["code"]
        except (KeyError, ValueError):
            raise InvalidLogin from None
        if ("error" in params or not re.fullmatch(r"[A-Za-z0-9_-]{43}", state)
                or not 0 < len(code) <= 4096 or not code.isascii() or not code.isprintable()):
            raise InvalidLogin
        nonce = _get_cookie(env, PENDING)
        with self.lock:
            attempt = self.pending.get(nonce)
            if not attempt or attempt[0] <= time.monotonic() or not hmac.compare_digest(state, attempt[1]):
                raise InvalidLogin
            # Consume before contacting Meta, even if the exchange subsequently fails.
            _, _, verifier = self.pending.pop(nonce)
        uid, name, access, ttl = self._profile(code, verifier)
        with self.lock:
            self.sessions.pop(_get_cookie(env, SESSION), None)
            now = time.monotonic()
            self.sessions = {k: v for k, v in self.sessions.items() if self._valid(v, now)}
            if len(self.sessions) >= MAX_SESSIONS or sum(v.uid == uid for v in self.sessions.values()) >= USER_SESSIONS:
                raise TooMany(60)
            sid = secrets.token_urlsafe(32)
            self.sessions[sid] = Identity(uid, name, now, now, access, now + ttl)
            return uid, sid

    def _valid(self, user, now):
        return (now < user.expires and now - user.created < SESSION_TTL
                and now - user.seen < IDLE_TTL)

    def access_for(self, user):
        # Recheck on every API request, including individual upload chunks.
        with self.lock:
            if not self._valid(user, time.monotonic()) or not any(s is user for s in self.sessions.values()):
                raise InvalidLogin
            return user.access

    def expire(self):
        with self.lock:
            now = time.monotonic()
            if now < self.next_cleanup:
                return
            self.next_cleanup = now + 60
            self.sessions = {k: v for k, v in self.sessions.items() if self._valid(v, now)}
            self.pending = {k: v for k, v in self.pending.items() if v[0] > now}

    def current(self, env):
        if not self.accepts(env):
            return None
        sid = _get_cookie(env, SESSION)
        with self.lock:
            user = self.sessions.get(sid)
            now = time.monotonic()
            if not user or not self._valid(user, now):
                self.sessions.pop(sid, None)
                return None
            user.seen = now
            return user

    def logout(self, env):
        user = self.current(env)
        if not user or env.get("CONTENT_TYPE", "").split(";")[0] != "application/x-www-form-urlencoded":
            raise InvalidLogin
        if env.get("HTTP_ORIGIN", "https://" + self.host) not in ("https://" + self.host, "https://" + self.host + ":443"):
            raise InvalidLogin
        expected = ("csrf=" + user.csrf).encode("ascii")
        if (env.get("CONTENT_LENGTH") != str(len(expected))
                or not hmac.compare_digest(env["wsgi.input"].read(len(expected)), expected)):
            raise InvalidLogin
        with self.lock:
            self.sessions.pop(_get_cookie(env, SESSION), None)
            self.pending.pop(_get_cookie(env, PENDING), None)
        return [("Location", "/"), cookie(SESSION), cookie(PENDING)]
