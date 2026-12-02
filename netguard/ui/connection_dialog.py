from PyQt5.QtWidgets import QCheckBox, QDialog, QFormLayout, QHBoxLayout, QLineEdit, QPushButton, QSpinBox, QVBoxLayout

from ..config import ConnectionSettings


# Окно параметров подключения
class ConnectionDialog(QDialog):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Подключение к PostgreSQL")
        self.setModal(True)
        self.setMinimumWidth(380)
        self.host = QLineEdit(settings.host)
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(settings.port)
        self.dbname = QLineEdit(settings.dbname)
        self.user = QLineEdit(settings.user)
        self.password = QLineEdit(settings.password)
        self.password.setEchoMode(QLineEdit.Password)
        self.remember = QCheckBox("Запомнить в settings.json")
        self.remember.setChecked(True)
        form = QFormLayout()
        form.addRow("Сервер", self.host)
        form.addRow("Порт", self.port)
        form.addRow("База данных", self.dbname)
        form.addRow("Пользователь", self.user)
        form.addRow("Пароль", self.password)
        form.addRow("", self.remember)
        ok = QPushButton("Подключиться")
        ok.clicked.connect(self.accept)
        cancel = QPushButton("Отмена")
        cancel.setObjectName("secondary")
        cancel.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(ok)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(buttons)

    def settings(self):
        return ConnectionSettings(self.host.text().strip(), self.port.value(), self.dbname.text().strip(),
                                  self.user.text().strip(), self.password.text())
