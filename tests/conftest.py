"""Isolated environment defaults established before test-module imports."""

import os
import secrets
import tempfile
from pathlib import Path

import pytest

_TEST_ROOT = Path(tempfile.mkdtemp(prefix="sideword-pytest-"))

os.environ.setdefault("SIDEWORD_SECRET_KEY", secrets.token_urlsafe(32))
os.environ.setdefault("SIDEWORD_ADMIN_USERNAME", "admin")
os.environ.setdefault("SIDEWORD_ADMIN_PASSWORD", "adminpass")
os.environ["SIDEWORD_DB_PATH"] = str(_TEST_ROOT / "sideword.sqlite3")
os.environ["SIDEWORD_EXPORTS_DIR"] = str(_TEST_ROOT / "exports")

os.environ["SIDEWORD_REQUIRE_HTTPS"] = "false"
os.environ["SIDEWORD_LOGIN_ATTEMPTS_PER_MINUTE"] = "10000"
os.environ["SIDEWORD_PRIVATE_ADMIN"] = "false"

os.environ["SIDEWORD_MESSAGE_TTL_DAYS"] = "7"


@pytest.fixture(scope="session")
def recovery(tmp_path_factory):
    """A disposable offline recipient for real CMS round-trip tests."""
    import sqlite3
    import subprocess
    from types import SimpleNamespace

    root = tmp_path_factory.mktemp("offline-recipient")
    certificate, key = root / "recipient.pem", root / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:3072", "-nodes",
                    "-subj", "/CN=Disposable test recovery", "-keyout", str(key),
                    "-out", str(certificate)], capture_output=True, check=True)

    def decrypt(path):
        return subprocess.run(["openssl", "cms", "-decrypt", "-binary", "-inform", "DER",
                               "-in", str(path), "-recip", str(certificate), "-inkey", str(key)],
                              capture_output=True, check=True).stdout

    def open_database(path):
        database = sqlite3.connect(":memory:")
        database.deserialize(decrypt(path))
        return database

    return SimpleNamespace(certificate=certificate, decrypt=decrypt, database=open_database)
