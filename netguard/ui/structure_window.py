from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
    QWidget,
)

from .. import sqlgen as g
from ..catalog import Catalog
from ..errors import AppError
from .widgets import checkable, checked, small_button, sql_view

TYPE_HINTS = ["text", "varchar(60)", "integer", "bigint", "smallint", "numeric(8,2)", "real", "boolean", "date",
              "timestamptz", "interval", "text[]", "integer[]"]


# Форма одного изменения структуры
class ActionDialog(QDialog):
    def __init__(self, db, title, fields, builder, parent=None, confirm_text="Добавить в пакет"):
        super().__init__(parent)
        self.db = db
        self.builder = builder
        self.statement = None
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(520)
        self.widgets = {}
        form = QFormLayout()
        for f in fields:
            w = self.make_widget(f)
            self.widgets[f["key"]] = w
            form.addRow(f["label"], w)
        for f in fields:
            if "depends" in f:
                source = self.widgets[f["depends"]]
                source.currentTextChanged.connect(lambda text, k=f["key"], fn=f["options_for"]: self.refill(k, fn(text)))
                self.refill(f["key"], f["options_for"](source.currentText()))
        self.preview = sql_view(90)
        add = QPushButton(confirm_text)
        add.clicked.connect(self.confirm)
        cancel = small_button("Отмена", self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(add)
        lay = QVBoxLayout(self)
        heading = QLabel(title)
        heading.setObjectName("title")
        lay.addWidget(heading)
        lay.addLayout(form)
        lay.addWidget(QLabel("Будет выполнено:"))
        lay.addWidget(self.preview)
        lay.addLayout(buttons)
        for w in self.widgets.values():
            for sig in ("textChanged", "currentTextChanged", "toggled", "itemChanged"):
                if isinstance(w, QPlainTextEdit) and sig != "textChanged":
                    continue
                if hasattr(w, sig):
                    getattr(w, sig).connect(self.update_preview)
        self.update_preview()

    def make_widget(self, f):
        kind = f.get("kind", "text")
        if kind == "text":
            w = QLineEdit(f.get("default", ""))
            w.setPlaceholderText(f.get("hint", ""))
        elif kind == "combo":
            w = QComboBox()
            w.setEditable(f.get("editable", False))
            w.addItems(f.get("options", []))
            if f.get("default"):
                w.setCurrentText(f["default"])
        elif kind == "check":
            w = QCheckBox(f.get("text", ""))
            w.setChecked(f.get("default", False))
        elif kind == "lines":
            w = QPlainTextEdit(f.get("default", ""))
            w.setPlaceholderText(f.get("hint", ""))
            w.setMaximumHeight(140)
        else:
            w = checkable(f.get("options", []))
            w.setMaximumHeight(120)
        return w

    def refill(self, key, options):
        w = self.widgets[key]
        w.clear()
        w.addItems(options)

    def values(self):
        out = {}
        for k, w in self.widgets.items():
            if isinstance(w, QLineEdit):
                out[k] = w.text()
            elif isinstance(w, QComboBox):
                out[k] = w.currentText().strip()
            elif isinstance(w, QCheckBox):
                out[k] = w.isChecked()
            elif isinstance(w, QPlainTextEdit):
                out[k] = w.toPlainText().splitlines()
            else:
                out[k] = checked(w)
        return out

    def update_preview(self):
        try:
            self.preview.setPlainText(self.db.render(self.builder(self.values())))
        except AppError as e:
            self.preview.setPlainText(f"-- {e}")

    def confirm(self):
        try:
            self.statement = self.builder(self.values())
        except AppError as e:
            QMessageBox.warning(self, "Проверьте поля", str(e))
            return
        self.accept()


# Окно изменения структуры БД
class StructureWindow(QDialog):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.catalog = Catalog(db)
        self.batch = []
        self.setWindowTitle("Структура базы данных — ALTER TABLE")
        self.setModal(True)
        self.resize(1200, 760)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Объект", "Описание"])
        self.tree.setColumnWidth(0, 260)
        self.tree.itemSelectionChanged.connect(self.selection_changed)
        self.selected = QLabel()
        self.selected.setObjectName("subtitle")

        actions = [
            ("Столбцы", [
                ("Добавить столбец", self.act_add_column), ("Переименовать столбец", self.act_rename_column),
                ("Изменить тип", self.act_change_type), ("NULL / NOT NULL", self.act_null),
                ("Значение по умолчанию", self.act_default), ("Удалить столбец", self.act_drop_column)]),
            ("Таблица", [("Переименовать таблицу", self.act_rename_table)]),
            ("Ограничения", [
                ("Добавить CHECK", self.act_check), ("Добавить UNIQUE", self.act_unique),
                ("Добавить внешний ключ", self.act_fk), ("Удалить ограничение", self.act_drop_constraint)]),
        ]
        right = QVBoxLayout()
        right.addWidget(self.selected)
        for title, buttons in actions:
            box = QGroupBox(title)
            grid = QGridLayout(box)
            for i, (text, slot) in enumerate(buttons):
                b = QPushButton(text)
                b.clicked.connect(slot)
                grid.addWidget(b, i // 2, i % 2)
            right.addWidget(box)
        right.addStretch()
        right_widget = QWidget()
        right_widget.setLayout(right)

        self.queue = QListWidget()
        self.queue.setMinimumHeight(120)
        apply = QPushButton("Применить пакет одной транзакцией")
        apply.clicked.connect(self.apply_batch)
        queue_buttons = QHBoxLayout()
        queue_buttons.addWidget(small_button("Убрать выбранное", self.remove_item))
        queue_buttons.addWidget(small_button("Очистить пакет", self.clear_batch))
        queue_buttons.addStretch()
        queue_buttons.addWidget(apply)
        queue_box = QGroupBox("Пакет изменений: выполняется целиком или откатывается целиком")
        ql = QVBoxLayout(queue_box)
        ql.addWidget(self.queue)
        ql.addLayout(queue_buttons)

        top = QSplitter()
        top.addWidget(self.tree)
        top.addWidget(right_widget)
        top.setSizes([640, 520])
        split = QSplitter(Qt.Vertical)
        split.addWidget(top)
        split.addWidget(queue_box)
        split.setSizes([520, 220])
        lay = QVBoxLayout(self)
        lay.addWidget(split)
        lay.addWidget(small_button("Закрыть", self.accept), alignment=Qt.AlignRight)
        self.reload_tree()

    # Дерево таблиц, столбцов и ограничений
    def reload_tree(self):
        self.tree.clear()
        try:
            for table in self.catalog.tables():
                node = QTreeWidgetItem([table, "таблица"])
                node.setData(0, Qt.UserRole, ("table", table, None))
                cols = QTreeWidgetItem(["Столбцы", ""])
                for name, typ, nullable, default in self.catalog.columns(table):
                    desc = typ + ("" if nullable else ", NOT NULL") + (f", DEFAULT {default}" if default else "")
                    item = QTreeWidgetItem([name, desc])
                    item.setData(0, Qt.UserRole, ("column", table, name))
                    cols.addChild(item)
                cons = QTreeWidgetItem(["Ограничения", ""])
                for name, kind, definition in self.catalog.constraints(table):
                    item = QTreeWidgetItem([name, f"{kind}: {definition}"])
                    item.setData(0, Qt.UserRole, ("constraint", table, name))
                    cons.addChild(item)
                node.addChildren([cols, cons])
                self.tree.addTopLevelItem(node)
                node.setExpanded(True)
                cols.setExpanded(True)
        except AppError as e:
            QMessageBox.critical(self, "Структура", str(e))
        if self.tree.topLevelItemCount():
            self.tree.setCurrentItem(self.tree.topLevelItem(0))

    def context(self):
        item = self.tree.currentItem()
        while item is not None and item.data(0, Qt.UserRole) is None:
            item = item.parent()
        return item.data(0, Qt.UserRole) if item else (None, None, None)

    def selection_changed(self):
        kind, table, name = self.context()
        self.selected.setText(f"Выбрано: таблица «{table}»" + (f", {name}" if name else "") if table else "Выберите таблицу")

    def table(self):
        table = self.context()[1]
        if not table:
            raise AppError("Сначала выберите таблицу в дереве слева.")
        return table

    def column(self):
        kind, _, name = self.context()
        return name if kind == "column" else ""

    def open_action(self, title, fields, builder):
        try:
            dialog = ActionDialog(self.db, title, fields, builder, self)
        except AppError as e:
            QMessageBox.warning(self, title, str(e))
            return
        if dialog.exec_() and dialog.statement is not None:
            self.batch.append(dialog.statement)
            self.queue.addItem(self.db.render(dialog.statement))

    def column_field(self, table):
        return {"key": "column", "label": "Столбец", "kind": "combo", "editable": True,
                "options": self.catalog.column_names(table), "default": self.column()}

    def type_options(self):
        return TYPE_HINTS + self.catalog.all_type_names()

    # Действия со столбцами
    def act_add_column(self):
        table = self.guard()
        if table:
            self.open_action(f"Новый столбец в «{table}»", [
                {"key": "name", "label": "Имя столбца", "hint": "например, comment"},
                {"key": "type", "label": "Тип", "kind": "combo", "editable": True, "options": self.type_options()},
                {"key": "default", "label": "DEFAULT", "hint": "необязательно"},
                {"key": "not_null", "label": "", "kind": "check", "text": "NOT NULL"},
            ], lambda v: g.add_column(table, v["name"], v["type"], v["not_null"], v["default"]))

    def act_rename_column(self):
        table = self.guard()
        if table:
            self.open_action("Переименование столбца", [
                self.column_field(table), {"key": "new", "label": "Новое имя"},
            ], lambda v: g.rename_column(table, g.required(v["column"], "Столбец"), v["new"]))

    def act_change_type(self):
        table = self.guard()
        if table:
            self.open_action("Изменение типа столбца", [
                self.column_field(table),
                {"key": "type", "label": "Новый тип", "kind": "combo", "editable": True, "options": self.type_options()},
                {"key": "convert", "label": "", "kind": "check", "text": "преобразовать значения (USING столбец::тип)"},
            ], lambda v: g.change_type(table, g.required(v["column"], "Столбец"), v["type"], v["convert"]))

    def act_null(self):
        table = self.guard()
        if table:
            self.open_action("NULL / NOT NULL", [
                self.column_field(table),
                {"key": "mode", "label": "Действие", "kind": "combo",
                 "options": ["запретить NULL (SET NOT NULL)", "разрешить NULL (DROP NOT NULL)"]},
            ], lambda v: g.set_not_null(table, g.required(v["column"], "Столбец"), v["mode"].startswith("запретить")))

    def act_default(self):
        table = self.guard()
        if table:
            self.open_action("Значение по умолчанию", [
                self.column_field(table),
                {"key": "value", "label": "DEFAULT", "hint": "пусто — убрать значение по умолчанию"},
            ], lambda v: g.set_default(table, g.required(v["column"], "Столбец"), v["value"]))

    def act_drop_column(self):
        table = self.guard()
        if table:
            self.open_action("Удаление столбца", [
                self.column_field(table),
                {"key": "cascade", "label": "", "kind": "check", "text": "CASCADE — удалить и зависимые объекты"},
            ], lambda v: g.drop_column(table, g.required(v["column"], "Столбец"), v["cascade"]))

    def act_rename_table(self):
        table = self.guard()
        if table:
            self.open_action(f"Переименование таблицы «{table}»", [{"key": "new", "label": "Новое имя"}],
                             lambda v: g.rename_table(table, v["new"]))

    # Действия с ограничениями
    def act_check(self):
        table = self.guard()
        if table:
            self.open_action("Ограничение CHECK", [
                {"key": "name", "label": "Имя ограничения", "default": f"{table}_extra_check"},
                {"key": "expr", "label": "Условие", "hint": "например: attempt <= 20"},
            ], lambda v: g.add_check(table, v["name"], v["expr"]))

    def act_unique(self):
        table = self.guard()
        if table:
            self.open_action("Ограничение UNIQUE", [
                {"key": "name", "label": "Имя ограничения", "default": f"{table}_extra_key"},
                {"key": "columns", "label": "Столбцы", "kind": "checks", "options": self.catalog.column_names(table)},
            ], lambda v: g.add_unique(table, v["name"], v["columns"]))

    def act_fk(self):
        table = self.guard()
        if table:
            tables = self.catalog.tables()
            self.open_action("Внешний ключ", [
                {"key": "name", "label": "Имя ограничения", "default": f"{table}_extra_fkey"},
                self.column_field(table),
                {"key": "ref_table", "label": "Ссылается на таблицу", "kind": "combo", "options": tables},
                {"key": "ref_column", "label": "столбец", "kind": "combo", "depends": "ref_table",
                 "options_for": self.catalog.column_names},
                {"key": "on_delete", "label": "ON DELETE", "kind": "combo", "options": g.FK_RULES},
                {"key": "on_update", "label": "ON UPDATE", "kind": "combo", "options": g.FK_RULES},
            ], lambda v: g.add_foreign_key(table, v["name"], g.required(v["column"], "Столбец"), v["ref_table"],
                                           g.required(v["ref_column"], "столбец"), v["on_delete"], v["on_update"]))

    def act_drop_constraint(self):
        table = self.guard()
        if table:
            kind, _, name = self.context()
            names = [c[0] for c in self.catalog.constraints(table)]
            self.open_action("Удаление ограничения", [
                {"key": "name", "label": "Ограничение", "kind": "combo", "options": names,
                 "default": name if kind == "constraint" else ""},
                {"key": "cascade", "label": "", "kind": "check", "text": "CASCADE"},
            ], lambda v: g.drop_constraint(table, g.required(v["name"], "Ограничение"), v["cascade"]))

    def guard(self):
        try:
            return self.table()
        except AppError as e:
            QMessageBox.information(self, "Структура", str(e))
            return None

    # Пакет изменений
    def remove_item(self):
        r = self.queue.currentRow()
        if r >= 0:
            self.queue.takeItem(r)
            self.batch.pop(r)

    def clear_batch(self):
        self.batch.clear()
        self.queue.clear()

    def apply_batch(self):
        if not self.batch:
            QMessageBox.information(self, "Пакет", "Пакет пуст — добавьте изменения кнопками справа.")
            return
        try:
            self.db.run_batch(self.batch)
        except AppError as e:
            QMessageBox.critical(self, "Пакет не применён", str(e))
            return
        count = len(self.batch)
        self.clear_batch()
        self.reload_tree()
        parent = self.parent()
        if parent is not None and hasattr(parent, "event_log"):
            parent.event_log(f"Применён пакет ALTER TABLE из {count} команд")
        QMessageBox.information(self, "Пакет применён", f"Выполнено команд: {count}. Транзакция зафиксирована (COMMIT).")
