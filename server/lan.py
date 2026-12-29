"""Private IPv4 HTTPS listener. The certificate stays local to this installation."""

import os
import ssl
import subprocess
import tempfile
from pathlib import Path

from .connection import key_at, lan_address, manage


def prepare(directory, host):
    lan_address(host)
    if not (directory / "api.key").exists():
        manage(["init", "--data-dir", str(directory)])
    key_at(directory / "api.key")
    path = directory / ("lan-" + host + ".pem")
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            key = Path(tmp) / "key"
            cert = Path(tmp) / "cert"
            subprocess.run(
                [
                    "openssl",
                    "req",
                    "-x509",
                    "-newkey",
                    "ec",
                    "-pkeyopt",
                    "ec_paramgen_curve:prime256v1",
                    "-nodes",
                    "-days",
                    "365",
                    "-subj",
                    "/CN=" + host,
                    "-addext",
                    "subjectAltName=IP:" + host,
                    "-addext",
                    "basicConstraints=critical,CA:FALSE",
                    "-addext",
                    "extendedKeyUsage=serverAuth",
                    "-keyout",
                    str(key),
                    "-out",
                    str(cert),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            bundle = Path(tmp) / "tls.pem"
            with bundle.open("xb") as out:
                os.fchmod(out.fileno(), 0o600)
                out.write(cert.read_bytes() + key.read_bytes())
            os.link(bundle, path)
    if path.stat().st_mode & 0o077:
        raise ValueError("LAN TLS file must be private (chmod 600)")
    ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(path)
    return path
