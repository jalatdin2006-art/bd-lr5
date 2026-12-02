from decimal import Decimal

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QMessageBox, QPushButton, QRadioButton, QScrollArea, QSpinBox, QSplitter, QVBoxLayout, QWidget,
)

from .. import sqlgen as g
from ..catalog import Catalog
from ..errors import AppError
from .widgets import ClauseList, GridEditor, ResultPanel, checkable, checked, show_row, small_button, sql_view

DELTA_PREFIXES = ("delta_", "change_")


def dialog_buttons(dialog, ok_text):
    ok = QPushButton(ok_text)
    ok.clicked.connect(dialog.confirm)
    row = QHBoxLayout()
    row.addStretch()
    row.addWidget(small_button("Отмена", dialog.reject))
    row.addWidget(ok)
    return row


# Описание именованного окна
class WindowDefDialog(QDialog):
    def __init__(self, db, columns, name, parent=None):
        super().__init__(parent)
        self.db = db
        self.result = None
        self.setWindowTitle("Окно WINDOW … AS (PARTITION BY … ORDER BY …)")
        self.setModal(True)
        self.resize(620, 560)
        self.name = QLineEdit(name)
        self.partition = checkable(columns)
        self.partition.setMaximumHeight(150)
        self.order = GridEditor(["Столбец ORDER BY", "Направление"], ["combo", "combo"],
                                {0: columns, 1: ["ASC", "DESC"]}, rows=1)
        self.preview = sql_view(60)
        self.name.textChanged.connect(self.update_preview)
        self.partition.itemChanged.connect(self.update_preview)
        self.order.changed.connect(self.update_preview)
        form = QFormLayout()
        form.addRow("Имя окна", self.name)
        form.addRow("PARTITION BY\n(разбиение на группы)", self.partition)
        form.addRow("ORDER BY\n(порядок внутри группы)", self.order)
        note = QLabel("Без PARTITION BY вся выборка — одно окно. Для RANK и LAG/LEAD нужен ORDER BY.")
        note.setObjectName("subtitle")
        note.setWordWrap(True)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(note)
        lay.addWidget(self.preview)
        lay.addLayout(dialog_buttons(self, "Добавить окно"))
        self.update_preview()

    def value(self):
        name = g.ident(self.name.text(), "имя окна")
        order = [r for r in self.order.rows() if r[0]]
        return name, checked(self.partition), order

    def update_preview(self, *_):
        try:
            name, partition, order = self.value()
            self.preview.setPlainText(f"WINDOW {name} AS ({self.db.render(g.window_definition(partition, order))})")
        except AppError as e:
            self.preview.setPlainText(f"-- {e}")

    def confirm(self):
        try:
            self.result = self.value()
        except AppError as e:
            QMessageBox.warning(self, "Окно", str(e))
            return
        self.accept()


# Оконная функция над выбранным окном
class FunctionDialog(QDialog):
    def __init__(self, db, columns, windows, parent=None):
        super().__init__(parent)
        self.db = db
        self.windows = windows
        self.result = None
        self.setWindowTitle("Оконная функция")
        self.setModal(True)
        self.resize(640, 580)
        self.func_group = QButtonGroup(self)
        funcs = QGroupBox("Функция")
        fl = QVBoxLayout(funcs)
        for i, (name, meaning) in enumerate(g.WINDOW_FUNCS.items()):
            rb = QRadioButton(f"{name} — {meaning}")
            rb.setProperty("func", name)
            rb.setChecked(i == 0)
            self.func_group.addButton(rb, i)
            fl.addWidget(rb)
        self.func_group.buttonClicked.connect(lambda _: self.update_state())
        self.window = QComboBox()
        self.window.addItems([w[0] for w in windows])
        self.column = QComboBox()
        self.column.addItems(columns)
        self.offset = QSpinBox()
        self.offset.setRange(1, 50)
        self.default = QLineEdit()
        self.default.setPlaceholderText("пусто — NULL, если соседней строки нет")
        self.delta = QCheckBox("добавить столбец разницы с текущей строкой")
        self.percent = QCheckBox("добавить столбец изменения в процентах")
        self.alias = QLineEdit()
        self.preview = sql_view(90)
        for w in (self.window, self.column):
            w.currentTextChanged.connect(self.update_state)
        for w in (self.default, self.alias):
            w.textChanged.connect(self.update_preview)
        self.offset.valueChanged.connect(self.update_state)
        for w in (self.delta, self.percent):
            w.toggled.connect(self.update_preview)
        self.form = QFormLayout()
        self.form.addRow("Окно", self.window)
        self.form.addRow("Столбец", self.column)
        self.form.addRow("Смещение, строк", self.offset)
        self.form.addRow("По умолчанию", self.default)
        self.form.addRow("", self.delta)
        self.form.addRow("", self.percent)
        self.form.addRow("Имя столбца результата", self.alias)
        lay = QVBoxLayout(self)
        lay.addWidget(funcs)
        lay.addLayout(self.form)
        lay.addWidget(self.preview)
        lay.addLayout(dialog_buttons(self, "Добавить функцию"))
        self.update_state()

    def func(self):
        return self.func_group.checkedButton().property("func")

    def update_state(self, *_):
        func = self.func()
        shift = func in ("LAG", "LEAD")
        for w in (self.column, self.offset, self.default, self.delta, self.percent):
            show_row(self.form, w, shift)
        base = {"RANK": "rank", "DENSE_RANK": "dense_rank", "ROW_NUMBER": "row_no", "PERCENT_RANK": "pct_rank",
                "LAG": "prev", "LEAD": "next"}[func]
        suffix = f"_{self.column.currentText()}" if shift else f"_{self.window.currentText()}"
        self.alias.setText(base + (str(self.offset.value()) if shift and self.offset.value() > 1 else "") + suffix)
        self.update_preview()

    def items(self):
        func, window = self.func(), self.window.currentText()
        alias = g.ident(self.alias.text(), "имя столбца")
        definition = next((w for w in self.windows if w[0] == window), None)
        if definition is None:
            raise AppError("Сначала опишите окно.")
        if not definition[2]:
            raise AppError(f"В окне «{window}» не задан ORDER BY — для {func} он обязателен.")
        column, offset = self.column.currentText(), self.offset.value()
        out = [(alias, g.window_call(func, window, column, offset, self.default.text()))]
        if func in ("LAG", "LEAD") and self.delta.isChecked():
            out.append((f"delta_{alias}", g.window_delta(func, window, column, offset)))
        if func in ("LAG", "LEAD") and self.percent.isChecked():
            out.append((f"change_{alias}", g.window_percent(func, window, column, offset)))
        return out

    def update_preview(self, *_):
        try:
            self.preview.setPlainText("\n".join(f"{self.db.render(e)} AS {a}" for a, e in self.items()))
        except AppError as e:
            self.preview.setPlainText(f"-- {e}")

    def confirm(self):
        try:
            self.result = [(a, e, self.db.render(e)) for a, e in self.items()]
        except AppError as e:
            QMessageBox.warning(self, "Функция", str(e))
            return
        self.accept()


# Цвет изменения: рост — зелёный, падение — красный
def delta_color(column, value):
    if not column.startswith(DELTA_PREFIXES) or not isinstance(value, (int, float, Decimal)):
        return None
    if value > 0:
        return "#15803d"
    if value < 0:
        return "#b42318"
    return None


# Вкладка оконных функций
class WindowTab(QWidget):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.catalog = Catalog(db)
        self.windows = []
        self.functions = []

        self.source = QComboBox()
        self.source.addItems(self.catalog.tables() + [v[0] for v in self.catalog.views()])
        self.source.currentTextChanged.connect(self.load_source)
        self.columns = checkable([])
        self.columns.setMaximumHeight(130)
        self.columns.itemChanged.connect(self.refresh_sql)
        self.where = ClauseList("WHERE — какие строки участвуют", [QComboBox(), QComboBox(), QLineEdit()],
                                lambda i: f"{i[0]} {i[1]} {i[2]}".strip())
        self.where.inputs[1].addItems(g.OPERATORS)
        self.where.changed.connect(self.refresh_sql)

        self.window_list = QListWidget()
        self.window_list.setMaximumHeight(90)
        wb = QHBoxLayout()
        wb.addWidget(small_button("+ окно…", self.add_window, secondary=False))
        wb.addWidget(small_button("− окно", self.remove_window))
        wb.addStretch()
        windows_box = QGroupBox("Именованные окна (WINDOW)")
        wl = QVBoxLayout(windows_box)
        wl.addWidget(self.window_list)
        wl.addLayout(wb)

        self.function_list = QListWidget()
        self.function_list.setMaximumHeight(120)
        fb = QHBoxLayout()
        fb.addWidget(small_button("+ функция…", self.add_function, secondary=False))
        fb.addWidget(small_button("− функция", self.remove_function))
        fb.addStretch()
        functions_box = QGroupBox("Оконные функции: RANK, DENSE_RANK, ROW_NUMBER, PERCENT_RANK, LAG, LEAD")
        fl = QVBoxLayout(functions_box)
        fl.addWidget(self.function_list)
        fl.addLayout(fb)

        self.top_enabled = QCheckBox("показать только первые")
        self.top_n = QSpinBox()
        self.top_n.setRange(1, 1000)
        self.top_by = QComboBox()
        self.order_by = QComboBox()
        self.order_dir = QComboBox()
        self.order_dir.addItems(["ASC", "DESC"])
        for w in (self.top_enabled,):
            w.toggled.connect(self.refresh_sql)
        self.top_n.valueChanged.connect(self.refresh_sql)
        for w in (self.top_by, self.order_by, self.order_dir):
            w.currentTextChanged.connect(self.refresh_sql)
        options = QHBoxLayout()
        options.addWidget(self.top_enabled)
        options.addWidget(self.top_n)
        options.addWidget(QLabel("строк в каждой группе по рангу"))
        options.addWidget(self.top_by, 1)
        options.addSpacing(20)
        options.addWidget(QLabel("ORDER BY результата"))
        options.addWidget(self.order_by, 1)
        options.addWidget(self.order_dir)

        head = QHBoxLayout()
        head.addWidget(QLabel("Источник"))
        head.addWidget(self.source, 1)
        head.addWidget(small_button("Пример: рейтинг испытаний и динамика F1", self.demo))
        cols_box = QGroupBox("Столбцы источника в результате")
        QVBoxLayout(cols_box).addWidget(self.columns)
        row1 = QHBoxLayout()
        row1.addWidget(cols_box, 1)
        row1.addWidget(self.where, 1)
        row2 = QHBoxLayout()
        row2.addWidget(windows_box, 1)
        row2.addWidget(functions_box, 2)
        config = QWidget()
        cl = QVBoxLayout(config)
        cl.addLayout(head)
        cl.addLayout(row1)
        cl.addLayout(row2)
        cl.addLayout(options)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(config)

        run = QPushButton("Выполнить")
        run.clicked.connect(self.execute)
        self.sql = sql_view(140)
        self.result = ResultPanel()
        self.result.model.cell_color = delta_color
        legend = QLabel("В столбцах delta_ и change_ рост выделен зелёным, падение — красным.")
        legend.setObjectName("subtitle")
        bottom = QWidget()
        bl = QVBoxLayout(bottom)
        sr = QHBoxLayout()
        sr.addWidget(self.sql, 1)
        sr.addWidget(run, alignment=Qt.AlignTop)
        bl.addLayout(sr)
        bl.addWidget(legend)
        bl.addWidget(self.result, 1)
        split = QSplitter(Qt.Vertical)
        split.addWidget(scroll)
        split.addWidget(bottom)
        split.setSizes([400, 400])
        QVBoxLayout(self).addWidget(split)
        self.load_source()

    def source_columns(self):
        return [c for c, _ in self.catalog.relation_columns(self.source.currentText())]

    # Смена источника
    def load_source(self):
        cols = self.source_columns()
        self.columns.clear()
        for c in cols:
            self.columns.addItem(c)
            item = self.columns.item(self.columns.count() - 1)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
        self.where.clear()
        self.where.set_options(0, cols)
        self.windows.clear()
        self.functions.clear()
        self.window_list.clear()
        self.function_list.clear()
        self.result.set_rows([], [])
        self.refresh_sql()

    def add_window(self):
        dialog = WindowDefDialog(self.db, self.source_columns(), f"w{len(self.windows) + 1}", self)
        if dialog.exec_() and dialog.result:
            if dialog.result[0] in [w[0] for w in self.windows]:
                QMessageBox.warning(self, "Окно", "Окно с таким именем уже есть.")
                return
            self.append_window(*dialog.result)

    def append_window(self, name, partition, order):
        self.windows.append((name, partition, order))
        text = self.db.render(g.window_definition(partition, order)) or "вся выборка"
        self.window_list.addItem(f"{name}: {text}")
        self.refresh_sql()

    def remove_window(self):
        r = self.window_list.currentRow()
        r = r if r >= 0 else len(self.windows) - 1
        if r < 0:
            return
        name = self.windows[r][0]
        if any(f"OVER \"{name}\"" in text for _, _, text in self.functions):
            QMessageBox.warning(self, "Окно", "Сначала удалите функции, которые используют это окно.")
            return
        self.windows.pop(r)
        self.window_list.takeItem(r)
        self.refresh_sql()

    def add_function(self):
        if not self.windows:
            QMessageBox.information(self, "Функция", "Сначала опишите окно кнопкой «+ окно…».")
            return
        dialog = FunctionDialog(self.db, self.source_columns(), self.windows, self)
        if dialog.exec_() and dialog.result:
            self.append_functions(dialog.result)

    def append_functions(self, items):
        taken = {a for a, _, _ in self.functions} | set(self.source_columns())
        for alias, _, _ in items:
            if alias in taken:
                QMessageBox.warning(self, "Функция", f"Столбец «{alias}» уже есть.")
                return
        for alias, expr, text in items:
            self.functions.append((alias, expr, text))
            self.function_list.addItem(f"{alias} = {text}")
        self.refresh_sql()

    def remove_function(self):
        r = self.function_list.currentRow()
        r = r if r >= 0 else len(self.functions) - 1
        if r >= 0:
            self.functions.pop(r)
            self.function_list.takeItem(r)
            self.refresh_sql()

    def sync_choices(self):
        ranks = [a for a, _, t in self.functions if t.split("(")[0] in ("rank", "dense_rank", "row_number")]
        outputs = checked(self.columns) + [a for a, _, _ in self.functions]
        for combo, items in ((self.top_by, ranks), (self.order_by, ["— без сортировки —"] + outputs)):
            current = combo.currentText()
            combo.blockSignals(True)
            combo.clear()
            combo.addItems(items)
            if current in items:
                combo.setCurrentText(current)
            combo.blockSignals(False)
        self.top_enabled.setEnabled(bool(ranks))

    def query(self):
        top = (self.top_by.currentText(), self.top_n.value()) if self.top_enabled.isChecked() and self.top_by.currentText() else None
        order_col = self.order_by.currentText()
        order = (order_col, self.order_dir.currentText()) if order_col and not order_col.startswith("—") else None
        conditions = [w for w in self.where.items if w[0]]
        return g.window_query(self.source.currentText(), checked(self.columns), conditions, self.windows,
                              [(a, e) for a, e, _ in self.functions], top, order)

    def refresh_sql(self, *_):
        if not hasattr(self, "sql"):
            return
        self.sync_choices()
        try:
            self.sql.setPlainText(self.db.render(self.query()))
        except AppError as e:
            self.sql.setPlainText(f"-- {e}")

    def execute(self):
        try:
            columns, rows, _ = self.db.run_select(self.query())
        except AppError as e:
            QMessageBox.critical(self, "Оконные функции", str(e))
            return
        self.result.set_rows(columns, rows)

    # Пример: рейтинг испытаний внутри эксперимента и динамика F1
    def demo(self):
        self.source.setCurrentText("trial")
        self.load_source()
        keep = {"trial_id", "experiment_id", "attempt", "outcome", "f1", "accuracy"}
        for i in range(self.columns.count()):
            item = self.columns.item(i)
            item.setCheckState(Qt.Checked if item.text() in keep else Qt.Unchecked)
        self.append_window("by_quality", ["experiment_id"], [("f1", "DESC")])
        self.append_window("by_attempt", ["experiment_id"], [("attempt", "ASC")])
        items = [("rank_quality", g.window_call("RANK", "by_quality")),
                 ("prev_f1", g.window_call("LAG", "by_attempt", "f1")),
                 ("delta_prev_f1", g.window_delta("LAG", "by_attempt", "f1")),
                 ("delta_vs_better", g.window_delta("LAG", "by_quality", "f1")),
                 ("change_prev_accuracy", g.window_percent("LAG", "by_attempt", "accuracy")),
                 ("next_f1", g.window_call("LEAD", "by_attempt", "f1"))]
        self.append_functions([(a, e, self.db.render(e)) for a, e in items])
        self.order_by.setCurrentText("experiment_id")
        self.execute()
