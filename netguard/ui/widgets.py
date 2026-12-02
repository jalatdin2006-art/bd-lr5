from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import (
    QComboBox, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit,
    QPushButton, QVBoxLayout, QWidget,
)

from .table_model import make_table


# Поле с текстом SQL
def sql_view(height=110):
    view = QPlainTextEdit()
    view.setReadOnly(True)
    view.setMaximumHeight(height)
    font = QFont("Consolas")
    font.setStyleHint(QFont.Monospace)
    view.setFont(font)
    view.setPlaceholderText("SQL появится здесь")
    return view


def small_button(text, slot, secondary=True):
    b = QPushButton(text)
    if secondary:
        b.setObjectName("secondary")
    b.clicked.connect(slot)
    return b


def checkable(items, checked=False):
    w = QListWidget()
    for text in items:
        it = QListWidgetItem(text)
        it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
        it.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        w.addItem(it)
    return w


def checked(w):
    return [w.item(i).text() for i in range(w.count()) if w.item(i).checkState() == Qt.Checked]


# Список элементов предложения: поля ввода, кнопка «+», список и «−»
class ClauseList(QGroupBox):
    changed = pyqtSignal()

    def __init__(self, title, inputs, formatter, parent=None):
        super().__init__(title, parent)
        self.inputs = inputs
        self.formatter = formatter
        self.items = []
        self.list = QListWidget()
        self.list.setMinimumHeight(70)
        row = QHBoxLayout()
        for w in inputs:
            row.addWidget(w, 1)
        if inputs:
            row.addWidget(small_button("+", self.add, secondary=False))
        self.footer = QHBoxLayout()
        self.footer.addStretch()
        self.footer.addWidget(small_button("Убрать выбранное", self.remove))
        lay = QVBoxLayout(self)
        lay.addLayout(row)
        lay.addWidget(self.list)
        lay.addLayout(self.footer)

    def value_of(self, w):
        if isinstance(w, QComboBox):
            return w.currentText().strip()
        return w.text()

    def add(self):
        item = tuple(self.value_of(w) for w in self.inputs)
        self.items.append(item)
        self.list.addItem(self.formatter(item))
        for w in self.inputs:
            if isinstance(w, QLineEdit):
                w.clear()
        self.changed.emit()

    # Готовый элемент, собранный в отдельном окне
    def add_raw(self, item, label):
        self.items.append(item)
        self.list.addItem(label)
        self.changed.emit()

    def add_footer_button(self, text, slot):
        self.footer.insertWidget(0, small_button(text, slot, secondary=False))

    def remove(self):
        r = self.list.currentRow()
        if r >= 0:
            self.list.takeItem(r)
            self.items.pop(r)
            self.changed.emit()

    def clear(self):
        self.items.clear()
        self.list.clear()

    def set_options(self, index, options):
        combo = self.inputs[index]
        current = combo.currentText()
        combo.clear()
        combo.addItems(options)
        if current in options:
            combo.setCurrentText(current)


# Таблица результата с фильтром строк
class ResultPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.view, self.model, self.proxy = make_table(self)
        self.proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        self.proxy.setFilterKeyColumn(-1)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("быстрый фильтр по всем столбцам результата")
        self.filter.textChanged.connect(self.apply_filter)
        self.column = QComboBox()
        self.column.currentIndexChanged.connect(self.apply_filter)
        self.count = QLabel()
        self.count.setObjectName("stats")
        top = QHBoxLayout()
        top.addWidget(self.column)
        top.addWidget(self.filter, 1)
        top.addWidget(self.count)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(top)
        lay.addWidget(self.view)

    def set_rows(self, columns, rows):
        self.model.set_rows(columns, rows)
        self.column.blockSignals(True)
        self.column.clear()
        self.column.addItem("все столбцы", -1)
        for i, c in enumerate(columns):
            self.column.addItem(c, i)
        self.column.blockSignals(False)
        self.view.sortByColumn(-1, Qt.AscendingOrder)
        self.apply_filter()

    def apply_filter(self):
        key = self.column.currentData()
        self.proxy.setFilterKeyColumn(-1 if key is None else key)
        self.proxy.setFilterFixedString(self.filter.text())
        self.count.setText(f"показано {self.proxy.rowCount()} из {self.model.rowCount()}")


# Табличный редактор строк: поле, выпадающий список или флажок в каждой ячейке
class GridEditor(QWidget):
    changed = pyqtSignal()

    def __init__(self, headers, kinds, options=None, rows=1, parent=None):
        super().__init__(parent)
        from PyQt5.QtWidgets import QCheckBox, QHeaderView, QTableWidget
        self._checkbox = QCheckBox
        self.kinds = kinds
        self.options = options or {}
        self.table = QTableWidget(0, len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setMinimumHeight(140)
        buttons = QHBoxLayout()
        buttons.addWidget(small_button("+ строка", self.add_row, secondary=False))
        buttons.addWidget(small_button("− строка", self.remove_row))
        buttons.addStretch()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.table)
        lay.addLayout(buttons)
        for _ in range(rows):
            self.add_row()

    def set_options(self, column, options):
        self.options[column] = list(options)
        for r in range(self.table.rowCount()):
            w = self.table.cellWidget(r, column)
            current = w.currentText()
            w.clear()
            w.addItems(self.options[column])
            w.setCurrentText(current)

    def add_row(self):
        r = self.table.rowCount()
        self.table.insertRow(r)
        for c, kind in enumerate(self.kinds):
            if kind in ("combo", "edit-combo"):
                w = QComboBox()
                w.setEditable(kind == "edit-combo")
                w.addItems(self.options.get(c, []))
                w.currentTextChanged.connect(self.changed)
            elif kind == "check":
                w = self._checkbox()
                w.toggled.connect(self.changed)
            else:
                w = QLineEdit()
                w.textChanged.connect(self.changed)
            self.table.setCellWidget(r, c, w)
        self.changed.emit()

    def remove_row(self):
        r = self.table.currentRow()
        r = r if r >= 0 else self.table.rowCount() - 1
        if r >= 0:
            self.table.removeRow(r)
            self.changed.emit()

    def rows(self):
        out = []
        for r in range(self.table.rowCount()):
            row = []
            for c, kind in enumerate(self.kinds):
                w = self.table.cellWidget(r, c)
                row.append(w.isChecked() if kind == "check" else
                           w.currentText().strip() if isinstance(w, QComboBox) else w.text())
            out.append(tuple(row))
        return out

    def cell(self, row, column):
        return self.table.cellWidget(row, column)


# Скрытие строки формы вместе с подписью (в Qt5 нет setRowVisible)
def show_row(form, widget, visible):
    label = form.labelForField(widget)
    if label is not None:
        label.setVisible(visible)
    widget.setVisible(visible)
