from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QDialog, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
    QSplitter, QVBoxLayout, QWidget,
)

from .. import sqlgen as g
from ..catalog import Catalog
from ..errors import AppError
from .structure_window import TYPE_HINTS, ActionDialog
from .widgets import GridEditor, small_button, sql_view

KIND_MARK = {"ENUM": "◆ ENUM", "COMPOSITE": "▣ составной"}


# Окно с сеткой полей и предпросмотром SQL
class GridDialog(QDialog):
    def __init__(self, db, title, name_label, headers, kinds, options, builder, parent=None):
        super().__init__(parent)
        self.db = db
        self.builder = builder
        self.statement = None
        self.setWindowTitle(title)
        self.setModal(True)
        self.resize(700, 520)
        heading = QLabel(title)
        heading.setObjectName("title")
        self.name = QLineEdit()
        self.grid = GridEditor(headers, kinds, options, rows=2)
        self.preview = sql_view(100)
        self.name.textChanged.connect(self.update_preview)
        self.grid.changed.connect(self.update_preview)
        create = QPushButton("Создать")
        create.clicked.connect(self.confirm)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(small_button("Отмена", self.reject))
        buttons.addWidget(create)
        row = QHBoxLayout()
        row.addWidget(QLabel(name_label))
        row.addWidget(self.name, 1)
        lay = QVBoxLayout(self)
        lay.addWidget(heading)
        lay.addLayout(row)
        lay.addWidget(self.grid, 1)
        lay.addWidget(QLabel("Будет выполнено:"))
        lay.addWidget(self.preview)
        lay.addLayout(buttons)
        self.update_preview()

    def update_preview(self):
        try:
            self.preview.setPlainText(self.db.render(self.builder(self.name.text(), self.grid.rows())))
        except AppError as e:
            self.preview.setPlainText(f"-- {e}")

    def confirm(self):
        try:
            self.statement = self.builder(self.name.text(), self.grid.rows())
        except AppError as e:
            QMessageBox.warning(self, "Проверьте поля", str(e))
            return
        self.accept()


# Каталог пользовательских типов
class TypesWindow(QDialog):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.catalog = Catalog(db)
        self.setWindowTitle("Пользовательские типы данных")
        self.setModal(True)
        self.resize(1050, 640)

        toolbar = QHBoxLayout()
        for text, slot in (("Новый ENUM…", self.new_enum), ("Новый составной тип…", self.new_composite),
                           ("Новая таблица с этими типами…", self.new_table)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            toolbar.addWidget(b)
        toolbar.addStretch()
        toolbar.addWidget(small_button("Обновить", self.reload))

        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.show_type)
        self.header = QLabel()
        self.header.setObjectName("title")
        self.kind = QLabel()
        self.kind.setObjectName("subtitle")
        self.items = QListWidget()
        self.usage = QLabel()
        self.usage.setWordWrap(True)
        self.enum_box = self.button_box("Действия с перечислением", [
            ("Добавить значение…", self.enum_add), ("Переименовать значение…", self.enum_rename)])
        self.comp_box = self.button_box("Действия с составным типом", [
            ("Добавить поле…", self.attr_add), ("Переименовать поле…", self.attr_rename), ("Удалить поле…", self.attr_drop)])
        self.common_box = self.button_box("Тип целиком", [
            ("Переименовать тип…", self.rename_type), ("Удалить тип…", self.drop_type)])
        detail = QVBoxLayout()
        detail.addWidget(self.header)
        detail.addWidget(self.kind)
        detail.addWidget(QLabel("Состав:"))
        detail.addWidget(self.items, 1)
        detail.addWidget(self.usage)
        for box in (self.enum_box, self.comp_box, self.common_box):
            detail.addWidget(box)
        right = QWidget()
        right.setLayout(detail)
        split = QSplitter()
        split.addWidget(self.list)
        split.addWidget(right)
        split.setSizes([320, 730])
        lay = QVBoxLayout(self)
        lay.addLayout(toolbar)
        lay.addWidget(split, 1)
        lay.addWidget(small_button("Закрыть", self.accept), alignment=Qt.AlignRight)
        self.types = []
        self.reload()

    def button_box(self, title, buttons):
        box = QGroupBox(title)
        row = QHBoxLayout(box)
        for text, slot in buttons:
            b = QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        return box

    # Список типов
    def reload(self, select=None):
        current = select or (self.current()[0] if self.types and self.list.currentRow() >= 0 else None)
        try:
            self.types = self.catalog.types()
        except AppError as e:
            QMessageBox.critical(self, "Типы", str(e))
            return
        self.list.blockSignals(True)
        self.list.clear()
        for name, kind, _, _ in self.types:
            self.list.addItem(QListWidgetItem(f"{KIND_MARK[kind]}   {name}"))
        self.list.blockSignals(False)
        names = [t[0] for t in self.types]
        self.list.setCurrentRow(names.index(current) if current in names else 0)
        self.show_type(self.list.currentRow())

    def current(self):
        r = self.list.currentRow()
        return self.types[r] if 0 <= r < len(self.types) else (None, None, None, None)

    def show_type(self, _row=None):
        name, kind, content, usage = self.current()
        self.header.setText(name or "Типов нет")
        self.kind.setText({"ENUM": "Перечисление (ENUM): закрытый список значений",
                           "COMPOSITE": "Составной тип: несколько полей в одном столбце"}.get(kind, ""))
        self.items.clear()
        if kind == "ENUM":
            self.items.addItems(self.catalog.enum_labels(name))
        elif kind == "COMPOSITE":
            self.items.addItems([f"{f}  :  {t}" for f, t in self.catalog.fields(name)])
        self.usage.setText(f"Используется в столбцах: {usage or 'нигде'}")
        self.enum_box.setVisible(kind == "ENUM")
        self.comp_box.setVisible(kind == "COMPOSITE")
        self.common_box.setVisible(kind is not None)

    def run(self, statement, done, select=None):
        try:
            self.db.run_batch([statement])
        except AppError as e:
            QMessageBox.critical(self, "Не выполнено", str(e))
            return False
        parent = self.parent()
        if parent is not None and hasattr(parent, "event_log"):
            parent.event_log(done)
        self.reload(select)
        return True

    def ask(self, title, fields, builder):
        dialog = ActionDialog(self.db, title, fields, builder, self, confirm_text="Выполнить")
        return dialog.statement if dialog.exec_() else None

    # Создание типов и таблицы
    def new_enum(self):
        st = self.ask("Новый ENUM", [
            {"key": "name", "label": "Имя типа", "hint": "например, severity"},
            {"key": "values", "label": "Значения", "kind": "lines", "hint": "по одному в строке\nlow\nmedium\nhigh"},
        ], lambda v: g.create_enum(v["name"], v["values"]))
        if st is not None:
            self.run(st, "Создан ENUM", select=None)

    def new_composite(self):
        dialog = GridDialog(self.db, "Новый составной тип", "Имя типа", ["Поле", "Тип"], ["edit", "edit-combo"],
                            {1: TYPE_HINTS + self.catalog.all_type_names()}, g.create_composite, self)
        if dialog.exec_() and dialog.statement is not None:
            self.run(dialog.statement, "Создан составной тип")

    def new_table(self):
        dialog = GridDialog(self.db, "Новая таблица", "Имя таблицы", ["Столбец", "Тип", "NOT NULL", "PRIMARY KEY"],
                            ["edit", "edit-combo", "check", "check"], {1: self.catalog.all_type_names() + TYPE_HINTS},
                            g.create_table, self)
        if dialog.exec_() and dialog.statement is not None:
            self.run(dialog.statement, "Создана таблица с пользовательскими типами")

    # Изменение ENUM
    def enum_add(self):
        name = self.current()[0]
        labels = self.catalog.enum_labels(name)
        st = self.ask(f"Новое значение для {name}", [
            {"key": "value", "label": "Значение"},
            {"key": "place", "label": "Куда", "kind": "combo", "options": ["в конец", "BEFORE", "AFTER"]},
            {"key": "anchor", "label": "относительно", "kind": "combo", "options": labels},
        ], lambda v: g.enum_add(name, v["value"], v["place"], v["anchor"]))
        if st is not None:
            self.run(st, f"В {name} добавлено значение", select=name)

    def enum_rename(self):
        name = self.current()[0]
        st = self.ask(f"Переименование значения {name}", [
            {"key": "old", "label": "Значение", "kind": "combo", "options": self.catalog.enum_labels(name)},
            {"key": "new", "label": "Новое имя"},
        ], lambda v: g.enum_rename(name, v["old"], v["new"]))
        if st is not None:
            self.run(st, f"В {name} переименовано значение", select=name)

    # Изменение составного типа
    def attr_add(self):
        name = self.current()[0]
        st = self.ask(f"Новое поле в {name}", [
            {"key": "field", "label": "Имя поля"},
            {"key": "type", "label": "Тип", "kind": "combo", "editable": True, "options": TYPE_HINTS + self.catalog.all_type_names()},
        ], lambda v: g.attribute_add(name, v["field"], v["type"]))
        if st is not None:
            self.run(st, f"В {name} добавлено поле", select=name)

    def field_names(self, name):
        return [f for f, _ in self.catalog.fields(name)]

    def attr_rename(self):
        name = self.current()[0]
        st = self.ask(f"Переименование поля {name}", [
            {"key": "old", "label": "Поле", "kind": "combo", "options": self.field_names(name)},
            {"key": "new", "label": "Новое имя"},
        ], lambda v: g.attribute_rename(name, v["old"], v["new"]))
        if st is not None:
            self.run(st, f"В {name} переименовано поле", select=name)

    def attr_drop(self):
        name = self.current()[0]
        st = self.ask(f"Удаление поля из {name}", [
            {"key": "field", "label": "Поле", "kind": "combo", "options": self.field_names(name)},
            {"key": "cascade", "label": "", "kind": "check", "text": "CASCADE"},
        ], lambda v: g.attribute_drop(name, v["field"], v["cascade"]))
        if st is not None:
            self.run(st, f"Из {name} удалено поле", select=name)

    # Тип целиком
    def rename_type(self):
        name = self.current()[0]
        st = self.ask(f"Переименование типа {name}", [{"key": "new", "label": "Новое имя"}],
                      lambda v: g.type_rename(name, v["new"]))
        if st is not None:
            self.run(st, f"Тип {name} переименован")

    def drop_type(self):
        name = self.current()[0]
        st = self.ask(f"Удаление типа {name}", [
            {"key": "cascade", "label": "", "kind": "check", "text": "CASCADE — удалить и столбцы, которые его используют"},
        ], lambda v: g.type_drop(name, v["cascade"]))
        if st is not None:
            self.run(st, f"Тип {name} удалён")
