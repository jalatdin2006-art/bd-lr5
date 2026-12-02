from datetime import datetime

from PyQt5.QtWidgets import (
    QButtonGroup, QCheckBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QRadioButton, QVBoxLayout,
)

from .. import sqlgen as g
from ..errors import AppError
from .widgets import small_button, sql_view


def stamp(action):
    return f"{action} {datetime.now():%d.%m.%Y %H:%M}"


# Сохранение запроса как VIEW или MATERIALIZED VIEW
class SaveViewDialog(QDialog):
    def __init__(self, db, query, parent=None):
        super().__init__(parent)
        self.db = db
        self.query = query
        self.setWindowTitle("Сохранить запрос как представление")
        self.setModal(True)
        self.resize(760, 520)
        self.name = QLineEdit("v_report")
        self.plain = QRadioButton("VIEW — запрос выполняется при каждом обращении, данные всегда свежие")
        self.material = QRadioButton("MATERIALIZED VIEW — результат сохраняется, обновляется командой REFRESH")
        self.plain.setChecked(True)
        kinds = QButtonGroup(self)
        kinds.addButton(self.plain)
        kinds.addButton(self.material)
        self.replace = QCheckBox("заменить существующее VIEW с таким именем (CREATE OR REPLACE)")
        self.with_data = QCheckBox("сразу заполнить данными (WITH DATA)")
        self.with_data.setChecked(True)
        self.preview = sql_view(220)
        for w in (self.plain, self.material, self.replace, self.with_data):
            w.toggled.connect(self.update_preview)
        self.name.textChanged.connect(self.update_preview)
        form = QFormLayout()
        form.addRow("Имя", self.name)
        form.addRow(self.plain)
        form.addRow(self.material)
        form.addRow(self.replace)
        form.addRow(self.with_data)
        create = QPushButton("Сохранить")
        create.clicked.connect(self.create)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(small_button("Отмена", self.reject))
        buttons.addWidget(create)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(QLabel("Будет выполнено:"))
        lay.addWidget(self.preview, 1)
        lay.addLayout(buttons)
        self.update_preview()

    def kind(self):
        return "VIEW" if self.plain.isChecked() else "MATERIALIZED"

    def statements(self):
        kind = self.kind()
        create = g.create_view(self.name.text(), kind, self.query, self.replace.isChecked(), self.with_data.isChecked())
        note = "создано" if kind == "VIEW" or self.with_data.isChecked() else "создано без данных"
        return [create, g.comment_view(self.name.text().strip(), kind, stamp(note))]

    def update_preview(self, *_):
        self.replace.setEnabled(self.plain.isChecked())
        self.with_data.setEnabled(self.material.isChecked())
        try:
            self.preview.setPlainText(";\n".join(self.db.render(st) for st in self.statements()))
        except AppError as e:
            self.preview.setPlainText(f"-- {e}")

    def create(self):
        try:
            self.db.run_batch(self.statements())
        except AppError as e:
            QMessageBox.critical(self, "Представление не создано", str(e))
            return
        QMessageBox.information(self, "Готово", f"Представление «{self.name.text().strip()}» сохранено. "
                                                "Управлять им можно в окне «Представления».")
        self.accept()
