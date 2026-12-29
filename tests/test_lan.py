import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server.connection import (
    certificate,
    credentials,
    fingerprint,
    lan_address,
    manage,
    unpack,
)
from server.lan import prepare


class LanTest(unittest.TestCase):
    def test_private_only(self):
        for bad in (
            "0.0.0.0",
            "127.0.0.1",
            "8.8.8.8",
            "169.254.169.254",
            "localhost",
            "10.0.1.1:7380",
        ):
            with self.assertRaises(ValueError):
                lan_address(bad)
        for good in ("192.168.1.9", "172.16.5.4", "10.0.1.9"):
            self.assertEqual(lan_address(good), good)
        with patch("ssl.get_server_certificate") as fetch:
            with self.assertRaises(ValueError):
                unpack("lx1:8.8.8.8:7380:" + "a" * 64 + ":" + "x" * 40)
            fetch.assert_not_called()

    @unittest.skipUnless(shutil.which("openssl"), "needs OpenSSL")
    def test_paired_certificate_and_fingerprint(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        host = "10.0.1.9"
        key = "x" * 40
        (root / "api.key").write_text(key)
        (root / "api.key").chmod(0o600)
        path = prepare(root, host)
        cert = certificate(root, host)
        self.assertNotIn("PRIVATE KEY", cert)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        prepare(root, host)
        self.assertEqual(certificate(root, host), cert)
        self.assertEqual((root / "api.key").read_text(), key)
        code = f"lx1:{host}:7380:{fingerprint(cert)}:{key}"
        profile = root / "client.json"
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("server.connection.PROFILE", profile),
            patch("server.connection.sys.stdin") as stdin,
            patch("server.connection.probe") as probe,
            patch("ssl.get_server_certificate", return_value=cert),
        ):
            stdin.isatty.return_value = False
            stdin.readline.return_value = code.replace(fingerprint(cert), "0" * 64)
            with self.assertRaisesRegex(ValueError, "mismatch"):
                manage(["login"])
            probe.assert_not_called()
            self.assertFalse(profile.exists())
            stdin.readline.return_value = code
            manage(["login"])
            self.assertEqual(credentials(), (f"https://{host}:7380", key, cert))
            probe.assert_called_once_with(*credentials())
            self.assertEqual(profile.stat().st_mode & 0o777, 0o600)
