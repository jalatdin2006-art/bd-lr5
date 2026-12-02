from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QButtonGroup, QComboBox, QDialog, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox,
    QPushButton, QRadioButton, QSplitter, QVBoxLayout, QWidget,
)

from .. import sqlgen as g
from ..errors import AppError
from .query_tab import QueryBuilderTab
from .save_view_dialog import SaveViewDialog
from .widgets import ResultPanel, checkable, checked, small_button, sql_view


# Окно одного шага WITH: имя и запрос из конструктора
class StepDialog(QDialog):
    def __init__(self, db, steps, title, name="", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.resize(1250, 800)
        self.name = QLineEdit(name or "")
        prior = [(n, s["query"]) for n, s in steps.items()]
        self.builder = QueryBuilderTab(db, self, steps={n: s["columns"] for n, s in steps.items()},
                                       wrap=lambda q: g.with_query(prior, q))
        ok = QPushButton("Готово")
        ok.clicked.connect(self.accept)
        top = QHBoxLayout()
        if name is not None:
            top.addWidget(QLabel("Имя шага"))
            top.addWidget(self.name)
        top.addWidget(QLabel("Источник может быть таблицей, представлением или одним из предыдущих шагов."))
        top.addStretch()
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(small_button("Отмена", self.reject))
        buttons.addWidget(ok)
        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.builder, 1)
        lay.addLayout(buttons)


# Конструктор CTE (WITH)
class CteTab(QWidget):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.steps = {}
        self.final_query = None

        self.list = QListWidget()
        self.list.setMinimumWidth(320)
        steps_box = QGroupBox("1. Шаги WITH — именованные временные выборки")
        sl = QVBoxLayout(steps_box)
        sl.addWidget(self.list, 1)
        row = QHBoxLayout()
        row.addWidget(small_button("+ шаг…", self.add_step, secondary=False))
        row.addWidget(small_button("Показать шаг", self.preview_step))
        row.addWidget(small_button("− последний", self.remove_step))
        sl.addLayout(row)
        sl.addWidget(small_button("Пример: средний F1 по экспериментам → лучшие", self.demo))

        self.from_step = QRadioButton("SELECT по шагу — итоговый запрос из конструктора")
        self.set_op = QRadioButton("объединить шаги:")
        self.from_step.setChecked(True)
        modes = QButtonGroup(self)
        modes.addButton(self.from_step)
        modes.addButton(self.set_op)
        self.final_btn = small_button("Настроить итоговый запрос…", self.edit_final, secondary=False)
        self.final_label = QLabel("итоговый запрос не задан — будет SELECT * из последнего шага")
        self.final_label.setObjectName("subtitle")
        self.op = QComboBox()
        for op, meaning in g.SET_OPS.items():
            self.op.addItem(f"{op} — {meaning}", op)
        self.combine = checkable([])
        self.combine.setMaximumHeight(110)
        final_box = QGroupBox("2. Итог")
        fl = QVBoxLayout(final_box)
        fl.addWidget(self.from_step)
        fr = QHBoxLayout()
        fr.addWidget(self.final_btn)
        fr.addWidget(self.final_label, 1)
        fl.addLayout(fr)
        fl.addWidget(self.set_op)
        fl.addWidget(self.op)
        fl.addWidget(QLabel("Шаги для объединения (одинаковое число столбцов):"))
        fl.addWidget(self.combine)
        for w in (self.from_step, self.set_op):
            w.toggled.connect(self.update_sql)
        self.op.currentIndexChanged.connect(self.update_sql)
        self.combine.itemChanged.connect(self.update_sql)

        run = QPushButton("Выполнить WITH-запрос")
        run.clicked.connect(self.execute)
        save = small_button("Сохранить как представление…", self.save_view)
        actions = QHBoxLayout()
        actions.addWidget(run)
        actions.addWidget(save)
        actions.addStretch()
        self.sql = sql_view(220)
        self.result = ResultPanel()

        top = QSplitter()
        top.addWidget(steps_box)
        top.addWidget(final_box)
        top.setSizes([520, 760])
        bottom = QWidget()
        bl = QVBoxLayout(bottom)
        bl.addLayout(actions)
        bl.addWidget(self.sql)
        bl.addWidget(self.result, 1)
        split = QSplitter(Qt.Vertical)
        split.addWidget(top)
        split.addWidget(bottom)
        split.setSizes([300, 460])
        QVBoxLayout(self).addWidget(split)

    def prior(self):
        return [(n, s["query"]) for n, s in self.steps.items()]

    # Новый шаг
    def add_step(self):
        dialog = StepDialog(self.db, self.steps, "Новый шаг WITH", f"step{len(self.steps) + 1}", self)
        if dialog.exec_():
            self.store_step(dialog.name.text().strip(), dialog.builder.spec())

    def store_step(self, name, spec):
        try:
            g.ident(name, "имя шага")
            if name in self.steps:
                raise AppError(f"Шаг «{name}» уже есть.")
            query = g.select(spec)
            columns, _ = self.db.query(g.with_query(self.prior() + [(name, query)], g.step_preview(name, 0)))
        except AppError as e:
            QMessageBox.warning(self, "Шаг не добавлен", str(e))
            return False
        self.steps[name] = {"query": query, "columns": columns}
        self.list.addItem(f"{name}  ({', '.join(columns)})")
        self.combine.addItem(name)
        item = self.combine.item(self.combine.count() - 1)
        item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
        item.setCheckState(Qt.Unchecked)
        self.update_sql()
        return True

    def remove_step(self):
        if self.steps:
            name = list(self.steps)[-1]
            del self.steps[name]
            self.list.takeItem(self.list.count() - 1)
            self.combine.takeItem(self.combine.count() - 1)
            self.final_query = None
            self.final_label.setText("итоговый запрос сброшен")
            self.update_sql()

    def preview_step(self):
        r = self.list.currentRow()
        if r < 0:
            return
        name = list(self.steps)[r]
        self.run(g.with_query(self.prior(), g.step_preview(name)))

    # Итоговый запрос по шагам
    def edit_final(self):
        if not self.steps:
            QMessageBox.information(self, "Итог", "Сначала добавьте хотя бы один шаг.")
            return
        dialog = StepDialog(self.db, self.steps, "Итоговый SELECT", None, self)
        dialog.builder.table.setCurrentText(list(self.steps)[-1])
        if dialog.exec_():
            try:
                self.final_query = g.select(dialog.builder.spec())
            except AppError as e:
                QMessageBox.warning(self, "Итог", str(e))
                return
            self.final_label.setText("итоговый запрос задан в конструкторе")
            self.from_step.setChecked(True)
            self.update_sql()

    def final(self):
        if not self.steps:
            raise AppError("Добавьте хотя бы один шаг WITH.")
        if self.set_op.isChecked():
            names = checked(self.combine)
            widths = {len(self.steps[n]["columns"]) for n in names}
            if len(widths) > 1:
                raise AppError("У объединяемых шагов разное число столбцов.")
            return g.combine_steps(self.op.currentData(), names)
        return self.final_query or g.step_preview(list(self.steps)[-1])

    def full_query(self):
        return g.with_query(self.prior(), self.final())

    def update_sql(self, *_):
        try:
            self.sql.setPlainText(self.db.render(self.full_query()))
        except AppError as e:
            self.sql.setPlainText(f"-- {e}")

    def run(self, query):
        try:
            columns, rows, text = self.db.run_select(query)
        except AppError as e:
            QMessageBox.critical(self, "WITH-запрос", str(e))
            return
        self.sql.setPlainText(text)
        self.result.set_rows(columns, rows)

    def execute(self):
        try:
            query = self.full_query()
        except AppError as e:
            QMessageBox.warning(self, "WITH-запрос", str(e))
            return
        self.run(query)

    def save_view(self):
        try:
            query = self.full_query()
        except AppError as e:
            QMessageBox.warning(self, "Представление", str(e))
            return
        SaveViewDialog(self.db, query, self).exec_()

    # Пример из двух шагов
    def demo(self):
        self.steps.clear()
        self.list.clear()
        self.combine.clear()
        s1 = g.QuerySpec("trial", ["experiment_id"], [("COUNT", "*", "runs"), ("AVG", "f1", "avg_f1")],
                         group_by=["experiment_id"])
        s2 = g.QuerySpec("exp_stats", ["experiment_id", "runs", "avg_f1"],
                         conditions=[("AND", "avg_f1", ">=", "0.9")], from_step=True)
        for name, spec in (("exp_stats", s1), ("strong", s2)):
            if not self.store_step(name, spec):
                return
        self.final_query = g.select(g.QuerySpec("strong", ["experiment_id", "avg_f1", "runs"],
                                                order_by=[("avg_f1", "DESC")], from_step=True))
        self.final_label.setText("итог: шаг strong, сортировка по avg_f1")
        self.from_step.setChecked(True)
        self.execute()
