from PyQt5.QtWidgets import QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout

from .. import sqlgen as g
from ..catalog import Catalog
from ..errors import AppError
from .widgets import small_button


# Добавление строки в любую таблицу по её структуре
class RowDialog(QDialog):
    def __init__(self, db, table, parent=None):
        super().__init__(parent)
        self.db = db
        self.table = table
        catalog = Catalog(db)
        self.setWindowTitle(f"Новая строка: {table}")
        self.setModal(True)
        self.setMinimumWidth(520)
        types = {name: kind for name, kind, _, _ in catalog.types()}
        form = QFormLayout()
        self.inputs = {}
        for name, typ, nullable, default in catalog.columns(table):
            if types.get(typ) == "ENUM":
                w = QComboBox()
                w.addItem("")
                w.addItems(catalog.enum_labels(typ))
            else:
                w = QLineEdit()
                if types.get(typ) == "COMPOSITE":
                    w.setPlaceholderText("(" + ",".join(f for f, _ in catalog.fields(typ)) + ")")
                elif typ.endswith("[]"):
                    w.setPlaceholderText("{значение1,значение2}")
                elif default:
                    w.setPlaceholderText(f"пусто — по умолчанию: {default}")
            form.addRow(f"{name}  [{typ}]{'' if nullable else ' *'}", w)
            self.inputs[name] = w
        save = QPushButton("Добавить")
        save.clicked.connect(self.save)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(small_button("Отмена", self.reject))
        buttons.addWidget(save)
        note = QLabel("Пустые поля не передаются: сработает DEFAULT или NULL. * — NOT NULL.")
        note.setObjectName("subtitle")
        lay = QVBoxLayout(self)
        lay.addWidget(note)
        lay.addLayout(form)
        lay.addLayout(buttons)

    def save(self):
        values = {k: (w.currentText() if isinstance(w, QComboBox) else w.text()) for k, w in self.inputs.items()}
        try:
            self.db.modify(g.insert_row(self.table, values), label=f"INSERT {self.table}")
        except AppError as e:
            QMessageBox.critical(self, "Строка не добавлена (ROLLBACK)", str(e))
            return
        self.accept()
