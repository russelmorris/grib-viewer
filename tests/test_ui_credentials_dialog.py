"""Test CredentialsDialog logic — save path, validation, prefill from keyring."""

from __future__ import annotations

import os

import keyring
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from weather4d import config
from weather4d.ui.credentials_dialog import CredentialsDialog


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def memory_keyring():
    class MemoryBackend(keyring.backend.KeyringBackend):
        priority = 1
        def __init__(self) -> None:
            self._store: dict[tuple[str, str], str] = {}
        def set_password(self, service: str, user: str, pw: str) -> None:
            self._store[(service, user)] = pw
        def get_password(self, service: str, user: str) -> str | None:
            return self._store.get((service, user))
        def delete_password(self, service: str, user: str) -> None:
            self._store.pop((service, user), None)
    original = keyring.get_keyring()
    keyring.set_keyring(MemoryBackend())
    yield
    keyring.set_keyring(original)


def test_dialog_prefills_existing_credentials(qt_app, memory_keyring) -> None:
    config.set_cmems_credentials("alice", "secret")
    dlg = CredentialsDialog()
    assert dlg.user.text() == "alice"
    assert dlg.pw.text() == "secret"


def test_dialog_save_writes_to_keyring(qt_app, memory_keyring) -> None:
    dlg = CredentialsDialog()
    dlg.user.setText("bob")
    dlg.pw.setText("hunter2")
    dlg._save()
    assert config.get_cmems_credentials() == ("bob", "hunter2")


def test_dialog_rejects_empty_username(qt_app, memory_keyring) -> None:
    dlg = CredentialsDialog()
    dlg.user.setText("")
    dlg.pw.setText("hunter2")
    dlg._save()
    # Dialog should NOT have closed; error label is visible
    assert dlg.error_label.isVisible()
    assert "non-empty" in dlg.error_label.text()
    assert config.get_cmems_credentials() is None


def test_dialog_rejects_empty_password(qt_app, memory_keyring) -> None:
    dlg = CredentialsDialog()
    dlg.user.setText("user")
    dlg.pw.setText("")
    dlg._save()
    assert dlg.error_label.isVisible()
    assert config.get_cmems_credentials() is None


def test_dialog_strips_username_whitespace(qt_app, memory_keyring) -> None:
    dlg = CredentialsDialog()
    dlg.user.setText("  alice  ")
    dlg.pw.setText("hunter2")
    dlg._save()
    creds = config.get_cmems_credentials()
    assert creds is not None
    assert creds[0] == "alice"  # whitespace stripped
