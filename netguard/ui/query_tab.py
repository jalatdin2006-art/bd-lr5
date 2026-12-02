from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QListWidget, QMessageBox, QPushButton, QRadioButton, QScrollArea, QSpinBox, QSplitter, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from .. import sqlgen as g
from ..catalog import Catalog
from ..errors import AppError
from .expression_dialog import ExpressionDialog
from .save_view_dialog import SaveViewDialog
from .subquery_dialog import SubqueryDialog
from .widgets import ClauseList, ResultPanel, checkable, checked, small_button, sql_view


def combo(items=(), editable=False):
    c = QComboBox()
    c.setEditable(editable)
    c.addItems(items)
    return c


# Выбор столбцов: доступные → выбранные
class ColumnPicker(QGroupBox):
    def __init__(self, on_change, parent=None):
        super().__init__("SELECT — какие столбцы выводить", parent)
        self.on_change = on_change
        self.available = QListWidget()
        self.chosen = QListWidget()
        for w in (self.available, self.chosen):
            w.setMinimumHeight(120)
        buttons = QVBoxLayout()
        buttons.addStretch()
        buttons.addWidget(small_button("→", self.take, secondary=False))
        buttons.addWidget(small_button("⇉ все", self.take_all))
        buttons.addWidget(small_button("←", self.give))
        buttons.addStretch()
        lay = QGridLayout(self)
        lay.addWidget(QLabel("Доступные"), 0, 0)
        lay.addWidget(QLabel("В выборке"), 0, 2)
        lay.addWidget(self.available, 1, 0)
        lay.addLayout(buttons, 1, 1)
        lay.addWidget(self.chosen, 1, 2)
        self.available.itemDoubleClicked.connect(lambda _: self.take())
        self.chosen.itemDoubleClicked.connect(lambda _: self.give())

    def load(self, columns):
        self.available.clear()
        self.chosen.clear()
        self.available.addItems(columns)

    def move(self, src, dst):
        r = src.currentRow()
        if r >= 0:
            dst.addItem(src.takeItem(r).text())
            self.on_change()

    def take(self):
        self.move(self.available, self.chosen)

    def take_all(self):
        items = [self.available.item(i).text() for i in range(self.available.count())]
        self.available.clear()
        self.chosen.addItems(items)
        self.on_change()

    def give(self):
        self.move(self.chosen, self.available)

    def columns(self):
        return [self.chosen.item(i).text() for i in range(self.chosen.count())]


# Конструктор запросов SELECT
class QueryBuilderTab(QWidget):
    def __init__(self, db, parent=None, steps=None, wrap=None):
        super().__init__(parent)
        self.db = db
        self.catalog = Catalog(db)
        self.steps = steps or {}
        self.wrap = wrap or (lambda query: query)
        self.table = combo(list(self.steps) + self.catalog.tables() + [v[0] for v in self.catalog.views()])
        self.table.currentTextChanged.connect(self.load_table)
        self.picker = ColumnPicker(self.refresh_sql)

        self.where = ClauseList("WHERE — условия отбора строк",
                                [combo(["AND", "OR"]), combo(), combo(g.OPERATORS), self.value_edit()],
                                lambda i: f"{i[0]}  {i[1]} {i[2]} {i[3]}".strip())
        self.aggs = ClauseList("Агрегатные функции", [combo(g.AGGREGATES), combo(), QLineEdit()],
                               lambda i: f"{i[0]}({i[1]}) AS {i[2] or self.default_alias(i)}")
        self.aggs.inputs[2].setPlaceholderText("псевдоним")
        self.group = checkable([])
        self.group.setMinimumHeight(90)
        self.group.itemChanged.connect(self.refresh_sql)
        self.group.setDragDropMode(QAbstractItemView.InternalMove)
        self.group.model().rowsMoved.connect(lambda *_: self.refresh_sql())
        self.having = ClauseList("HAVING — условия на группы",
                                 [combo(g.AGGREGATES), combo(), combo(g.COMPARE), QLineEdit()],
                                 lambda i: f"{i[0]}({i[1]}) {i[2]} {i[3]}")
        self.order = ClauseList("ORDER BY — сортировка", [combo(editable=True), combo(["ASC", "DESC"])],
                                lambda i: f"{i[0]} {i[1]}")
        self.where.add_footer_button("+ условие с подзапросом…", self.add_subquery)
        self.calc = ClauseList("Вычисляемые столбцы: CASE, COALESCE, NULLIF", [], lambda i: i[0])
        self.calc.add_footer_button("+ выражение…", self.add_expression)
        self.limit = QSpinBox()
        self.limit.setRange(0, 100000)
        self.limit.setSpecialValueText("без LIMIT")
        for clause in (self.where, self.aggs, self.having, self.order, self.calc):
            clause.changed.connect(self.refresh_sql)
        self.limit.valueChanged.connect(self.refresh_sql)

        group_box = self.grouping_box()
        head = QHBoxLayout()
        head.addWidget(QLabel("FROM"))
        head.addWidget(self.table, 1)
        head.addWidget(QLabel("LIMIT"))
        head.addWidget(self.limit)
        head.addWidget(small_button("Очистить всё", self.load_table))

        grid = QGridLayout()
        grid.addWidget(self.picker, 0, 0)
        grid.addWidget(self.where, 0, 1)
        grid.addWidget(self.aggs, 1, 0)
        grid.addWidget(group_box, 1, 1)
        grid.addWidget(self.having, 2, 0)
        grid.addWidget(self.order, 2, 1)
        grid.addWidget(self.calc, 3, 0, 1, 2)
        config = QWidget()
        cl = QVBoxLayout(config)
        cl.addLayout(head)
        cl.addLayout(grid)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(config)

        self.sql = sql_view(130)
        run = QPushButton("Выполнить запрос")
        run.clicked.connect(self.execute)
        save = small_button("Сохранить как представление…", self.save_as_view)
        self.result = ResultPanel()
        bottom = QWidget()
        bl = QVBoxLayout(bottom)
        sl = QHBoxLayout()
        sl.addWidget(self.sql, 1)
        actions = QVBoxLayout()
        actions.addWidget(run)
        actions.addWidget(save)
        actions.addStretch()
        sl.addLayout(actions)
        bl.addLayout(sl)
        bl.addWidget(self.result)
        split = QSplitter(Qt.Vertical)
        split.addWidget(scroll)
        split.addWidget(bottom)
        split.setSizes([430, 330])
        QVBoxLayout(self).addWidget(split)
        self.load_table()

    # Блок группировки: режим, столбцы, матрица наборов
    def grouping_box(self):
        box = QGroupBox("GROUP BY — группировка и итоги")
        self.mode_group = QButtonGroup(self)
        modes = QGridLayout()
        for i, (key, title) in enumerate(g.GROUPING_MODES.items()):
            rb = QRadioButton(title)
            rb.setProperty("mode", key)
            rb.setChecked(key == "plain")
            self.mode_group.addButton(rb, i)
            modes.addWidget(rb, i // 2, i % 2)
        self.mode_group.buttonClicked.connect(lambda _: self.mode_changed())
        self.matrix = QTableWidget(0, 0)
        self.matrix.setMaximumHeight(130)
        self.matrix.verticalHeader().setDefaultSectionSize(24)
        self.matrix.itemChanged.connect(lambda _: self.refresh_sql())
        self.matrix_buttons = QHBoxLayout()
        self.matrix_add = small_button("+ набор", self.add_set, secondary=False)
        self.matrix_del = small_button("− набор", self.remove_set)
        self.matrix_buttons.addWidget(QLabel("Наборы GROUPING SETS (пустая строка — общий итог):"))
        self.matrix_buttons.addStretch()
        self.matrix_buttons.addWidget(self.matrix_add)
        self.matrix_buttons.addWidget(self.matrix_del)
        self.totals = QCheckBox("показать итоги: Σ в сгруппированных столбцах и столбец «уровень»")
        self.totals.setChecked(True)
        self.totals.toggled.connect(lambda _: self.refresh_sql())
        lay = QVBoxLayout(box)
        lay.addLayout(modes)
        lay.addWidget(QLabel("Столбцы группировки — порядок для ROLLUP меняется перетаскиванием:"))
        lay.addWidget(self.group)
        lay.addLayout(self.matrix_buttons)
        lay.addWidget(self.matrix)
        lay.addWidget(self.totals)
        self.mode_changed()
        return box

    def mode(self):
        return self.mode_group.checkedButton().property("mode")

    def mode_changed(self):
        sets = self.mode() == "sets"
        for w in (self.matrix, self.matrix_add, self.matrix_del):
            w.setEnabled(sets)
        self.totals.setEnabled(self.mode() != "plain")
        self.refresh_sql()

    def group_candidates(self):
        return [self.group.item(i).text() for i in range(self.group.count())]

    # Матрица наборов: строки — наборы, столбцы — поля группировки
    def sync_matrix(self):
        names = self.group_candidates()
        old = self.sets()
        self.matrix.blockSignals(True)
        self.matrix.setColumnCount(len(names))
        self.matrix.setHorizontalHeaderLabels(names)
        self.matrix.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.matrix.setRowCount(len(old))
        for r, chosen in enumerate(old):
            for c, name in enumerate(names):
                item = QTableWidgetItem()
                item.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
                item.setCheckState(Qt.Checked if name in chosen else Qt.Unchecked)
                self.matrix.setItem(r, c, item)
        self.matrix.blockSignals(False)

    def add_set(self):
        r = self.matrix.rowCount()
        self.matrix.blockSignals(True)
        self.matrix.insertRow(r)
        for c in range(self.matrix.columnCount()):
            item = QTableWidgetItem()
            item.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            item.setCheckState(Qt.Unchecked)
            self.matrix.setItem(r, c, item)
        self.matrix.blockSignals(False)
        self.refresh_sql()

    def remove_set(self):
        r = self.matrix.currentRow()
        r = r if r >= 0 else self.matrix.rowCount() - 1
        if r >= 0:
            self.matrix.removeRow(r)
            self.refresh_sql()

    def sets(self):
        if not hasattr(self, "matrix"):
            return []
        out = []
        for r in range(self.matrix.rowCount()):
            row = []
            for c in range(self.matrix.columnCount()):
                item = self.matrix.item(r, c)
                if item is not None and item.checkState() == Qt.Checked:
                    row.append(self.matrix.horizontalHeaderItem(c).text())
            out.append(row)
        return out

    def columns_of(self, name):
        if name in self.steps:
            return list(self.steps[name])
        return [c for c, _ in self.catalog.relation_columns(name)]

    def value_edit(self):
        e = QLineEdit()
        e.setPlaceholderText("значение (BETWEEN: a..b, IN: a; b)")
        return e

    @staticmethod
    def default_alias(item):
        return f"{item[0].lower()}_{'all' if item[1] == '*' else item[1]}"

    # Смена таблицы
    def load_table(self):
        table = self.table.currentText()
        if not table:
            return
        cols = self.columns_of(table)
        self.picker.load(cols)
        for clause in (self.where, self.aggs, self.having, self.order, self.calc):
            clause.clear()
        self.where.set_options(1, cols)
        self.aggs.set_options(1, ["*"] + cols)
        self.having.set_options(1, ["*"] + cols)
        self.order.set_options(0, cols)
        self.group.clear()
        for c in cols:
            self.group.addItem(c)
            item = self.group.item(self.group.count() - 1)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Unchecked)
        self.result.set_rows([], [])
        if hasattr(self, "matrix"):
            self.matrix.setRowCount(0)
        self.refresh_sql()

    def spec(self):
        aggs = [(f, c, a or self.default_alias((f, c))) for f, c, a in self.aggs.items]
        table = self.table.currentText()
        return g.QuerySpec(table, self.picker.columns(), aggs, list(self.where.items),
                           checked(self.group), list(self.having.items), list(self.order.items), self.limit.value(),
                           [(alias, expr) for alias, expr, _ in self.calc.items], table in self.steps,
                           self.mode(), self.sets(), self.totals.isChecked())

    # Живой предпросмотр SQL
    def refresh_sql(self):
        if not hasattr(self, "sql"):
            return
        aliases = [a for a, _, _ in self.calc.items]
        allowed = set(self.columns_of(self.table.currentText())) | set(aliases)
        for i in reversed(range(self.group.count())):
            if self.group.item(i).text() not in allowed:
                self.group.takeItem(i)
        present = {self.group.item(i).text() for i in range(self.group.count())}
        for alias in aliases:
            if alias not in present:
                self.group.addItem(alias)
                item = self.group.item(self.group.count() - 1)
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Unchecked)
        names = (self.picker.columns() + [a for a, _, _ in self.calc.items]
                 + [a or self.default_alias((f, c)) for f, c, a in self.aggs.items])
        self.order.set_options(0, names + ["уровень"] if self.mode() != "plain" else names
                               or self.columns_of(self.table.currentText()))
        headers = [self.matrix.horizontalHeaderItem(i).text() for i in range(self.matrix.columnCount())
                   if self.matrix.horizontalHeaderItem(i) is not None]
        if headers != self.group_candidates():
            self.sync_matrix()
        try:
            self.sql.setPlainText(self.db.render(g.select(self.spec())))
        except AppError as e:
            self.sql.setPlainText(f"-- {e}")

    # Условие с подзапросом
    def add_subquery(self):
        if self.table.currentText() in self.steps or self.table.currentText() not in self.catalog.tables():
            QMessageBox.information(self, "Подзапрос", "Условие с подзапросом строится для обычных таблиц.")
            return
        dialog = SubqueryDialog(self.db, self.table.currentText(), self)
        if dialog.exec_() and dialog.result:
            condition, text = dialog.result
            link = self.where.inputs[0].currentText() if self.where.items else "AND"
            self.where.add_raw((link, g.SUB, condition, text), f"{link}  {text}" if self.where.items else text)

    # Вычисляемый столбец
    def add_expression(self):
        dialog = ExpressionDialog(self.db, self.columns_of(self.table.currentText()), self)
        if dialog.exec_() and dialog.result:
            alias, expr, text = dialog.result
            self.calc.add_raw((alias, expr, text), f"{alias} = {text}")

    def query(self):
        return self.wrap(g.select(self.spec()))

    def execute(self):
        try:
            columns, rows, _ = self.db.run_select(self.query())
        except AppError as e:
            QMessageBox.critical(self, "Запрос не выполнен", str(e))
            return
        totals = self.mode() != "plain" and self.totals.isChecked()
        self.result.model.highlight = (lambda row: g.TOTAL_MARK in row) if totals else None
        self.result.set_rows(columns, rows)

    # Сохранение текущего запроса как представления
    def save_as_view(self):
        try:
            query = self.query()
        except AppError as e:
            QMessageBox.warning(self, "Представление", str(e))
            return
        SaveViewDialog(self.db, query, self).exec_()
