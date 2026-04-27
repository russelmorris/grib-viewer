"""Modal dialog to set CMEMS username/password into the OS keyring."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
)

from .. import config


class CredentialsDialog(QDialog):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Copernicus Marine credentials")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            "Enter your Copernicus Marine username and password.\n"
            "Stored in the OS keyring; never written to disk."
        ))
        form = QFormLayout()
        self.user = QLineEdit()
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.EchoMode.Password)
        existing = config.get_cmems_credentials()
        if existing:
            self.user.setText(existing[0])
            self.pw.setText(existing[1])
        form.addRow("Username", self.user)
        form.addRow("Password", self.pw)
        layout.addLayout(form)

        self.error_label = QLabel("")
        self.error_label.setStyleSheet("color: #c0392b;")
        self.error_label.setVisible(False)
        layout.addWidget(self.error_label)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _save(self) -> None:
        u = self.user.text().strip()
        p = self.pw.text()
        try:
            config.set_cmems_credentials(u, p)
        except ValueError as e:
            self.error_label.setText(str(e))
            if not self.isVisible():
                self.show()
            self.error_label.setVisible(True)
            return
        self.accept()
