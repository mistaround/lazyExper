import base64
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from server.app import create_app
from server.connection import connection, endpoint, manage, write_private
from server.store import Store


class Authentication(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.key = self.directory / "api.key"
        self.store = Store(self.directory / "db.sqlite")
        self.url = "https://memory.example.org"

    def test_require_auth_and_rotation(self):
        with self.assertRaises(FileNotFoundError):
            create_app(self.store, None, public_url=self.url)
        token = "test" * 10
        write_private(self.key, token)
        app = create_app(self.store, None, public_url=self.url)
        with TestClient(app, base_url=self.url) as client:
            for route in (
                "/",
                "/api/projects",
                "/api/storage",
                "/api/inbox",
                "/api/archive",
                "/api/archive/1",
                "/lazyexper/tree.json",
                "/docs",
                "/api/events",
            ):
                self.assertEqual(client.get(route).status_code, 401)
            self.assertEqual(
                client.post(
                    "/api/record", headers={"X-LazyExper": "1"}, json={}
                ).status_code,
                401,
            )
            basic = base64.b64encode(("lazyexper:" + token).encode()).decode()
            self.assertEqual(
                client.get(
                    "/api/storage", headers={"Authorization": "Basic " + basic}
                ).status_code,
                200,
            )
            client.headers["Authorization"] = "Bearer " + token
            self.assertEqual(client.get("/api/projects").status_code, 200)
            self.assertEqual(
                client.get(
                    "/api/projects", headers={"host": "wrong.example.org"}
                ).status_code,
                400,
            )
            manage(["rotate-key", "--data-dir", str(self.directory)])
            self.assertEqual(client.get("/api/projects").status_code, 401)
            client.headers["Authorization"] = "Bearer " + self.key.read_text().strip()
            self.assertEqual(client.get("/api/projects").status_code, 200)
            self.key.chmod(0o644)
            self.assertEqual(client.get("/api/projects").status_code, 503)

    def test_no_plaintext_or_credential_reuse(self):
        for bad in [
            "http://memory.example.org",
            "https://a:b@example.org",
            "https://example.org/path",
            "https://x?key=abc",
            "https://host#secret",
        ]:
            with self.assertRaises(ValueError):
                endpoint(bad)
        profile = self.directory / "profile"
        with (
            patch("server.connection.PROFILE", profile),
            patch.dict(os.environ, {}, clear=True),
        ):
            with (
                patch("server.connection.probe"),
                patch("server.connection.sys.stdin") as stream,
            ):
                stream.isatty.return_value = False
                stream.readline.return_value = "X" * 40
                manage(["login", self.url])
            self.assertEqual(profile.stat().st_mode & 0o777, 0o600)
            self.assertEqual(connection(), (self.url, "X" * 40))
            os.environ["LAZYEXPER_SERVER"] = "https://other.example.org"
            with self.assertRaises(ValueError):
                connection()
            os.environ["LAZYEXPER_SERVER"] = "http://localhost:8080"
            self.assertEqual(connection(), ("http://localhost:8080", None))
            manage(["logout"])
            self.assertFalse(profile.exists())
