from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QComboBox, QHBoxLayout, QHeaderView, QLabel, QListWidget, QListWidgetItem, QMessageBox, QTableWidget,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWizard, QWizardPage,
)

from .. import sqlgen as g
from ..catalog import Catalog
from ..errors import AppError
from .widgets import ResultPanel, small_button, sql_view

JOIN_HELP = {
    "INNER JOIN": "только строки, у которых есть пара в обеих таблицах",
    "LEFT JOIN": "все строки левой части + пары справа (нет пары — пусто)",
    "RIGHT JOIN": "все строки правой таблицы + пары слева",
    "FULL JOIN": "все строки обеих сторон, без пары — пусто",
    "CROSS JOIN": "каждая строка с каждой (декартово произведение)",
}


# Шаг 1: выбор таблиц
class TablesPage(QWizardPage):
    def __init__(self, catalog):
        super().__init__()
        self.setTitle("Шаг 1. Таблицы")
        self.setSubTitle("Отметьте таблицы и расположите их в порядке соединения. Первая — основная.")
        self.list = QListWidget()
        for t in catalog.tables():
            it = QListWidgetItem(t)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if t in ("experiment", "detector") else Qt.Unchecked)
            self.list.addItem(it)
        buttons = QVBoxLayout()
        buttons.addWidget(small_button("▲", lambda: self.shift(-1)))
        buttons.addWidget(small_button("▼", lambda: self.shift(1)))
        buttons.addStretch()
        lay = QHBoxLayout(self)
        lay.addWidget(self.list, 1)
        lay.addLayout(buttons)

    def shift(self, step):
        r = self.list.currentRow()
        if 0 <= r + step < self.list.count() and r >= 0:
            item = self.list.takeItem(r)
            self.list.insertItem(r + step, item)
            self.list.setCurrentRow(r + step)

    def chosen(self):
        names = [self.list.item(i).text() for i in range(self.list.count()) if self.list.item(i).checkState() == Qt.Checked]
        aliases, out = set(), []
        for name in names:
            alias = name[0]
            n = 2
            while alias in aliases:
                alias = f"{name[0]}{n}"
                n += 1
            aliases.add(alias)
            out.append((alias, name))
        return out

    def validatePage(self):
        if not self.chosen():
            QMessageBox.information(self, "Мастер", "Отметьте хотя бы одну таблицу.")
            return False
        return True


# Шаг 2: связи и типы соединений
class LinksPage(QWizardPage):
    def __init__(self, catalog):
        super().__init__()
        self.catalog = catalog
        self.setTitle("Шаг 2. Связи")
        self.setSubTitle("Для каждой присоединяемой таблицы выберите тип JOIN и поля. Поля по внешним ключам "
                         "подставлены автоматически.")
        self.grid = QTableWidget(0, 5)
        self.grid.setHorizontalHeaderLabels(["Таблица", "Тип соединения", "Левое поле", "= правое поле", "Смысл"])
        self.grid.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.grid.verticalHeader().setVisible(False)
        QVBoxLayout(self).addWidget(self.grid)

    def initializePage(self):
        tables = self.wizard().tables_page.chosen()
        links = self.catalog.links()
        self.grid.setRowCount(0)
        for i, (alias, table) in enumerate(tables[1:], 1):
            r = self.grid.rowCount()
            self.grid.insertRow(r)
            self.grid.setCellWidget(r, 0, QLabel(f"{table} AS {alias}"))
            kind = QComboBox()
            kind.addItems(g.JOINS)
            left = QComboBox()
            right = QComboBox()
            meaning = QLabel()
            prev = tables[:i]
            for pa, pt in prev:
                for c in self.catalog.column_names(pt):
                    left.addItem(f"{pa}.{c}", (pa, c))
            right.addItems(self.catalog.column_names(table))
            self.suggest(table, prev, links, left, right)
            kind.currentTextChanged.connect(lambda k, m=meaning, l=left, rr=right: self.describe(k, m, l, rr))
            self.describe(kind.currentText(), meaning, left, right)
            for c, w in enumerate((kind, left, right, meaning), 1):
                self.grid.setCellWidget(r, c, w)

    # Подстановка полей по внешним ключам
    @staticmethod
    def suggest(table, prev, links, left, right):
        for pa, pt in reversed(prev):
            for src, sc, dst, dc in links:
                pair = (pa, dc, sc) if (src == table and dst == pt) else (pa, sc, dc) if (dst == table and src == pt) else None
                if pair:
                    for i in range(left.count()):
                        if left.itemData(i) == (pair[0], pair[1]):
                            left.setCurrentIndex(i)
                    right.setCurrentText(pair[2])
                    return

    @staticmethod
    def describe(kind, label, left, right):
        label.setText(JOIN_HELP[kind])
        left.setEnabled(kind != "CROSS JOIN")
        right.setEnabled(kind != "CROSS JOIN")

    def links(self):
        tables = self.wizard().tables_page.chosen()
        out = {}
        for r, (alias, _) in enumerate(tables[1:]):
            kind, left, right = (self.grid.cellWidget(r, c) for c in (1, 2, 3))
            la, lc = left.currentData() or (None, None)
            out[alias] = (kind.currentText(), la, lc, right.currentText())
        return out


# Шаг 3: выбор столбцов
class ColumnsPage(QWizardPage):
    def __init__(self, catalog):
        super().__init__()
        self.catalog = catalog
        self.setTitle("Шаг 3. Столбцы результата")
        self.setSubTitle("Снимите отметки со столбцов, которые не нужны в сводной таблице.")
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        QVBoxLayout(self).addWidget(self.tree)

    def initializePage(self):
        self.tree.clear()
        for alias, table in self.wizard().tables_page.chosen():
            node = QTreeWidgetItem([f"{table} ({alias})"])
            node.setFlags(node.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
            for c in self.catalog.column_names(table):
                child = QTreeWidgetItem([c])
                child.setFlags(child.flags() | Qt.ItemIsUserCheckable)
                child.setCheckState(0, Qt.Checked)
                child.setData(0, Qt.UserRole, (alias, c))
                node.addChild(child)
            self.tree.addTopLevelItem(node)
            node.setCheckState(0, Qt.Checked)
            node.setExpanded(True)

    def columns(self):
        out = []
        for i in range(self.tree.topLevelItemCount()):
            node = self.tree.topLevelItem(i)
            for j in range(node.childCount()):
                child = node.child(j)
                if child.checkState(0) == Qt.Checked:
                    out.append(child.data(0, Qt.UserRole))
        return out


# Шаг 4: результат
class ResultPage(QWizardPage):
    def __init__(self, db):
        super().__init__()
        self.db = db
        self.setTitle("Шаг 4. Сводная таблица")
        self.setSubTitle("Щелчок по заголовку сортирует, строка фильтра сверху отбирает строки.")
        self.sql = sql_view(100)
        self.result = ResultPanel()
        lay = QVBoxLayout(self)
        lay.addWidget(self.sql)
        lay.addWidget(self.result, 1)

    def initializePage(self):
        w = self.wizard()
        try:
            query = g.join_query(w.tables_page.chosen(), w.links_page.links(), w.columns_page.columns())
            columns, rows, text = self.db.run_select(query)
        except AppError as e:
            self.sql.setPlainText(f"-- {e}")
            self.result.set_rows([], [])
            return
        self.sql.setPlainText(text)
        self.result.set_rows(columns, rows)


# Мастер соединений
class JoinWizard(QWizard):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        catalog = Catalog(db)
        self.setWindowTitle("Мастер соединений (JOIN)")
        self.setWizardStyle(QWizard.ModernStyle)
        self.setModal(True)
        self.resize(1150, 720)
        self.tables_page = TablesPage(catalog)
        self.links_page = LinksPage(catalog)
        self.columns_page = ColumnsPage(catalog)
        self.result_page = ResultPage(db)
        for page in (self.tables_page, self.links_page, self.columns_page, self.result_page):
            self.addPage(page)
        self.setButtonText(QWizard.NextButton, "Далее >")
        self.setButtonText(QWizard.BackButton, "< Назад")
        self.setButtonText(QWizard.FinishButton, "Готово")
        self.setButtonText(QWizard.CancelButton, "Отмена")
