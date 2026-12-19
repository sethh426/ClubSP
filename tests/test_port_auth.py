"""Private auth flow and actual WebAuthn verifier contract, with test-only keys."""
from http.client import HTTPConnection
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest

from app.auth import SESSION_COOKIE
from app.port_auth import PasskeyOwnerAuth, WebAuthnBackend, encode, decode, make_config
from app.server import create_server
from app.gmail import GmailConnection

ORIGIN = "https://port.example.test"
PASSWORD = "synthetic-owner-password-12345678"


class FakeBackend:
    def options(self, mode, rp_id, user_id, challenge, credential):
        return {"challenge": encode(challenge)}

    def verify(self, mode, response, rp_id, origin, challenge, credential):
        assert origin == ORIGIN
        if response != {"challenge": encode(challenge), "verified": True}:
            raise ValueError("invalid synthetic proof")
        return {"id": encode(b"test credential"), "public_key": encode(b"synthetic key"), "sign_count": 1}


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name) / "auth"
        self.bootstrap = make_config(self.directory, ORIGIN, PASSWORD)
        self.clock = [1000]
        self.auth = PasskeyOwnerAuth(self.directory, backend=FakeBackend(), clock=lambda: self.clock[0])

    @staticmethod
    def response(flow):
        return {"challenge": flow["options"]["challenge"], "verified": True}

    def test_password_alone_does_not_enroll_or_issue_session(self):
        with self.assertRaises(PermissionError):
            self.auth.begin(PASSWORD)
        with self.assertRaises(PermissionError):
            self.auth.begin("wrong", self.bootstrap)
        flow = self.auth.begin(PASSWORD, self.bootstrap)
        self.assertFalse(flow["authenticated"])
        self.assertFalse(self.auth.valid(flow["flow"]))
        with self.assertRaises(PermissionError):
            self.auth.finish(flow["flow"], {"verified": False})
        with self.assertRaises(PermissionError):
            self.auth.finish(flow["flow"], self.response(flow))
        self.assertFalse(self.auth.enrolled)

    def test_enrollment_then_login_session_expiry_and_revocation(self):
        flow = self.auth.begin(PASSWORD, self.bootstrap)
        token = self.auth.finish(flow["flow"], self.response(flow))
        self.assertTrue(self.auth.valid(token))
        self.assertTrue(self.auth.enrolled)
        self.assertNotIn("bootstrap_sha256", json.loads((self.directory / "owner.json").read_text()))
        self.auth.revoke(token)
        self.assertFalse(self.auth.valid(token))
        restarted = PasskeyOwnerAuth(self.directory, backend=FakeBackend(), clock=lambda: self.clock[0])
        self.assertFalse(restarted.valid(token))
        self.assertTrue(restarted.enrolled)
        flow = restarted.begin(PASSWORD, self.bootstrap)
        self.assertEqual(flow["passkey"], "authenticate")
        new_token = restarted.finish(flow["flow"], self.response(flow))
        self.assertTrue(restarted.valid(new_token))
        with self.assertRaises(PermissionError):
            restarted.finish(flow["flow"], self.response(flow))
        self.clock[0] += 3601
        self.assertFalse(restarted.valid(new_token))

    def test_expired_flow_and_rate_limit(self):
        flow = self.auth.begin(PASSWORD, self.bootstrap)
        self.clock[0] += 181
        with self.assertRaises(PermissionError):
            self.auth.finish(flow["flow"], self.response(flow))
        for _ in range(5):
            with self.assertRaises(PermissionError):
                self.auth.begin("wrong")
        with self.assertRaisesRegex(PermissionError, "Too many"):
            self.auth.begin(PASSWORD, self.bootstrap)

    def test_http_gates_password_passkey_and_logout(self):
        server = create_server(Path(self.temp.name) / "app.db", port=0, auth=self.auth)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def request(path, method="GET", payload=None, host="port.example.test", origin=ORIGIN, cookie=None):
            h = {"Host": host}
            if method == "POST":
                h.update({"Content-Type": "application/json", "Origin": origin})
            if cookie:
                h["Cookie"] = cookie
            conn = HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
            try:
                conn.request(method, path, body=json.dumps(payload) if payload is not None else None, headers=h)
                response = conn.getresponse()
                return response.status, dict(response.getheaders()), json.loads(response.read())
            finally:
                conn.close()

        self.assertEqual(request("/api/port/desk", host="localhost")[0], 403)
        self.assertEqual(request("/api/port/desk")[0], 401)
        self.assertEqual(request("/api/auth/login", "POST", {"secret": PASSWORD}, origin="https://evil.test")[0], 403)
        status, headers, data = request("/api/auth/login", "POST", {"secret": PASSWORD, "enrollment_token": self.bootstrap})
        self.assertEqual(status, 200)
        self.assertNotIn("Set-Cookie", headers)
        self.assertEqual(request("/api/port/desk")[0], 401)
        status, headers, _ = request("/api/auth/passkey", "POST", {"flow": data["flow"], "credential": self.response(data)})
        self.assertEqual(status, 200)
        self.assertIn("Secure", headers["Set-Cookie"])
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        cookie = headers["Set-Cookie"].split(";", 1)[0]
        self.assertTrue(cookie.startswith(SESSION_COOKIE + "="))
        self.assertEqual(request("/api/port/desk", cookie=cookie)[0], 200)
        self.assertEqual(request("/api/auth/logout", "POST", {}, cookie=cookie)[0], 200)
        self.assertEqual(request("/api/port/desk", cookie=cookie)[0], 401)

    def test_port_gmail_origin_exact(self):
        gmail = GmailConnection(Path(self.temp.name) / "google", config={
            "GOOGLE_CLIENT_ID": "test-id", "GOOGLE_CLIENT_SECRET": "test-secret",
            "GOOGLE_MAILBOX_EMAIL": "nationwideport@gmail.com",
            "GOOGLE_REDIRECT_URI": ORIGIN + "/auth/gmail/callback",
        })
        gmail.trusted_origin = ORIGIN
        url, state = gmail.begin(ORIGIN)
        self.assertIn("accounts.google.com", url)
        self.assertTrue(state)
        with self.assertRaises(ValueError):
            gmail.begin("https://evil.test")
        with self.assertRaises(ValueError):
            gmail.begin("http://localhost:8000")


@unittest.skipUnless(importlib.util.find_spec("webauthn"), "optional PORT WebAuthn dependency not installed")
class RealWebAuthnTests(unittest.TestCase):
    def test_actual_signed_registration_and_assertion(self):
        """Software authenticator fixture exercises real RP, origin, challenge and signature checks."""
        import cbor2
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives import hashes
        backend = WebAuthnBackend()
        host = "port.example.test"
        rp_hash = hashlib.sha256(host.encode()).digest()
        key = ec.generate_private_key(ec.SECP256R1())
        public = key.public_key().public_numbers()
        cose_key = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: public.x.to_bytes(32, "big"), -3: public.y.to_bytes(32, "big")})
        cid = b"synthetic-authenticator-credential"
        user = b"synthetic-owner"
        challenge = b"registration-challenge-32-bytes!"
        def client(kind, nonce, origin=ORIGIN):
            return json.dumps({"type": kind, "challenge": encode(nonce), "origin": origin, "crossOrigin": False}, separators=(",", ":")).encode()
        def record(response):
            return {"id": encode(cid), "rawId": encode(cid), "type": "public-key", "response": response}
        options = backend.options("enroll", host, user, challenge, None)
        self.assertEqual(options["authenticatorSelection"]["userVerification"], "required")
        auth_data = rp_hash + b"\x45" + b"\x00"*4 + b"\x00"*16 + len(cid).to_bytes(2,"big") + cid + cose_key
        registration = record({"clientDataJSON":encode(client("webauthn.create", challenge)),
                               "attestationObject":encode(cbor2.dumps({"fmt":"none", "attStmt":{}, "authData":auth_data}))})
        credential = backend.verify("enroll", registration, host, ORIGIN, challenge, None)
        self.assertEqual(credential["id"], encode(cid))
        nonce = b"authentication-challenge-32-bytes"
        options = backend.options("authenticate", host, user, nonce, credential)
        self.assertEqual(options["userVerification"],"required")
        assertion_data = rp_hash + b"\x05" + (1).to_bytes(4, "big")
        raw_client = client("webauthn.get", nonce)
        signature = key.sign(assertion_data + hashlib.sha256(raw_client).digest(), ec.ECDSA(hashes.SHA256()))
        assertion = record({"clientDataJSON":encode(raw_client),"authenticatorData":encode(assertion_data),
                            "signature":encode(signature),"userHandle":None})
        verified = backend.verify("authenticate", assertion, host, ORIGIN, nonce, credential)
        self.assertEqual(verified["sign_count"],1)
        with self.assertRaises(Exception):
            backend.verify("authenticate", assertion, host, "https://other.example.test", nonce, credential)
        with self.assertRaises(Exception):
            backend.verify("authenticate", assertion, host, ORIGIN, b"wrong challenge", credential)
        assertion["response"]["signature"] = encode(b"invalid signature")
        with self.assertRaises(Exception):
            backend.verify("authenticate", assertion, host, ORIGIN, nonce, credential)


if __name__ == "__main__":
    unittest.main()
