from PyQt5.QtWidgets import (
    QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .. import sqlgen as g
from ..catalog import Catalog
from ..errors import AppError
from .widgets import ResultPanel, sql_view

EVERYWHERE = "во всех текстовых столбцах"

MODES = {
    "LIKE": "шаблон с учётом регистра: % — любая последовательность, _ — один символ",
    "ILIKE": "как LIKE, но без учёта регистра",
    "NOT LIKE": "строки, которые НЕ подходят под шаблон",
    "~": "регулярное выражение POSIX с учётом регистра",
    "~*": "регулярное выражение POSIX без учёта регистра",
    "!~": "НЕ соответствует регулярному выражению (с учётом регистра)",
    "!~*": "НЕ соответствует регулярному выражению (без учёта регистра)",
    "SIMILAR TO": "SQL-шаблон: всё из LIKE (%, _) плюс ( ) группы, | «или», [ ] диапазоны, {m,n} повторы; "
                  "строка должна совпасть целиком",
    "NOT SIMILAR TO": "строки, которые НЕ подходят под шаблон SIMILAR TO",
}

EXAMPLES = {
    "LIKE": [("%SYN%", "содержит «SYN»"), ("Б%", "начинается с «Б»"), ("%-%", "содержит дефис"), ("____", "ровно 4 символа")],
    "ILIKE": [("%iot%", "содержит iot в любом регистре"), ("%http%", "содержит http/HTTP"), ("gru%", "начинается с gru")],
    "NOT LIKE": [("%SYN%", "не содержит «SYN»"), ("%а%", "без строчной «а»")],
    "~": [("^[А-Я]", "начинается с заглавной кириллицы"), ("[0-9]{2,}", "есть две цифры подряд"), ("SYN$", "заканчивается на SYN")],
    "~*": [("http|syn", "содержит http или syn"), ("^(gbm|gru)", "начинается с gbm или gru"), ("iot\\b", "слово iot")],
    "!~": [("[a-z]", "нет строчной латиницы"), ("^[А-Я]", "не с заглавной кириллицы")],
    "!~*": [("syn|iot", "без syn и iot"), ("^lr", "не начинается с lr")],
    "SIMILAR TO": [("(GBM|GRU)-%", "код начинается с GBM- или GRU-"), ("[A-Z]{2,3}-%", "2–3 заглавные буквы и дефис"),
                   ("%(SYN|IoT)%", "содержит SYN или IoT"), ("[0-9]{4}%", "начинается с четырёх цифр")],
    "NOT SIMILAR TO": [("%(SYN|IoT)%", "не содержит SYN и IoT"), ("[A-Z]%", "не начинается с латинской заглавной")],
}


# Поиск по тексту: LIKE и регулярные выражения
class SearchTab(QWidget):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.catalog = Catalog(db)
        self.table = QComboBox()
        self.table.addItems(self.catalog.tables())
        self.table.currentTextChanged.connect(self.load_columns)
        self.where = QComboBox()
        self.mode = QComboBox()
        for op in MODES:
            self.mode.addItem(op)
        self.mode.currentTextChanged.connect(self.mode_changed)
        self.pattern = QLineEdit()
        self.pattern.returnPressed.connect(self.execute)
        self.description = QLabel()
        self.description.setObjectName("subtitle")
        self.description.setWordWrap(True)
        find = QPushButton("Найти")
        find.clicked.connect(self.execute)

        form = QFormLayout()
        form.addRow("Таблица", self.table)
        form.addRow("Где искать", self.where)
        form.addRow("Вид поиска", self.mode)
        row = QHBoxLayout()
        row.addWidget(self.pattern, 1)
        row.addWidget(find)
        form.addRow("Шаблон", row)
        form.addRow("", self.description)

        self.examples = QTableWidget(0, 2)
        self.examples.setHorizontalHeaderLabels(["Пример шаблона", "Что найдёт"])
        self.examples.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.examples.verticalHeader().setVisible(False)
        self.examples.setEditTriggers(QTableWidget.NoEditTriggers)
        self.examples.cellDoubleClicked.connect(lambda r, _: self.pattern.setText(self.examples.item(r, 0).text()))
        cheat = QGroupBox("Подсказка — двойной щелчок подставит шаблон")
        QVBoxLayout(cheat).addWidget(self.examples)
        cheat.setFixedWidth(430)

        self.samples = QPlainTextEdit("\n".join(["GBM-EDGE", "lr-base", "GRU-SEQ", "IF_ANOM"]))
        self.samples.setMaximumHeight(70)
        self.sandbox = QTableWidget(0, 2)
        self.sandbox.setHorizontalHeaderLabels(["Строка", "Подходит?"])
        self.sandbox.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.sandbox.verticalHeader().setVisible(False)
        self.sandbox.setMaximumHeight(100)
        check = QPushButton("Проверить шаблон на этих строках")
        check.clicked.connect(self.check_samples)
        sandbox = QGroupBox("Песочница: свои строки, по одной в строке")
        sl = QVBoxLayout(sandbox)
        sl.addWidget(self.samples)
        sl.addWidget(check)
        sl.addWidget(self.sandbox)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.addLayout(form)
        ll.addWidget(sandbox)
        top = QHBoxLayout()
        top.addWidget(left, 1)
        top.addWidget(cheat)
        self.sql = sql_view(60)
        self.result = ResultPanel()
        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.sql)
        lay.addWidget(self.result, 1)
        self.load_columns()
        self.mode_changed(self.mode.currentText())

    def load_columns(self):
        table = self.table.currentText()
        if not table:
            return
        self.where.clear()
        self.where.addItem(EVERYWHERE)
        self.where.addItems(self.catalog.text_columns(table))

    def mode_changed(self, mode):
        self.description.setText(MODES[mode])
        self.examples.setRowCount(0)
        for pattern, meaning in EXAMPLES[mode]:
            r = self.examples.rowCount()
            self.examples.insertRow(r)
            self.examples.setItem(r, 0, QTableWidgetItem(pattern))
            self.examples.setItem(r, 1, QTableWidgetItem(meaning))

    # Проверка шаблона на своих строках
    def check_samples(self):
        try:
            _, rows, text = self.db.run_select(
                g.pattern_check(self.mode.currentText(), self.pattern.text(), self.samples.toPlainText().splitlines()))
        except AppError as e:
            QMessageBox.critical(self, "Проверка шаблона", str(e))
            return
        self.sql.setPlainText(text)
        self.sandbox.setRowCount(0)
        for value, ok in rows:
            r = self.sandbox.rowCount()
            self.sandbox.insertRow(r)
            self.sandbox.setItem(r, 0, QTableWidgetItem(value))
            self.sandbox.setItem(r, 1, QTableWidgetItem("✔ да" if ok else "✖ нет"))

    def execute(self):
        table = self.table.currentText()
        place = self.where.currentText()
        columns = self.catalog.text_columns(table) if place == EVERYWHERE else [place]
        try:
            cols, rows, text = self.db.run_select(g.text_search(table, columns, self.mode.currentText(), self.pattern.text()))
        except AppError as e:
            QMessageBox.critical(self, "Поиск", str(e))
            return
        self.sql.setPlainText(text)
        self.result.set_rows(cols, rows)
