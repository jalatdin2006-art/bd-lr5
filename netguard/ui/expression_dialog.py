from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QTabWidget, QVBoxLayout, QWidget,
)

from .. import sqlgen as g
from ..errors import AppError
from .widgets import GridEditor, checkable, checked, small_button, sql_view

THEN_KINDS = ["значение", "столбец", "NULL"]


def else_row():
    kind = QComboBox()
    kind.addItems(["нет ELSE"] + THEN_KINDS)
    value = QLineEdit()
    row = QHBoxLayout()
    row.addWidget(kind)
    row.addWidget(value, 1)
    return kind, value, row


def else_value(kind, value):
    return None if kind.currentText() == "нет ELSE" else (kind.currentText(), value.text())


# Вычисляемый столбец: CASE, COALESCE, NULLIF
class ExpressionDialog(QDialog):
    def __init__(self, db, columns, parent=None):
        super().__init__(parent)
        self.db = db
        self.columns = columns
        self.result = None
        self.setWindowTitle("Вычисляемый столбец")
        self.setModal(True)
        self.resize(820, 600)
        self.alias = QLineEdit("calc")
        self.tabs = QTabWidget()
        self.tabs.addTab(self.simple_case_tab(), "CASE по значению")
        self.tabs.addTab(self.searched_case_tab(), "CASE по условиям")
        self.tabs.addTab(self.coalesce_tab(), "COALESCE")
        self.tabs.addTab(self.nullif_tab(), "NULLIF")
        self.tabs.currentChanged.connect(self.update_preview)
        self.alias.textChanged.connect(self.update_preview)
        self.preview = sql_view(90)
        add = QPushButton("Добавить столбец")
        add.clicked.connect(self.confirm)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(small_button("Отмена", self.reject))
        buttons.addWidget(add)
        top = QHBoxLayout()
        top.addWidget(QLabel("Имя нового столбца"))
        top.addWidget(self.alias, 1)
        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.tabs, 1)
        lay.addWidget(self.preview)
        lay.addLayout(buttons)
        self.update_preview()

    def watch(self, *widgets):
        for w in widgets:
            for sig in ("textChanged", "currentTextChanged", "toggled", "changed", "itemChanged"):
                if hasattr(w, sig):
                    getattr(w, sig).connect(self.update_preview)

    # CASE столбец WHEN значение THEN …
    def simple_case_tab(self):
        page = QWidget()
        self.sc_column = QComboBox()
        self.sc_column.addItems(self.columns)
        self.sc_grid = GridEditor(["WHEN значение", "THEN это", "THEN значение / столбец"],
                                  ["edit", "combo", "edit-combo"], {1: THEN_KINDS, 2: self.columns}, rows=2)
        for r in range(self.sc_grid.table.rowCount()):
            self.sc_grid.cell(r, 2).setCurrentText("")
        self.sc_else_kind, self.sc_else, row = else_row()
        form = QFormLayout(page)
        form.addRow("Сравнивать столбец", self.sc_column)
        form.addRow(self.sc_grid)
        form.addRow("ELSE", row)
        self.watch(self.sc_column, self.sc_grid, self.sc_else_kind, self.sc_else)
        return page

    # CASE WHEN условие THEN …
    def searched_case_tab(self):
        page = QWidget()
        self.qc_grid = GridEditor(["Столбец", "Оператор", "Значение", "THEN это", "THEN значение / столбец"],
                                  ["combo", "combo", "edit", "combo", "edit-combo"],
                                  {0: self.columns, 1: g.OPERATORS, 3: THEN_KINDS, 4: self.columns}, rows=2)
        for r in range(self.qc_grid.table.rowCount()):
            self.qc_grid.cell(r, 4).setCurrentText("")
        self.qc_else_kind, self.qc_else, row = else_row()
        lay = QFormLayout(page)
        lay.addRow(QLabel("Ветки проверяются сверху вниз, срабатывает первая истинная."))
        lay.addRow(self.qc_grid)
        lay.addRow("ELSE", row)
        self.watch(self.qc_grid, self.qc_else_kind, self.qc_else)
        return page

    # COALESCE(столбец1, столбец2, …, запасное значение)
    def coalesce_tab(self):
        page = QWidget()
        self.co_list = checkable(self.columns)
        self.co_fallback = QLineEdit("нет данных")
        self.co_text = QCheckBox("привести к тексту (чтобы подставлять текст вместо чисел и дат)")
        self.co_text.setChecked(True)
        form = QFormLayout(page)
        form.addRow(QLabel("Отметьте столбцы в порядке приоритета: берётся первый, где нет NULL."))
        form.addRow("Столбцы", self.co_list)
        form.addRow("Если везде NULL", self.co_fallback)
        form.addRow("", self.co_text)
        self.watch(self.co_list, self.co_fallback, self.co_text)
        return page

    # NULLIF(столбец, значение)
    def nullif_tab(self):
        page = QWidget()
        self.nu_column = QComboBox()
        self.nu_column.addItems(self.columns)
        self.nu_value = QLineEdit()
        self.nu_text = QCheckBox("сравнивать как текст")
        self.nu_text.setChecked(True)
        form = QFormLayout(page)
        form.addRow(QLabel("Если значение столбца совпадает с заданным, результатом будет NULL."))
        form.addRow("Столбец", self.nu_column)
        form.addRow("Заменять на NULL, если равно", self.nu_value)
        form.addRow("", self.nu_text)
        self.watch(self.nu_column, self.nu_value, self.nu_text)
        return page

    def build(self):
        tab = self.tabs.currentIndex()
        if tab == 0:
            rows = [(w, k, t) for w, k, t in self.sc_grid.rows() if w != ""]
            return g.case_simple(self.sc_column.currentText(), rows, else_value(self.sc_else_kind, self.sc_else))
        if tab == 1:
            rows = [r for r in self.qc_grid.rows() if r[0]]
            return g.case_searched(rows, else_value(self.qc_else_kind, self.qc_else))
        if tab == 2:
            return g.coalesce(checked(self.co_list), self.co_fallback.text(), self.co_text.isChecked())
        return g.nullif(self.nu_column.currentText(), self.nu_value.text(), self.nu_text.isChecked())

    def update_preview(self, *_):
        try:
            self.preview.setPlainText(f"{self.db.render(self.build())} AS {self.alias.text()}")
        except AppError as e:
            self.preview.setPlainText(f"-- {e}")

    def confirm(self):
        try:
            alias = g.ident(self.alias.text(), "имя столбца")
            expr = self.build()
            self.result = (alias, expr, self.db.render(expr))
        except AppError as e:
            QMessageBox.warning(self, "Выражение", str(e))
            return
        self.accept()
