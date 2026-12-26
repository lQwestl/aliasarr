import asyncio
import base64
import datetime as dt
import hashlib
import json
import os
import time
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from app.services.settings_service import get_or_create_settings, hash_password
from app.services.user_service import ROLE_PRESETS
from app.models.db import AuditLog, NotificationConfig, User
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
        self.token_auth_method = "client_secret_basic"
        self.authorization_query = ""

    def id_token(self):
        now = int(time.time())
        claims = {
            "iss": ISSUER, "sub": self.subject, "aud": "aliasarr",
            "iat": now, "exp": now + 300, "nonce": self.nonce,
        }
        if self.groups is not None:
            claims["groups"] = self.groups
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
            if self.token_auth_method == "client_secret_basic":
                scheme, credentials = request.headers["Authorization"].split(" ", 1)
                self.assertEqual(scheme, "Basic")
                self.assertEqual(base64.b64decode(credentials), b"aliasarr:test-client-secret")
            else:
                self.assertNotIn("Authorization", request.headers)
                self.assertEqual(params["client_id"], ["aliasarr"])
                if self.token_auth_method == "client_secret_post":
                    self.assertEqual(params["client_secret"], ["test-client-secret"])
                else:
                    self.assertNotIn("client_secret", params)
            self.assertEqual(params["code"], ["oidc-code"])
            self.assertEqual(params["redirect_uri"], [APP_URL + CALLBACK_PATH])
            self.assertEqual(b64(hashlib.sha256(params["code_verifier"][0].encode()).digest()), self.challenge)
            return httpx.Response(200, json={
                "access_token": "oidc-access-token", "token_type": "Bearer", "id_token": self.id_token(),
            })
        if request.url.path == "/keys":
            key = self.signing_key.public_key().public_numbers()
            return httpx.Response(200, json={"keys": [{
                "kty": "RSA", "kid": "test-key", "n": jwk_number(key.n), "e": jwk_number(key.e),
            }]})
        self.assertEqual(request.url.path, "/.well-known/openid-configuration")
        return httpx.Response(200, json={
            "issuer": ISSUER,
            "authorization_endpoint": ISSUER + "/auth" + self.authorization_query,
            "token_endpoint": ISSUER + "/token",
            "jwks_uri": ISSUER + "/keys",
            "id_token_signing_alg_values_supported": ["RS256"],
        })

    def run_browser(self, scenario, *, raise_app_exceptions=True):
        from app.main import app

        async def run():
            transport = httpx.ASGITransport(
                app=app, client=("93.184.216.9", 50000), raise_app_exceptions=raise_app_exceptions,
            )
            async with httpx.AsyncClient(transport=transport, base_url=APP_URL) as client:
                return await scenario(client)

        with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", side_effect=self.provider):
            return asyncio.run(run())

    async def callback(self, client, expected_scope=None):
        start = await client.get(LOGIN_PATH)
        self.assertEqual(start.status_code, 302)
        query = parse_qs(urlsplit(start.headers["location"]).query)
        if expected_scope is not None:
            self.assertEqual(query["scope"], [expected_scope])
        self.nonce = query["nonce"][0]
        self.challenge = query["code_challenge"][0]
        return await client.get(CALLBACK_PATH, params={"code": "oidc-code", "state": query["state"][0]})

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

    def test_managed_profile_rejects_local_credentials(self):
        self.add_user("member")

        async def scenario(client):
            self.assertEqual((await self.callback(client)).status_code, 303)
            self.assertTrue((await client.get("/api/v1/auth/me")).json()["oidc_managed"])
            for path, payload in [
                ("2fa/setup", {}),
                ("2fa/confirm", {"secret": "JBSWY3DPEHPK3PXP", "code": "123456"}),
                ("change-password", {"current_password": "old", "new_password": "new-password"}),
            ]:
                response = await client.post("/api/v1/auth/" + path, json=payload, headers={"Origin": APP_URL})
                self.assertEqual(response.status_code, 403)
                self.assertIn("OIDC", response.json()["detail"])

        self.run_browser(scenario)

    def test_denied_callback_shows_browser_error(self):
        async def scenario(client):
            client.headers["Accept"] = "text/html"
            response = await self.callback(client)
            self.assertEqual(response.status_code, 403)
            self.assertIn('href="/"', response.text)
            self.assertEqual(response.headers["cache-control"], "no-store")

        self.run_browser(scenario)

    def test_browser_error_preserves_api_status(self):
        for path in (LOGIN_PATH, CALLBACK_PATH):
            with patch.dict(os.environ, {"ALIASARR_OIDC_CLIENT_ID": ""}):
                api = self.request("GET", path)
                page = self.request("GET", path, headers={"Accept": "text/html,application/xhtml+xml"})
            self.assertGreaterEqual(api.status_code, 400)
            self.assertEqual(page.status_code, api.status_code)
            self.assertIn("application/json", api.headers["content-type"])
            self.assertIn("text/html", page.headers["content-type"])
            self.assertIn('href="/"', page.text)

    def test_removed_group_revokes_existing_sessions_on_next_oidc_login(self):
        self.add_user("member")

        async def scenario(client):
            self.assertEqual((await self.callback(client)).status_code, 303)
            self.assertEqual((await client.get("/api/v1/auth/me")).status_code, 200)
            self.groups = []
            self.assertEqual((await self.callback(client)).status_code, 403)
            self.assertEqual((await client.get("/api/v1/auth/me")).status_code, 401)

        self.run_browser(scenario)

    def test_managed_users_cannot_bypass_oidc_with_old_credentials(self):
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

    def test_api_docs_do_not_embed_an_oidc_managed_users_old_api_key(self):
        user_id = self.add_user("member")
        with self.Session() as db:
            db.get(User, user_id).api_key = "old-local-key"
            db.commit()

        async def scenario(client):
            self.assertEqual((await self.callback(client)).status_code, 303)
            docs = await client.get("/api/docs")
            self.assertEqual(docs.status_code, 200)
            self.assertNotIn("window.__ALIASARR_BOOTSTRAP_KEY__ =", docs.text)

        self.run_browser(scenario)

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

    def test_oidc_session_lifetime_is_capped_at_one_hour(self):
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

    def test_login_page_offers_oidc_only_when_it_is_enabled(self):
        link = f'href="{LOGIN_PATH}"'
        self.assertTrue(link in self.request("GET", "/").text, "The login page must offer OIDC")
        with patch.dict("os.environ", {"ALIASARR_OIDC_ISSUER": ""}):
            self.assertNotIn(link, self.request("GET", "/").text)
            self.assertEqual(self.request("GET", LOGIN_PATH).status_code, 404)

    def test_oidc_button_has_a_generic_default_and_escapes_custom_text(self):
        with patch.dict("os.environ", {"ALIASARR_OIDC_BUTTON_TEXT": ""}):
            self.assertIn(">Войти через OIDC</a>", self.request("GET", "/").text)
        with patch.dict("os.environ", {"ALIASARR_OIDC_BUTTON_TEXT": "Company & <Team>"}):
            response = self.request("GET", "/")
            self.assertIn(f'href="{LOGIN_PATH}">Company &amp; &lt;Team&gt;</a>', response.text)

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

    def test_oidc_identity_cannot_log_into_the_local_owner_account(self):
        async def scenario(client):
            self.assertEqual((await self.callback(client)).status_code, 403)
            self.assertIsNone(client.cookies.get("aliasarr_session"))

        with patch.dict("os.environ", {"ALIASARR_OIDC_USERS": '{"member-sub":"admin"}'}):
            self.run_browser(scenario)

    def test_explicit_oidc_owner_subject_has_the_local_owners_permissions(self):
        self.subject = "owner-sub"
        self.groups = ["media-admins"]

        async def scenario(client):
            self.assertEqual((await self.callback(client)).status_code, 303)
            response = await client.get("/api/v1/auth/me")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["username"], "admin")
            self.assertIs(response.json()["is_owner"], True)
            self.assertIs(response.json()["owner_operations_allowed"], True)
            missing_backup = await client.get("/api/v1/backups/fixture-missing.zip/download")
            self.assertEqual(missing_backup.status_code, 404)

        with patch.dict("os.environ", {"ALIASARR_OIDC_OWNER_SUB": "owner-sub"}):
            self.run_browser(scenario)

    def test_owner_losing_the_admin_group_revokes_only_oidc_sessions(self):
        self.subject = "owner-sub"
        self.groups = ["media-admins"]

        async def scenario(client):
            credentials = {"username": "admin", "password": OWNER_PASSWORD}
            local = await client.post("/api/v1/auth/login", json=credentials)
            self.assertEqual(local.status_code, 200)
            self.assertEqual((await self.callback(client)).status_code, 303)

            self.groups = ["media-users"]
            self.assertEqual((await self.callback(client)).status_code, 403)
            self.assertEqual((await client.get("/api/v1/auth/me")).status_code, 401)

            client.cookies.clear()
            recovery = await client.get("/api/v1/auth/me", headers={"Authorization": "Bearer " + local.json()["token"]})
            self.assertEqual(recovery.status_code, 200)
            self.assertIs(recovery.json()["is_owner"], True)

        with patch.dict("os.environ", {"ALIASARR_OIDC_OWNER_SUB": "owner-sub"}):
            self.run_browser(scenario)

    def test_owner_binding_works_without_groups_or_ordinary_user_mappings(self):
        self.subject = "owner-sub"
        self.groups = None

        async def scenario(client):
            self.assertEqual((await self.callback(client, expected_scope="openid")).status_code, 303)
            me = await client.get("/api/v1/auth/me")
            self.assertEqual(me.status_code, 200)
            self.assertTrue(me.json()["is_owner"])
            with patch.dict("os.environ", {"ALIASARR_OIDC_OWNER_SUB": "new-owner-sub"}):
                self.assertEqual((await client.get("/api/v1/auth/me")).status_code, 401)

        with patch.dict("os.environ", {"ALIASARR_OIDC_OWNER_SUB": "owner-sub", "ALIASARR_OIDC_GROUP_ROLES": "{}"}):
            os.environ.pop("ALIASARR_OIDC_USERS", None)
            self.run_browser(scenario)

    def test_owner_subject_cannot_also_be_bound_to_an_ordinary_account(self):
        async def scenario(client):
            response = await client.get(LOGIN_PATH)
            self.assertEqual(response.status_code, 503)
            self.assertIn("ALIASARR_OIDC_USERS", response.json()["detail"])

        with patch.dict("os.environ", {
            "ALIASARR_OIDC_OWNER_SUB": "owner-sub",
            "ALIASARR_OIDC_USERS": '{"owner-sub":"member"}',
        }):
            self.run_browser(scenario)

    def test_provider_without_groups_uses_the_existing_local_role(self):
        self.add_user("member", permissions=dict(ROLE_PRESETS["viewer"]["permissions"]))
        self.groups = None

        async def scenario(client):
            self.assertEqual((await self.callback(client)).status_code, 303)
            me = await client.get("/api/v1/auth/me")
            self.assertEqual(me.json()["role"], "viewer")
            start = await client.get(LOGIN_PATH)
            self.assertEqual(parse_qs(urlsplit(start.headers["location"]).query)["scope"], ["openid"])

        with patch.dict("os.environ", {"ALIASARR_OIDC_GROUP_ROLES": "{}"}):
            self.run_browser(scenario)

    def test_provider_specific_scope_claim_and_token_auth(self):
        self.add_user("member")
        self.groups = None
        self.claim_overrides = {"app_roles": ["media-users"]}

        async def scenario(client):
            response = await self.callback(client, expected_scope="openid profile")
            self.assertEqual(response.status_code, 303)
            self.assertEqual((await client.get("/api/v1/auth/me")).json()["role"], "user")

        for method, secret in (("client_secret_post", "test-client-secret"), ("none", "")):
            with self.subTest(method=method):
                self.token_auth_method = method
                with patch.dict("os.environ", {
                    "ALIASARR_OIDC_SCOPES": "profile",
                    "ALIASARR_OIDC_GROUPS_CLAIM": "app_roles",
                    "ALIASARR_OIDC_TOKEN_AUTH_METHOD": method,
                    "ALIASARR_OIDC_CLIENT_SECRET": secret,
                }):
                    self.run_browser(scenario)

    def test_changing_the_issuer_or_subject_invalidates_an_oidc_session(self):
        self.add_user("member")

        async def scenario(client):
            self.assertEqual((await self.callback(client)).status_code, 303)
            self.assertEqual((await client.get("/api/v1/auth/me")).status_code, 200)
            with patch.dict("os.environ", replacement):
                self.assertEqual((await client.get("/api/v1/auth/me")).status_code, 401)
            # Rollback of the configuration must not revive a revoked session.
            clock_after_cache_expiry = time.time() + 60
            with patch("app.auth.time", SimpleNamespace(time=lambda: clock_after_cache_expiry)):
                self.assertEqual((await client.get("/api/v1/auth/me")).status_code, 401)

        for replacement in (
            {"ALIASARR_OIDC_ISSUER": ISSUER + "/another-tenant"},
            {"ALIASARR_OIDC_USERS": '{"new-member-sub":"member"}'},
        ):
            with self.subTest(replacement=replacement):
                self.run_browser(scenario)

    def test_invalid_oidc_user_map_reports_configuration_error_and_allows_owner_recovery(self):
        self.add_user("member")

        async def scenario(client):
            self.assertEqual((await self.callback(client)).status_code, 303)
            with patch.dict("os.environ", {"ALIASARR_OIDC_USERS": "{invalid"}):
                for path in ("/api/v1/auth/me", LOGIN_PATH):
                    with self.subTest(path=path):
                        response = await client.get(path)
                        self.assertEqual(response.status_code, 503)
                        self.assertIn("ALIASARR_OIDC_USERS", response.json()["detail"])

                credentials = {"username": "admin", "password": OWNER_PASSWORD}
                self.assertEqual((await client.post("/api/v1/auth/login", json=credentials)).status_code, 200)
                owner = await client.get("/api/v1/auth/me")
                self.assertTrue(owner.json()["is_owner"])

        self.run_browser(scenario, raise_app_exceptions=False)

    def test_provider_authorization_endpoint_may_have_a_query(self):
        self.authorization_query = "?policy=sign-in"

        async def scenario(client):
            response = await client.get(LOGIN_PATH)
            self.assertEqual(response.status_code, 302)
            query = parse_qs(urlsplit(response.headers["location"]).query)
            self.assertEqual(query["policy"], ["sign-in"])

        with patch.dict("os.environ", {"ALIASARR_OIDC_CLIENT_ID": "policy-client"}):
            self.run_browser(scenario)

    def test_verified_oidc_groups_set_the_local_role(self):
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
                with self.Session() as db:
                    entry = db.query(AuditLog).filter_by(action="auth.login", username=username).one()
                    self.assertEqual(entry.user_id, db.query(User).filter_by(username=username).one().id)
                    self.assertIn("OIDC", entry.description)

    def test_oidc_requires_owner_for_account_changes_and_backup_transfers(self):
        self.add_user("media-admin")
        self.subject = "admin-sub"
        self.groups = ["media-admins"]
        requests = (
            ("POST", "/api/v1/users", {"json": {"username": " ", "password": "fixture-password"}}, 400),
            ("PUT", "/api/v1/users/999", {"json": {}}, 404),
            ("DELETE", "/api/v1/users/999", {}, 404),
            ("POST", "/api/v1/users/999/reset-password", {"json": {"new_password": "fixture-password"}}, 404),
            ("POST", "/api/v1/users/999/avatar", {"json": {}}, 404),
            ("POST", "/api/v1/users/999/2fa/setup", {}, 404),
            ("POST", "/api/v1/users/999/2fa/confirm", {"json": {"secret": "fixture", "code": "000000"}}, 404),
            ("POST", "/api/v1/users/999/2fa/reset", {}, 404),
            ("GET", "/api/v1/backups/fixture-missing.zip/download", {}, 404),
            ("POST", "/api/v1/backups/restore-existing", {"json": {"name": "fixture-missing.zip"}}, 404),
            ("POST", "/api/v1/backups/restore", {"files": {"file": ("fixture.zip", b"invalid zip")}}, 400),
        )

        async def check(client, *, allowed):
            for method, path, payload, handler_status in requests:
                with self.subTest(method=method, path=path, allowed=allowed):
                    response = await client.request(method, path, **payload)
                    self.assertEqual(response.status_code, handler_status if allowed else 403)

        async def scenario(client):
            self.assertEqual((await self.callback(client)).status_code, 303)
            await check(client, allowed=False)
            identity = (await client.get("/api/v1/auth/me")).json()
            self.assertIs(identity.get("owner_operations_allowed"), False)

            credentials = {"username": "admin", "password": OWNER_PASSWORD}
            self.assertEqual((await client.post("/api/v1/auth/login", json=credentials)).status_code, 200)
            identity = (await client.get("/api/v1/auth/me")).json()
            self.assertIs(identity.get("owner_operations_allowed"), True)
            await check(client, allowed=True)

            with patch.dict("os.environ", {"ALIASARR_OIDC_ISSUER": ""}):
                credentials = {"username": "media-admin", "password": "user-password-1"}
                self.assertEqual((await client.post("/api/v1/auth/login", json=credentials)).status_code, 200)
                await check(client, allowed=True)

        self.run_browser(scenario)

    def test_oidc_only_owner_can_manage_or_test_script_notifications(self):
        self.add_user("media-admin")
        self.subject = "admin-sub"
        self.groups = ["media-admins"]
        with self.Session() as db:
            config = NotificationConfig(name="Stored script fixture", type="ScRiPt", settings={})
            db.add(config)
            db.commit()
            stored = f"/api/v1/notifications/{config.id}"
        script = {"type": "script", "name": "Script fixture", "settings": {}}
        mixed_case_script = {**script, "type": "ScRiPt"}
        webhook = {"type": "webhook", "name": "Webhook fixture", "settings": {}}

        async def scenario(client):
            self.assertEqual((await self.callback(client)).status_code, 303)
            webhook_response = await client.post("/api/v1/notifications", json=webhook)
            self.assertEqual(webhook_response.status_code, 201)
            webhook_path = f"/api/v1/notifications/{webhook_response.json()['id']}"
            for method, path, payload in (
                ("POST", "/api/v1/notifications", script),
                ("POST", "/api/v1/notifications", mixed_case_script),
                ("POST", "/api/v1/notifications/test", script),
                ("POST", "/api/v1/notifications/test", mixed_case_script),
                ("POST", f"{stored}/test", None),
                ("PUT", stored, webhook),
                ("PUT", webhook_path, mixed_case_script),
                ("DELETE", stored, None),
            ):
                with self.subTest(method=method, path=path):
                    self.assertEqual((await client.request(method, path, json=payload)).status_code, 403)

            listing = await client.get("/api/v1/notifications")
            self.assertEqual([row["type"] for row in listing.json()], ["webhook"])

            credentials = {"username": "admin", "password": OWNER_PASSWORD}
            self.assertEqual((await client.post("/api/v1/auth/login", json=credentials)).status_code, 200)
            self.assertEqual((await client.post("/api/v1/notifications", json=script)).status_code, 201)

        self.run_browser(scenario)

    def test_oidc_rejects_a_short_shared_session_secret(self):
        with patch.dict("os.environ", {"ALIASARR_OIDC_SESSION_SECRET": "short"}):
            response = self.request("GET", LOGIN_PATH)
        self.assertEqual(response.status_code, 503)
        self.assertIn("ALIASARR_OIDC_SESSION_SECRET", response.json()["detail"])

    def test_oidc_login_redirects_to_the_provider_with_pkce_and_browser_state(self):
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
