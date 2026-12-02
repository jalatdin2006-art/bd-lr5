from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSplitter, QTabWidget, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

from .. import sqlgen as g
from ..catalog import Catalog
from ..errors import AppError
from .save_view_dialog import stamp
from .structure_window import ActionDialog
from .table_model import make_table
from .widgets import ResultPanel, small_button, sql_view

BRANCHES = {"VIEW": "Представления (VIEW)", "MATERIALIZED": "Материализованные (MATERIALIZED VIEW)"}


# Менеджер представлений
class ViewsWindow(QDialog):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.catalog = Catalog(db)
        self.views = {}
        self.setWindowTitle("Представления")
        self.setModal(True)
        self.resize(1250, 720)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Объект", "Состояние"])
        self.tree.setColumnWidth(0, 250)
        self.tree.currentItemChanged.connect(lambda *_: self.show_current())
        hint = QLabel("Новое представление сохраняется из конструктора запросов или конструктора CTE "
                      "кнопкой «Сохранить как представление…».")
        hint.setObjectName("subtitle")
        hint.setWordWrap(True)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(self.tree, 1)
        ll.addWidget(hint)

        self.title = QLabel()
        self.title.setObjectName("title")
        self.info = QLabel()
        self.info.setObjectName("subtitle")
        self.info.setWordWrap(True)
        self.refresh_btn = QPushButton("REFRESH — обновить данные")
        self.refresh_btn.clicked.connect(self.refresh_view)
        rename = QPushButton("Переименовать…")
        rename.clicked.connect(self.rename_view)
        drop = QPushButton("Удалить…")
        drop.setObjectName("danger")
        drop.clicked.connect(self.drop_view)
        actions = QHBoxLayout()
        for w in (self.refresh_btn, rename, drop):
            actions.addWidget(w)
        actions.addStretch()
        actions.addWidget(small_button("Обновить список", self.reload))

        self.data = ResultPanel()
        self.structure_view, self.structure, _ = make_table(self)
        self.definition = sql_view(10000)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.data, "Данные")
        self.tabs.addTab(self.structure_view, "Структура")
        self.tabs.addTab(self.definition, "Определение (SELECT)")
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.addWidget(self.title)
        rl.addWidget(self.info)
        rl.addLayout(actions)
        rl.addWidget(self.tabs, 1)

        split = QSplitter()
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([380, 870])
        lay = QVBoxLayout(self)
        lay.addWidget(split, 1)
        lay.addWidget(small_button("Закрыть", self.accept), alignment=Qt.AlignRight)
        self.reload()

    # Дерево представлений
    def reload(self, select=None):
        current = select or self.current()[0]
        try:
            rows = self.catalog.views()
        except AppError as e:
            QMessageBox.critical(self, "Представления", str(e))
            return
        self.views = {name: (kind, filled, comment, definition) for name, kind, filled, comment, definition in rows}
        self.tree.clear()
        target = None
        for kind, title in BRANCHES.items():
            branch = QTreeWidgetItem([title, ""])
            for name, (k, filled, comment, _) in self.views.items():
                if k == kind:
                    state = "по запросу" if kind == "VIEW" else ("снимок есть" if filled else "нет данных")
                    item = QTreeWidgetItem([name, state])
                    item.setData(0, Qt.UserRole, name)
                    branch.addChild(item)
                    if name == current:
                        target = item
            self.tree.addTopLevelItem(branch)
            branch.setExpanded(True)
        if target is None:
            for i in range(self.tree.topLevelItemCount()):
                if self.tree.topLevelItem(i).childCount():
                    target = self.tree.topLevelItem(i).child(0)
                    break
        if target is not None:
            self.tree.setCurrentItem(target)
        self.show_current()

    def current(self):
        item = self.tree.currentItem()
        name = item.data(0, Qt.UserRole) if item is not None else None
        return (name, self.views[name][0]) if name in self.views else (None, None)

    # Данные, структура и определение
    def show_current(self):
        name, kind = self.current()
        self.refresh_btn.setEnabled(kind == "MATERIALIZED")
        if not name:
            self.title.setText("Представлений пока нет")
            self.info.setText("")
            self.data.set_rows([], [])
            self.structure.set_rows([], [])
            self.definition.clear()
            return
        _, filled, comment, definition = self.views[name]
        self.title.setText(name)
        kind_text = "VIEW: данные вычисляются при каждом запросе" if kind == "VIEW" else \
            "MATERIALIZED VIEW: хранит снимок данных на момент последнего REFRESH"
        self.info.setText(f"{kind_text}.  {('Отметка: ' + comment) if comment else ''}")
        self.definition.setPlainText(definition or "")
        try:
            self.structure.set_rows(["Столбец", "Тип"], self.catalog.relation_columns(name))
        except AppError as e:
            QMessageBox.critical(self, "Структура", str(e))
        if kind == "MATERIALIZED" and not filled:
            self.data.set_rows(["Сообщение"], [("Снимок не заполнен — нажмите REFRESH",)])
            return
        try:
            columns, rows, _ = self.db.run_select(g.view_rows(name))
        except AppError as e:
            self.data.set_rows(["Ошибка"], [(str(e),)])
            return
        self.data.set_rows(columns, rows)

    def run(self, statements, select=None):
        try:
            self.db.run_batch(statements)
        except AppError as e:
            QMessageBox.critical(self, "Не выполнено", str(e))
            return False
        self.reload(select)
        return True

    # Обновление материализованного представления
    def refresh_view(self):
        name, kind = self.current()
        if name and kind == "MATERIALIZED":
            if self.run([g.refresh_view(name), g.comment_view(name, kind, stamp("обновлено (REFRESH)"))], name):
                parent = self.parent()
                if parent is not None and hasattr(parent, "event_log"):
                    parent.event_log(f"REFRESH MATERIALIZED VIEW {name}")

    def rename_view(self):
        name, kind = self.current()
        if not name:
            return
        dialog = ActionDialog(self.db, f"Переименование {name}", [{"key": "new", "label": "Новое имя"}],
                              lambda v: g.rename_view(name, kind, v["new"]), self, confirm_text="Переименовать")
        if dialog.exec_() and dialog.statement is not None:
            self.run([dialog.statement], dialog.values()["new"].strip())

    def drop_view(self):
        name, kind = self.current()
        if not name:
            return
        dialog = ActionDialog(self.db, f"Удаление {name}", [
            {"key": "cascade", "label": "", "kind": "check", "text": "CASCADE — удалить и зависящие объекты"}],
            lambda v: g.drop_view(name, kind, v["cascade"]), self, confirm_text="Удалить")
        if dialog.exec_() and dialog.statement is not None:
            self.run([dialog.statement])
