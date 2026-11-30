import asyncio
import base64
import datetime as dt
import hashlib
import json
import time
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from app.services.settings_service import get_or_create_settings, hash_password
from app.models.db import User
from test_http_auth_integration import OWNER_PASSWORD, _AppCase


ISSUER = "https://testserver"
APP_URL = "https://aliasarr.example.test"
LOGIN_PATH = "/api/v1/auth/oidc/login"
CALLBACK_PATH = "/api/v1/auth/oidc/callback"
OIDC_ENV = {
    "ALIASARR_OIDC_ISSUER": ISSUER,
    "ALIASARR_OIDC_CLIENT_ID": "aliasarr",
    "ALIASARR_OIDC_CLIENT_SECRET": "test-client-secret",
    "ALIASARR_OIDC_REDIRECT_URI": APP_URL + CALLBACK_PATH,
    "ALIASARR_OIDC_USERS": '{"member-sub":"member","admin-sub":"media-admin"}',
    "ALIASARR_OIDC_GROUP_ROLES": '{"media-users":"user","media-admins":"admin"}',
}


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def jwk_number(number):
    return b64(number.to_bytes((number.bit_length() + 7) // 8, "big"))


class TestOidcAuth(_AppCase):
    local_bypass = False

    @classmethod
    def setUpClass(cls):
        cls.signing_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        super().setUp()
        env_patch = patch.dict("os.environ", OIDC_ENV)
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.subject = "member-sub"
        self.groups = ["media-users"]
        self.claim_overrides = {}
        self.tamper_signature = False

    def id_token(self):
        now = int(time.time())
        claims = {
            "iss": ISSUER, "sub": self.subject, "aud": "aliasarr",
            "iat": now, "exp": now + 300, "nonce": self.nonce, "groups": self.groups,
        }
        claims.update(self.claim_overrides)
        header = b64(b'{"alg":"RS256","kid":"test-key"}')
        message = f"{header}.{b64(json.dumps(claims).encode())}"
        signature = self.signing_key.sign(message.encode(), padding.PKCS1v15(), hashes.SHA256())
        if self.tamper_signature:
            signature = bytes([signature[0] ^ 1]) + signature[1:]
        return f"{message}.{b64(signature)}"

    async def provider(self, request):
        self.assertEqual(request.url.host, urlsplit(ISSUER).hostname)
        if request.url.path == "/token":
            params = parse_qs(request.content.decode())
            self.assertEqual(params["code"], ["dex-code"])
            self.assertEqual(params["redirect_uri"], [APP_URL + CALLBACK_PATH])
            self.assertEqual(b64(hashlib.sha256(params["code_verifier"][0].encode()).digest()), self.challenge)
            return httpx.Response(200, json={
                "access_token": "dex-access-token", "token_type": "Bearer", "id_token": self.id_token(),
            })
        if request.url.path == "/keys":
            key = self.signing_key.public_key().public_numbers()
            return httpx.Response(200, json={"keys": [{
                "kty": "RSA", "kid": "test-key", "n": jwk_number(key.n), "e": jwk_number(key.e),
            }]})
        self.assertEqual(request.url.path, "/.well-known/openid-configuration")
        return httpx.Response(200, json={
            "issuer": ISSUER,
            "authorization_endpoint": ISSUER + "/auth",
            "token_endpoint": ISSUER + "/token",
            "jwks_uri": ISSUER + "/keys",
            "id_token_signing_alg_values_supported": ["RS256"],
        })

    def run_browser(self, scenario):
        from app.main import app

        async def run():
            transport = httpx.ASGITransport(app=app, client=("93.184.216.9", 50000))
            async with httpx.AsyncClient(transport=transport, base_url=APP_URL) as client:
                return await scenario(client)

        with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", side_effect=self.provider):
            return asyncio.run(run())

    async def callback(self, client):
        start = await client.get(LOGIN_PATH)
        self.assertEqual(start.status_code, 302)
        query = parse_qs(urlsplit(start.headers["location"]).query)
        self.nonce = query["nonce"][0]
        self.challenge = query["code_challenge"][0]
        return await client.get(CALLBACK_PATH, params={"code": "dex-code", "state": query["state"][0]})

    def test_oidc_requires_a_session_even_with_old_anonymous_owner_settings(self):
        for login_enabled in (False, True):
            with self.subTest(login_enabled=login_enabled):
                with self.Session() as db:
                    settings = get_or_create_settings(db)
                    settings.login_enabled = login_enabled
                    settings.auth_disabled_for_local_addresses = True
                    db.commit()

                self.assertEqual(self.request("GET", "/api/v1/auth/me").status_code, 401)
                status = self.request("GET", "/api/v1/auth/status").json()
                self.assertTrue(status["login_required"])
                self.assertFalse(status["authenticated"])
                self.assertTrue(status["oidc_enabled"])
                root = self.request("GET", "/")
                self.assertEqual(root.status_code, 200)
                self.assertNotIn(self.api_key, root.text)

    def test_removed_group_revokes_existing_sessions_on_next_dex_login(self):
        self.add_user("member")

        async def scenario(client):
            self.assertEqual((await self.callback(client)).status_code, 303)
            self.assertEqual((await client.get("/api/v1/auth/me")).status_code, 200)
            self.groups = []
            self.assertEqual((await self.callback(client)).status_code, 403)
            self.assertEqual((await client.get("/api/v1/auth/me")).status_code, 401)

        self.run_browser(scenario)

    def test_managed_users_cannot_bypass_dex_with_old_credentials(self):
        user_id = self.add_user("member", is_admin=True)
        with self.Session() as db:
            db.get(User, user_id).api_key = "existing-local-key"
            db.commit()
        with patch.dict("os.environ", {"ALIASARR_OIDC_ISSUER": ""}):
            local = self.login("member", "user-password-1")
            self.assertEqual(local.status_code, 200)
        token = local.json()["token"]

        with self.subTest(credential="password"):
            self.assertEqual(self.login("member", "user-password-1").status_code, 401)
        with self.subTest(credential="previous password session"):
            response = self.request("GET", "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
            self.assertEqual(response.status_code, 401)
        with self.subTest(credential="previous API key"):
            response = self.request("GET", "/api/v1/auth/me", headers={"X-Api-Key": "existing-local-key"})
            self.assertEqual(response.status_code, 403)
        self.assertEqual(self.login("admin", OWNER_PASSWORD).status_code, 200)

    def test_oidc_recovery_rejects_the_factory_owner_password(self):
        with self.Session() as db:
            owner = db.query(User).filter_by(is_owner=True).one()
            owner.password_hash = hash_password("admin")
            db.commit()
        self.assertEqual(self.login("admin", "admin").status_code, 401)

    def test_oidc_does_not_bypass_aliasarr_totp_policy(self):
        user_id = self.add_user("member")
        for personal, enforced in ((True, False), (False, True)):
            with self.subTest(personal=personal, enforced=enforced):
                with self.Session() as db:
                    db.get(User, user_id).totp_enabled = personal
                    settings = get_or_create_settings(db)
                    settings.totp_2fa_enabled = enforced
                    settings.totp_2fa_policy = "enforce_all"
                    db.commit()

                async def scenario(client):
                    self.assertEqual((await self.callback(client)).status_code, 403)
                    self.assertIsNone(client.cookies.get("aliasarr_session"))

                self.run_browser(scenario)

    def test_dex_session_lifetime_is_capped_at_one_hour(self):
        self.add_user("member")

        class OneHourLater(dt.datetime):
            @classmethod
            def utcnow(cls):
                return dt.datetime.utcnow() + dt.timedelta(hours=1, seconds=1)

        async def scenario(client):
            response = await self.callback(client)
            self.assertEqual(response.status_code, 303)
            cookie = next(part for part in response.headers.get_list("set-cookie") if part.startswith("aliasarr_session="))
            self.assertIn("Max-Age=3600", cookie)
            self.assertIn("Secure", cookie)
            self.assertEqual((await client.get("/api/v1/auth/me")).status_code, 200)
            with patch("app.auth.dt", SimpleNamespace(datetime=OneHourLater)):
                self.assertEqual((await client.get("/api/v1/auth/me")).status_code, 401)

        self.run_browser(scenario)

    def test_login_page_offers_dex_only_when_oidc_is_enabled(self):
        link = f'href="{LOGIN_PATH}"'
        self.assertTrue(link in self.request("GET", "/").text, "The login page must link to Dex")
        with patch.dict("os.environ", {"ALIASARR_OIDC_ISSUER": ""}):
            self.assertNotIn(link, self.request("GET", "/").text)
            self.assertEqual(self.request("GET", LOGIN_PATH).status_code, 404)

    def test_callback_requires_state_bound_to_the_browser(self):
        async def scenario(client):
            start = await client.get(LOGIN_PATH)
            self.assertEqual(start.status_code, 302)
            response = await client.get(CALLBACK_PATH, params={"code": "unused", "state": "wrong"})
            self.assertEqual(response.status_code, 401)
            self.assertIsNone(client.cookies.get("aliasarr_session"))

        self.run_browser(scenario)

    def test_untrusted_or_expired_id_tokens_cannot_create_sessions(self):
        self.add_user("member")
        now = int(time.time())
        for label, overrides in (
            ("issuer", {"iss": "https://wrong.example"}),
            ("audience", {"aud": "other-client"}),
            ("nonce", {"nonce": "wrong"}),
            ("expired", {"iat": now - 600, "exp": now - 120}),
            ("signature", {}),
        ):
            with self.subTest(label=label):
                self.claim_overrides = overrides
                self.tamper_signature = label == "signature"

                async def scenario(client):
                    self.assertEqual((await self.callback(client)).status_code, 401)
                    self.assertIsNone(client.cookies.get("aliasarr_session"))

                self.run_browser(scenario)

    def test_dex_identity_cannot_log_into_the_local_owner_account(self):
        async def scenario(client):
            self.assertEqual((await self.callback(client)).status_code, 403)
            self.assertIsNone(client.cookies.get("aliasarr_session"))

        with patch.dict("os.environ", {"ALIASARR_OIDC_USERS": '{"member-sub":"admin"}'}):
            self.run_browser(scenario)

    def test_signed_dex_identity_receives_matching_local_role(self):
        self.add_user("member")
        self.add_user("media-admin")
        for subject, groups, username, role in (
            ("member-sub", ["media-users"], "member", "user"),
            ("admin-sub", ["media-users", "media-admins"], "media-admin", "admin"),
        ):
            with self.subTest(role=role):
                self.subject = subject
                self.groups = groups

                async def scenario(client):
                    response = await self.callback(client)
                    self.assertEqual(response.status_code, 303)
                    self.assertEqual(response.headers["location"], "/")
                    me = await client.get("/api/v1/auth/me")
                    self.assertEqual(me.status_code, 200)
                    self.assertEqual(me.json()["username"], username)
                    self.assertEqual(me.json()["role"], role)
                    self.assertFalse(me.json()["is_owner"])
                    users = await client.get("/api/v1/users")
                    self.assertEqual(users.status_code, 200 if role == "admin" else 403)

                self.run_browser(scenario)

    def test_oidc_login_redirects_to_dex_with_pkce_and_browser_state(self):
        async def scenario(client):
            response = await client.get(LOGIN_PATH)
            self.assertEqual(response.status_code, 302)
            location = urlsplit(response.headers["location"])
            self.assertEqual(f"{location.scheme}://{location.netloc}{location.path}", ISSUER + "/auth")
            query = parse_qs(location.query)
            self.assertEqual(query["redirect_uri"], [APP_URL + CALLBACK_PATH])
            self.assertEqual(query["client_id"], ["aliasarr"])
            self.assertEqual(set(query["scope"][0].split()), {"openid", "groups"})
            self.assertEqual(query["code_challenge_method"], ["S256"])
            self.assertTrue(query["state"][0])
            self.assertTrue(query["nonce"][0])
            cookie = response.headers["set-cookie"].lower()
            self.assertIn("__host-aliasarr_oidc=", cookie)
            self.assertIn("secure", cookie)
            self.assertIn("httponly", cookie)
            self.assertIn("samesite=lax", cookie)

        self.run_browser(scenario)
