# Copyright 2025-2026 Fulfillment WMS
# Licensed under the Apache License, Version 2.0: http://www.apache.org/licenses/LICENSE-2.0
"""
A small client for the INSPIRE public REST API, using only Python's standard library.

1. The API key. An INSPIRE administrator makes it in Admin > Security > Users > (a user) > API keys. It is one value,
   "INSPIRE-...": base64url of four lines - the API's address, the token address, the client id and the secret.
   Keep it like a password (an environment variable, never in code).
2. An access token. POST <token address> with grant_type=client_credentials, the client id and the secret answers an
   access token good for expires_in seconds (15 minutes). This client asks for a new one a minute before it runs out,
   and once more if a call says the token is no longer good (401).
3. Calls. "Authorization: Bearer <token>" on every call. The program acts as the key's user: it sees only that user's
   accounts and warehouses and needs the same permissions the user's screens need.

Every refusal is JSON {"code": "...", "message": "..."}; this client raises it as InspireApiError. A call over the
license's rate limit answers 429 with a Retry-After header: this client waits that long and tries again (up to 3 times).
"""

import base64
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

MAX_RATE_RETRIES = 3


class InspireApiError(Exception):
    """What a refused call said: its HTTP status, INSPIRE's code (NoPermission, NotFound, RateLimited...) and message."""

    def __init__(self, status, code, message):
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message


class InspireClient:
    def __init__(self, api_base, token_url, client_id, secret):
        self.api_base = api_base.rstrip("/")
        self._token_url = token_url
        self._client_id = client_id
        self._secret = secret
        self._token = None
        self._renew_at = 0.0
        self.rate_limit_remaining = None

    @classmethod
    def from_api_key(cls, api_key):
        """A client from the API key (the INSPIRE-... value shown once when the key was made)."""
        if not api_key or not api_key.strip().startswith("INSPIRE-"):
            raise ValueError("An INSPIRE API key starts with INSPIRE-")
        raw = api_key.strip()[len("INSPIRE-"):]
        try:
            decoded = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8")
        except Exception as e:
            raise ValueError("The API key isn't complete: copy it again from INSPIRE.") from e
        lines = decoded.split("\n")
        if len(lines) != 4:
            raise ValueError("The API key isn't complete: copy it again from INSPIRE.")
        return cls(*lines)

    # ------------------------------------------------------------------ calls

    def get(self, path, query=None):
        """GET a path under the API (e.g. "v1/api/pub/lists/facilities/query") with optional query parameters."""
        if query:
            path += "?" + urllib.parse.urlencode({k: v for k, v in query.items() if v is not None})
        return self._send("GET", path, None)

    def post(self, path, body):
        """POST a JSON body (a dict) to a path under the API."""
        return self._send("POST", path, json.dumps(body).encode("utf-8"))

    def _send(self, method, path, data):
        renewed = False
        attempt = 0
        while True:
            req = urllib.request.Request(f"{self.api_base}/{path.lstrip('/')}", data=data, method=method)
            req.add_header("Authorization", f"Bearer {self._get_token()}")
            req.add_header("Accept", "application/json")
            if data is not None:
                req.add_header("Content-Type", "application/json")
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    self.rate_limit_remaining = r.headers.get("RateLimit-Remaining", self.rate_limit_remaining)
                    body = r.read().decode("utf-8")
                    return json.loads(body) if body.strip() else None
            except urllib.error.HTTPError as e:
                self.rate_limit_remaining = e.headers.get("RateLimit-Remaining", self.rate_limit_remaining)
                body = e.read().decode("utf-8", errors="replace")
                if e.code == 401 and not renewed:
                    # the token ended early (the key's session was ended, or it expired in between): one new token, then again
                    renewed = True
                    self._renew_at = 0.0
                    continue
                if e.code == 429 and attempt < MAX_RATE_RETRIES:
                    wait = int(e.headers.get("Retry-After", "5"))
                    print(f"  (rate limit reached: waiting {wait} s as INSPIRE asks)", file=sys.stderr)
                    time.sleep(max(1, wait))
                    attempt += 1
                    continue
                raise _refusal(e.code, body) from None

    # ------------------------------------------------------------------ the token

    def _get_token(self):
        """A token good for at least another minute: asked for at the first call and a minute before each one runs out."""
        if self._token and time.time() < self._renew_at:
            return self._token
        form = urllib.parse.urlencode({
            "grant_type": "client_credentials",
            "client_id": self._client_id,
            "client_secret": self._secret,
        }).encode("utf-8")
        req = urllib.request.Request(self._token_url, data=form, method="POST")
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
        req.add_header("Accept", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                t = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            # OAuth answers {"error": "...", "error_description": "..."}
            err = _safe_json(e.read().decode("utf-8", errors="replace"))
            raise InspireApiError(e.code, err.get("error", "token_refused"),
                                  err.get("error_description", "The API key was refused. Check it is still turned on in INSPIRE.")) from None
        self._token = t["access_token"]
        self._renew_at = time.time() + max(30, int(t.get("expires_in", 900)) - 60)
        return self._token


def _refusal(status, body):
    e = _safe_json(body)
    code = e.get("code") or e.get("error") or f"Http{status}"
    message = e.get("message") or e.get("error_description") or body
    return InspireApiError(status, code, message)


def _safe_json(body):
    try:
        v = json.loads(body) if body and body.strip() else {}
        return v if isinstance(v, dict) else {}
    except ValueError:
        return {}
