from PyQt5.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QRadioButton, QVBoxLayout,
)

from .. import sqlgen as g
from ..catalog import Catalog
from ..errors import AppError
from .widgets import show_row, small_button, sql_view

NONE = "—"


# Условие WHERE с вложенным запросом
class SubqueryDialog(QDialog):
    def __init__(self, db, outer_table, parent=None):
        super().__init__(parent)
        self.db = db
        self.catalog = Catalog(db)
        self.outer_table = outer_table
        self.result = None
        self.setWindowTitle("Условие с подзапросом")
        self.setModal(True)
        self.resize(820, 640)

        kinds = QGroupBox("Вид условия")
        kl = QVBoxLayout(kinds)
        self.kind_group = QButtonGroup(self)
        for i, (kind, meaning) in enumerate(g.SUBQUERY_KINDS.items()):
            rb = QRadioButton(f"{kind if kind != 'SCALAR' else 'сравнение с агрегатом'} — {meaning}")
            rb.setProperty("kind", kind)
            self.kind_group.addButton(rb, i)
            kl.addWidget(rb)
        self.kind_group.button(0).setChecked(True)
        self.kind_group.buttonClicked.connect(lambda _: self.update_state())

        outer_cols = self.catalog.column_names(outer_table)
        tables = self.catalog.tables()
        self.outer_col = self.combo(outer_cols)
        self.op = self.combo(g.COMPARE)
        self.inner_table = self.combo(tables)
        self.inner_table.setCurrentText(next((t for t in tables if t != outer_table), outer_table))
        self.inner_col = QComboBox()
        self.aggregate = self.combo([a for a in g.AGGREGATES if a != "COUNT DISTINCT"])
        self.filter_col = QComboBox()
        self.filter_op = self.combo(g.OPERATORS)
        self.filter_val = QLineEdit()
        self.correlate = QCheckBox("коррелированный: связать подзапрос с текущей строкой внешней таблицы")
        self.inner_key = QComboBox()
        self.outer_key = self.combo(outer_cols)
        self.inner_table.currentTextChanged.connect(self.load_inner)

        outer_box = QGroupBox(f"Внешний запрос: таблица «{outer_table}» (псевдоним q)")
        of = QFormLayout(outer_box)
        of.addRow("Столбец q.", self.outer_col)
        of.addRow("Оператор", self.op)
        inner_box = QGroupBox("Вложенный SELECT (псевдоним s)")
        inf = QFormLayout(inner_box)
        inf.addRow("Из таблицы", self.inner_table)
        inf.addRow("Агрегат", self.aggregate)
        inf.addRow("Столбец s.", self.inner_col)
        frow = QHBoxLayout()
        frow.addWidget(self.filter_col, 2)
        frow.addWidget(self.filter_op, 1)
        frow.addWidget(self.filter_val, 2)
        inf.addRow("Условие внутри", frow)
        inf.addRow(self.correlate)
        crow = QHBoxLayout()
        crow.addWidget(QLabel("s."))
        crow.addWidget(self.inner_key, 1)
        crow.addWidget(QLabel(" = q."))
        crow.addWidget(self.outer_key, 1)
        inf.addRow("Связь", crow)
        self.outer_form, self.inner_form = of, inf

        self.preview = sql_view(110)
        for w in (self.outer_col, self.op, self.inner_col, self.aggregate, self.filter_col, self.filter_op,
                  self.inner_key, self.outer_key):
            w.currentTextChanged.connect(self.update_preview)
        self.filter_val.textChanged.connect(self.update_preview)
        self.correlate.toggled.connect(self.update_state)

        add = QPushButton("Добавить условие")
        add.clicked.connect(self.confirm)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(small_button("Отмена", self.reject))
        buttons.addWidget(add)
        boxes = QHBoxLayout()
        boxes.addWidget(outer_box, 1)
        boxes.addWidget(inner_box, 2)
        lay = QVBoxLayout(self)
        lay.addWidget(kinds)
        lay.addLayout(boxes)
        lay.addWidget(QLabel("Условие WHERE:"))
        lay.addWidget(self.preview)
        lay.addLayout(buttons)
        self.load_inner()

    @staticmethod
    def combo(items):
        c = QComboBox()
        c.addItems(items)
        return c

    def kind(self):
        return self.kind_group.checkedButton().property("kind")

    # Столбцы вложенной таблицы и подсказка связи
    def load_inner(self):
        cols = self.catalog.column_names(self.inner_table.currentText())
        for combo, items in ((self.inner_col, cols), (self.filter_col, [NONE] + cols), (self.inner_key, cols)):
            combo.blockSignals(True)
            combo.clear()
            combo.addItems(items)
            combo.blockSignals(False)
        inner, outer = self.inner_table.currentText(), self.outer_table
        for src, sc, dst, dc in self.catalog.links():
            if src == inner and dst == outer:
                self.inner_key.setCurrentText(sc)
                self.outer_key.setCurrentText(dc)
                self.inner_col.setCurrentText(sc)
                self.outer_col.setCurrentText(dc)
            elif src == outer and dst == inner:
                self.inner_key.setCurrentText(dc)
                self.outer_key.setCurrentText(sc)
                self.inner_col.setCurrentText(dc)
                self.outer_col.setCurrentText(sc)
        self.update_state()

    def update_state(self):
        kind = self.kind()
        exists = kind in ("EXISTS", "NOT EXISTS")
        show_row(self.outer_form, self.outer_col, not exists)
        show_row(self.outer_form, self.op, kind in ("ANY", "ALL", "SCALAR"))
        show_row(self.inner_form, self.aggregate, kind == "SCALAR")
        show_row(self.inner_form, self.inner_col, not exists)
        self.inner_key.setEnabled(self.correlate.isChecked())
        self.outer_key.setEnabled(self.correlate.isChecked())
        self.update_preview()

    def build(self):
        f = self.filter_col.currentText()
        inner_filter = (f, self.filter_op.currentText(), self.filter_val.text()) if f and f != NONE else None
        correlate = (self.inner_key.currentText(), self.outer_key.currentText()) if self.correlate.isChecked() else None
        return g.subquery(self.kind(), self.outer_col.currentText(), self.op.currentText(), self.inner_table.currentText(),
                          self.inner_col.currentText(), self.aggregate.currentText(), inner_filter, correlate)

    def update_preview(self):
        try:
            self.preview.setPlainText(self.db.render(self.build()))
        except AppError as e:
            self.preview.setPlainText(f"-- {e}")

    def confirm(self):
        try:
            condition = self.build()
            self.result = (condition, self.db.render(condition))
        except AppError as e:
            QMessageBox.warning(self, "Подзапрос", str(e))
            return
        self.accept()
