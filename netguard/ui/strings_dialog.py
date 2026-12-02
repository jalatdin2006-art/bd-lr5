from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
    QPushButton, QRadioButton, QTableWidget, QVBoxLayout,
)

from .. import sqlgen as g
from ..catalog import Catalog
from ..errors import AppError
from .widgets import ResultPanel, small_button, sql_view

DEFAULTS = {"SUBSTRING": ("1", "6"), "LPAD": ("24", "*"), "RPAD": ("24", "."), "CONCAT": (" [v2]", ""),
            "PIPE": (">> ", ""), "REPLACE": (" ", "_"), "POSITION": ("a", "")}


# Строковые функции: сравнение и цепочки
class StringsDialog(QDialog):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.catalog = Catalog(db)
        self.setWindowTitle("Строковые функции PostgreSQL")
        self.setModal(True)
        self.resize(1250, 760)
        self.table = QComboBox()
        self.table.addItems(self.catalog.tables())
        self.table.currentTextChanged.connect(self.load_columns)
        self.column = QComboBox()

        self.grid = QTableWidget(len(g.STRING_FUNCS), 4)
        self.grid.setHorizontalHeaderLabels(["Функция", "Что делает", "Параметр 1", "Параметр 2"])
        self.grid.verticalHeader().setVisible(False)
        self.grid.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        for c, width in ((0, 130), (2, 170), (3, 170)):
            self.grid.setColumnWidth(c, width)
        self.rows = []
        for r, (name, (meaning, params)) in enumerate(g.STRING_FUNCS.items()):
            box = QCheckBox(name)
            self.grid.setCellWidget(r, 0, box)
            self.grid.setCellWidget(r, 1, QLabel(meaning))
            edits = []
            for c in range(2):
                e = QLineEdit(DEFAULTS.get(name, ("", ""))[c])
                if c < len(params):
                    e.setPlaceholderText(params[c])
                else:
                    e.setEnabled(False)
                self.grid.setCellWidget(r, 2 + c, e)
                edits.append(e)
            self.rows.append((name, box, edits))
        for name, box, _ in self.rows:
            box.setChecked(name in ("TRIM", "UPPER", "LPAD"))
        self.grid.setMaximumHeight(300)

        self.each = QRadioButton("каждая функция отдельно — отдельный столбец")
        self.chain = QRadioButton("цепочкой — функции применяются по очереди сверху вниз")
        self.each.setChecked(True)
        modes = QButtonGroup(self)
        modes.addButton(self.each)
        modes.addButton(self.chain)
        self.borders = QCheckBox("показывать границы строк ⟦ ⟧, чтобы были видны пробелы")
        self.borders.setChecked(True)
        run = QPushButton("Применить")
        run.clicked.connect(self.execute)

        head = QHBoxLayout()
        head.addWidget(QLabel("Таблица"))
        head.addWidget(self.table, 1)
        head.addWidget(QLabel("Столбец"))
        head.addWidget(self.column, 1)
        options = QHBoxLayout()
        options.addWidget(self.each)
        options.addWidget(self.chain)
        options.addStretch()
        options.addWidget(self.borders)
        options.addWidget(run)
        self.sql = sql_view(80)
        self.result = ResultPanel()
        lay = QVBoxLayout(self)
        lay.addLayout(head)
        lay.addWidget(self.grid)
        lay.addLayout(options)
        lay.addWidget(self.sql)
        lay.addWidget(self.result, 1)
        lay.addWidget(small_button("Закрыть", self.accept), alignment=Qt.AlignRight)
        self.load_columns()

    def load_columns(self):
        table = self.table.currentText()
        if table:
            self.column.clear()
            self.column.addItems(self.catalog.text_columns(table) or self.catalog.column_names(table))

    def steps(self):
        return [(name, [e.text() for e in edits]) for name, box, edits in self.rows if box.isChecked()]

    def execute(self):
        try:
            query = g.string_lab(self.table.currentText(), self.column.currentText(), self.steps(), self.chain.isChecked())
            columns, rows, text = self.db.run_select(query)
        except AppError as e:
            QMessageBox.critical(self, "Строковые функции", str(e))
            return
        if self.borders.isChecked():
            rows = [tuple(f"⟦{v}⟧" if isinstance(v, str) else v for v in row) for row in rows]
        self.sql.setPlainText(text)
        self.result.set_rows(columns, rows)
