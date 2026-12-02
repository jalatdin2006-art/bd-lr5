from PyQt5.QtCore import QDate, Qt
from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPushButton, QSlider, QTabWidget, QVBoxLayout, QWidget,
)

from ..catalog import Catalog
from ..errors import AppError
from ..repository import TABLES
from .forms import date_edit
from .cte_tab import CteTab
from .join_wizard import JoinWizard
from .query_tab import QueryBuilderTab
from .row_dialog import RowDialog
from .search_tab import SearchTab
from .strings_dialog import StringsDialog
from .table_model import make_table
from .widgets import small_button
from .window_tab import WindowTab

ANY = "любой"


# Вкладка сводки испытаний
class SummaryTab(QWidget):
    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.search = QLineEdit()
        self.search.setPlaceholderText("часть названия эксперимента")
        self.vector = self.enum_filter("vector_kind")
        self.family = self.enum_filter("algo_family")
        self.outcome = self.enum_filter("trial_outcome")
        self.use_period = QCheckBox("ограничить период")
        self.date_from = date_edit(QDate(2025, 1, 1))
        self.date_to = date_edit()
        self.f1 = QSlider(Qt.Horizontal)
        self.f1.setRange(0, 100)
        self.f1_label = QLabel()
        self.gpu_only = QCheckBox("только на GPU")
        reset = QPushButton("Сбросить фильтры")
        reset.setObjectName("secondary")
        reset.clicked.connect(self.reset)

        form = QFormLayout()
        form.addRow("Поиск", self.search)
        form.addRow("Вектор атаки", self.vector)
        form.addRow("Семейство модели", self.family)
        form.addRow("Статус испытания", self.outcome)
        form.addRow("", self.use_period)
        form.addRow("с", self.date_from)
        form.addRow("по", self.date_to)
        form.addRow("F1 не ниже", self.f1_label)
        form.addRow(self.f1)
        form.addRow("", self.gpu_only)
        filters = QGroupBox("Фильтры")
        fl = QVBoxLayout(filters)
        fl.addLayout(form)
        fl.addStretch()
        fl.addWidget(reset)
        filters.setFixedWidth(340)

        self.view, self.model, self.proxy = make_table(self)
        self.stats = QLabel()
        self.stats.setObjectName("stats")
        right = QVBoxLayout()
        right.addWidget(self.view)
        right.addWidget(self.stats)
        layout = QHBoxLayout(self)
        layout.addWidget(filters)
        layout.addLayout(right, 1)

        self.search.textChanged.connect(self.reload)
        for c in (self.vector, self.family, self.outcome):
            c.currentIndexChanged.connect(self.reload)
        for w in (self.date_from, self.date_to):
            w.dateChanged.connect(self.reload)
        self.use_period.toggled.connect(self.reload)
        self.gpu_only.toggled.connect(self.reload)
        self.f1.valueChanged.connect(self.reload)
        self.reload()

    def enum_filter(self, type_name):
        c = QComboBox()
        c.addItem(ANY, None)
        for v in self.repo.enum_values(type_name):
            c.addItem(v, v)
        return c

    def filters(self):
        period = self.use_period.isChecked()
        f1 = self.f1.value() / 100
        return {
            "vector": self.vector.currentData(), "family": self.family.currentData(),
            "outcome": self.outcome.currentData(),
            "date_from": self.date_from.date().toPyDate() if period else None,
            "date_to": self.date_to.date().toPyDate() if period else None,
            "min_f1": f1 if f1 > 0 else None, "gpu_only": self.gpu_only.isChecked(),
            "text": self.search.text().strip() or None,
        }

    def reset(self):
        for c in (self.vector, self.family, self.outcome):
            c.setCurrentIndex(0)
        self.search.clear()
        self.use_period.setChecked(False)
        self.gpu_only.setChecked(False)
        self.f1.setValue(0)

    # Загрузка сводки по фильтрам
    def reload(self):
        self.f1_label.setText(f"{self.f1.value() / 100:.2f}" if self.f1.value() else "не важно")
        self.date_from.setEnabled(self.use_period.isChecked())
        self.date_to.setEnabled(self.use_period.isChecked())
        try:
            columns, rows = self.repo.summary(self.filters())
        except AppError as e:
            QMessageBox.critical(self, "Ошибка", str(e))
            return
        self.model.set_rows(columns, rows)
        f1_values = [float(r[columns.index("F1")]) for r in rows if r[columns.index("F1")] is not None]
        if f1_values:
            self.stats.setText(f"Испытаний: {len(rows)}   ·   средний F1: {sum(f1_values) / len(f1_values):.3f}"
                               f"   ·   лучший F1: {max(f1_values):.3f}")
        else:
            self.stats.setText(f"Испытаний: {len(rows)}")


# Вкладка таблиц с удалением записей
class TablesTab(QWidget):
    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.table = QComboBox()
        for name in Catalog(repo.db).tables():
            self.table.addItem(f"{TABLES.get(name, 'Таблица')} ({name})", name)
        self.table.currentIndexChanged.connect(self.reload)
        add_row = QPushButton("Добавить строку…")
        add_row.clicked.connect(self.add_row)
        delete = QPushButton("Удалить выбранную запись…")
        delete.setObjectName("danger")
        delete.clicked.connect(self.delete_selected)
        top = QHBoxLayout()
        top.addWidget(QLabel("Таблица:"))
        top.addWidget(self.table, 1)
        top.addWidget(add_row)
        top.addWidget(delete)
        note = QLabel("Перед удалением программа покажет, какие строки ссылаются на запись и что с ними сделает "
                      "PostgreSQL: CASCADE удалит их, SET NULL обнулит ссылку, RESTRICT запретит удаление.")
        note.setObjectName("subtitle")
        note.setWordWrap(True)
        self.view, self.model, self.proxy = make_table(self)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(note)
        layout.addWidget(self.view)
        self.reload()

    def reload(self):
        try:
            columns, rows = self.repo.table_rows(self.table.currentData())
        except AppError as e:
            QMessageBox.critical(self, "Ошибка", str(e))
            return
        self.model.set_rows(columns, rows)

    # Новая строка в выбранную таблицу
    def add_row(self):
        try:
            dialog = RowDialog(self.repo.db, self.table.currentData(), self)
        except AppError as e:
            QMessageBox.critical(self, "Ошибка", str(e))
            return
        if dialog.exec_():
            self.reload()

    # Удаление с проверкой ссылок
    def delete_selected(self):
        index = self.view.currentIndex()
        if not index.isValid():
            QMessageBox.information(self, "Удаление", "Выберите строку в таблице.")
            return
        row = self.model.row(self.proxy.mapToSource(index).row())
        table, key_column, key = self.table.currentData(), self.model.columns[0], row[0]
        try:
            deps = self.repo.dependants(table, key)
        except AppError as e:
            QMessageBox.critical(self, "Ошибка", str(e))
            return
        text = f"Удалить запись {key_column} = {key} из таблицы «{table}»?"
        if deps:
            text += "\n\nНа неё ссылаются:\n" + "\n".join(f"• {child}: {n} стр. — {rule}" for child, n, rule in deps)
        if QMessageBox.question(self, "Удаление", text) != QMessageBox.Yes:
            return
        try:
            self.repo.delete(table, key_column, key)
        except AppError as e:
            QMessageBox.warning(self, "Удаление отклонено (ROLLBACK)", str(e))
            return
        QMessageBox.information(self, "Удаление", "Запись удалена, связанные строки обработаны по правилам внешних ключей.")
        self.reload()


# Окно вывода данных
class DataWindow(QDialog):
    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Данные: испытания детекторов")
        self.setModal(True)
        self.resize(1360, 820)
        self.db = repo.db
        tabs = QTabWidget()
        for title, build in (("Сводка испытаний (JOIN)", lambda: SummaryTab(repo, self)),
                             ("Таблицы и ссылочная целостность", lambda: TablesTab(repo, self)),
                             ("Конструктор запросов", lambda: QueryBuilderTab(self.db, self)),
                             ("Оконные функции", lambda: WindowTab(self.db, self)),
                             ("Конструктор CTE (WITH)", lambda: CteTab(self.db, self)),
                             ("Поиск по тексту", lambda: SearchTab(self.db, self))):
            try:
                tabs.addTab(build(), title)
            except AppError as e:
                tabs.addTab(QLabel(f"Вкладка недоступна: {e}"), title)
        strings = QPushButton("Строковые функции…")
        strings.clicked.connect(lambda: StringsDialog(self.db, self).exec_())
        joins = QPushButton("Мастер соединений…")
        joins.clicked.connect(lambda: JoinWizard(self.db, self).exec_())
        bottom = QHBoxLayout()
        bottom.addWidget(strings)
        bottom.addWidget(joins)
        bottom.addStretch()
        bottom.addWidget(small_button("Закрыть", self.accept))
        layout = QVBoxLayout(self)
        layout.addWidget(tabs)
        layout.addLayout(bottom)
