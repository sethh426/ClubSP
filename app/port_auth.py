"""Single-owner password + WebAuthn for a private HTTPS PORT instance.

Do not expose the application until a credential is enrolled over private ingress.
Session tokens are opaque, revocable and process-local. Only credential public
keys, a password hash and an enrollment-token digest are persisted.
"""
from __future__ import annotations

import argparse
import base64
from collections import deque
from getpass import getpass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile
import threading
import time
from urllib.parse import urlsplit

from .auth import OwnerAuth

FLOW_TTL = 180
SESSION_SECONDS = 3600
ATTEMPT_SECONDS = 300
ATTEMPTS = 6
PASSWORD_BYTES = 1024


def encode(value):
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def decode(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError("Invalid credential encoding")
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def valid_origin(value):
    parts = urlsplit(value)
    host = parts.hostname or ""
    if (parts.scheme != "https" or parts.netloc != host
            or not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", host)
            or "." not in host or parts.path or parts.query or parts.fragment):
        raise ValueError("PORT origin must be an exact HTTPS DNS hostname without port or path")
    return value, host


def password_hash(password, salt):
    if not isinstance(password, str) or not 24 <= len(password) <= PASSWORD_BYTES:
        raise ValueError("Use a unique password or passphrase of at least 24 characters")
    raw = password.encode("utf-8")
    if len(raw) > PASSWORD_BYTES:
        raise ValueError("Password is too long")
    return hashlib.scrypt(raw, salt=salt, n=2**17, r=8, p=1, maxmem=192 * 1024 * 1024, dklen=32)


def private_read(path):
    path = Path(path)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid():
        raise ValueError("PORT authentication files must be regular, owned by the service user and mode 0600")
    if info.st_size > 65536:
        raise ValueError("Invalid PORT authentication file")
    return json.loads(path.read_text())


def private_write(path, value, *, exclusive=False):
    path = Path(path)
    info = path.parent.stat()
    if info.st_uid != os.getuid() or not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o077:
        raise ValueError("PORT authentication directory must be service-owned and mode 0700")
    if exclusive:
        # An existing enrollment must not be overwritten by a new setup operation.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as handle:
            json.dump(value, handle)
            handle.flush()
            os.fsync(handle.fileno())
        return
    fd, tmp = tempfile.mkstemp(prefix=".port-auth-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as handle:
            json.dump(value, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def make_config(directory, origin, password):
    directory = Path(directory)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    origin, _ = valid_origin(origin)
    salt = secrets.token_bytes(32)
    bootstrap = secrets.token_urlsafe(32)
    private_write(directory / "owner.json", {
        "origin": origin, "salt": encode(salt), "password_hash": encode(password_hash(password, salt)),
        "bootstrap_sha256": hashlib.sha256(bootstrap.encode()).hexdigest(),
        "user_id": encode(secrets.token_bytes(32)),
    }, exclusive=True)
    return bootstrap


class WebAuthnBackend:
    """Adapter around maintained py_webauthn; no custom signature verification."""
    def __init__(self):
        import webauthn
        from webauthn.helpers import structs
        self.library = webauthn
        self.structs = structs

    def options(self, mode, rp_id, user_id, challenge, credential):
        l, s = self.library, self.structs
        if mode == "enroll":
            options = l.generate_registration_options(
                rp_id=rp_id, rp_name="PORT Intelligence", user_id=user_id, user_name="owner",
                challenge=challenge, timeout=FLOW_TTL * 1000,
                authenticator_selection=s.AuthenticatorSelectionCriteria(
                    authenticator_attachment=s.AuthenticatorAttachment.PLATFORM,
                    resident_key=s.ResidentKeyRequirement.PREFERRED,
                    user_verification=s.UserVerificationRequirement.REQUIRED,
                ),
            )
        else:
            options = l.generate_authentication_options(
                rp_id=rp_id, challenge=challenge, timeout=FLOW_TTL * 1000,
                allow_credentials=[s.PublicKeyCredentialDescriptor(id=decode(credential["id"]))],
                user_verification=s.UserVerificationRequirement.REQUIRED,
            )
        return json.loads(l.options_to_json(options))

    def verify(self, mode, response, rp_id, origin, challenge, credential):
        l = self.library
        common = dict(credential=response, expected_challenge=challenge, expected_rp_id=rp_id,
                      expected_origin=origin, require_user_verification=True)
        if mode == "enroll":
            result = l.verify_registration_response(**common)
            return {"id": encode(result.credential_id), "public_key": encode(result.credential_public_key),
                    "sign_count": result.sign_count}
        result = l.verify_authentication_response(
            **common, credential_public_key=decode(credential["public_key"]),
            credential_current_sign_count=credential["sign_count"],
        )
        if not hmac.compare_digest(result.credential_id, decode(credential["id"])):
            raise ValueError("Unexpected credential")
        return {**credential, "sign_count": result.new_sign_count}


class PasskeyOwnerAuth:
    enabled = True
    passkey_required = True

    # Keep cookie semantics consistent with the local development auth.
    cookie = staticmethod(OwnerAuth.cookie)
    clear_cookie = staticmethod(OwnerAuth.clear_cookie)

    def __init__(self, directory, backend=None, clock=None):
        self.directory = Path(directory)
        info = self.directory.stat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("PORT authentication directory must be service-owned and mode 0700")
        self.path = self.directory / "passkey.json"
        self.config = private_read(self.directory / "owner.json")
        self.origin, self.rp_id = valid_origin(self.config["origin"])
        self.salt = decode(self.config["salt"])
        self.expected = decode(self.config["password_hash"])
        self.user_id = decode(self.config["user_id"])
        if len(self.salt) != 32 or len(self.expected) != 32 or len(self.user_id) != 32:
            raise ValueError("Invalid PORT owner config")
        # Missing verification package fails startup; there is no password fallback.
        self.backend = backend or WebAuthnBackend()
        self.clock = clock or time.monotonic
        self.lock = threading.Lock()
        self.pending = {}
        self.sessions = {}
        self.attempts = deque()
        self.credential = None
        if self.path.exists() or self.path.is_symlink():
            self.credential = private_read(self.path)
            decode(self.credential["id"])
            decode(self.credential["public_key"])
            if type(self.credential["sign_count"]) is not int or self.credential["sign_count"] < 0:
                raise ValueError("Invalid stored credential")
        elif not re.fullmatch(r"[0-9a-f]{64}", self.config.get("bootstrap_sha256", "")):
            raise ValueError("PORT credential missing; use an explicit offline recovery procedure")

    @property
    def enrolled(self):
        return self.credential is not None

    def _prune(self, now):
        self.pending = {k: v for k, v in self.pending.items() if v[0] > now}
        self.sessions = {k: v for k, v in self.sessions.items() if v > now}
        while self.attempts and self.attempts[0] <= now - ATTEMPT_SECONDS:
            self.attempts.popleft()

    def begin(self, password, enrollment_token=""):
        with self.lock:
            now = self.clock()
            self._prune(now)
            if len(self.attempts) >= ATTEMPTS:
                raise PermissionError("Too many login attempts. Wait five minutes and retry.")
            self.attempts.append(now)
            try:
                candidate = password_hash(password, self.salt)
            except (ValueError, UnicodeError):
                raise PermissionError("Invalid owner authentication") from None
            if not hmac.compare_digest(candidate, self.expected):
                raise PermissionError("Invalid owner authentication")
            mode = "authenticate" if self.enrolled else "enroll"
            if mode == "enroll":
                valid = isinstance(enrollment_token, str) and 32 <= len(enrollment_token) <= 128
                if not valid or not hmac.compare_digest(
                    hashlib.sha256(enrollment_token.encode()).hexdigest(), self.config["bootstrap_sha256"]
                ):
                    raise PermissionError("Owner enrollment token required")
            challenge = secrets.token_bytes(32)
            flow = secrets.token_urlsafe(32)
            options = self.backend.options(mode, self.rp_id, self.user_id, challenge, self.credential)
            self.pending[flow] = (now + FLOW_TTL, mode, challenge)
            return {"authenticated": False, "passkey": mode, "flow": flow, "options": options}

    def finish(self, flow, response):
        if not isinstance(flow, str) or len(flow) > 128 or not isinstance(response, dict):
            raise PermissionError("Invalid passkey response")
        with self.lock:
            now = self.clock()
            self._prune(now)
            pending = self.pending.pop(flow, None)
            if not pending:
                raise PermissionError("Passkey request expired or already used")
            _, mode, challenge = pending
            if (mode == "enroll") == self.enrolled:
                raise PermissionError("Passkey enrollment state changed")
            try:
                verified = self.backend.verify(mode, response, self.rp_id, self.origin, challenge, self.credential)
            except Exception:
                raise PermissionError("Passkey verification failed") from None
            # Persist before granting any session. Initial enrollment is exclusive.
            private_write(self.path, verified, exclusive=(mode == "enroll"))
            self.credential = verified
            if mode == "enroll":
                # Remove bootstrap secret verifier. If storage fails, login remains
                # gated by the already persisted credential; no fallback is granted.
                self.config.pop("bootstrap_sha256", None)
                private_write(self.directory / "owner.json", self.config)
                self.pending.clear()
            token = secrets.token_urlsafe(32)
            self.sessions[hashlib.sha256(token.encode()).digest()] = now + SESSION_SECONDS
            self.attempts.clear()
            return token

    def valid(self, token):
        if not isinstance(token, str) or not 32 <= len(token) <= 128:
            return False
        with self.lock:
            self._prune(self.clock())
            return hashlib.sha256(token.encode()).digest() in self.sessions

    def revoke(self, token):
        if isinstance(token, str):
            with self.lock:
                self.sessions.pop(hashlib.sha256(token.encode()).digest(), None)


def main():
    parser = argparse.ArgumentParser(description="Create PORT's private one-time owner enrollment")
    parser.add_argument("--directory", required=True)
    parser.add_argument("--origin", default="https://admin.nationwideport.com")
    args = parser.parse_args()
    password = getpass("Choose a unique owner password/passphrase (24+ characters): ")
    if password != getpass("Confirm the owner password: "):
        raise SystemExit("Passwords do not match")
    token = make_config(args.directory, args.origin, password)
    print("Store this one-time enrollment token privately. It is not shown again:")
    print(token)


if __name__ == "__main__":
    main()
