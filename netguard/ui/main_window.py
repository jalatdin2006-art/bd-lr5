import logging
from datetime import datetime

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QAction, QHBoxLayout, QLabel, QListWidget, QMainWindow, QMenu, QMessageBox, QStyle, QToolBar, QToolButton,
    QVBoxLayout, QWidget,
)

from ..config import ConnectionSettings
from ..db import Database
from ..errors import AppError
from ..repository import Repository
from .connection_dialog import ConnectionDialog
from .data_window import DataWindow
from .forms import FORMS
from .structure_window import StructureWindow
from .types_window import TypesWindow
from .views_window import ViewsWindow

log = logging.getLogger("netguard.ui")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.db = Database()
        self.repo = Repository(self.db)
        self.settings = ConnectionSettings.load()
        self.setWindowTitle("NetGuard MLOps — эксперименты ИИ по обнаружению DDoS")
        self.resize(980, 620)
        self.build_actions()
        self.build_central()
        self.status = QLabel()
        self.statusBar().addPermanentWidget(self.status)
        self.set_connected(False)

    def icon(self, name):
        return self.style().standardIcon(getattr(QStyle, name))

    # Меню и панель инструментов
    def build_actions(self):
        self.act_connect = QAction(self.icon("SP_DriveNetIcon"), "Подключение…", self)
        self.act_connect.triggered.connect(self.connect_db)
        self.act_disconnect = QAction("Отключиться", self)
        self.act_disconnect.triggered.connect(self.disconnect_db)
        self.act_schema = QAction(self.icon("SP_FileDialogNewFolder"), "Создать схему и таблицы", self)
        self.act_schema.triggered.connect(self.create_schema)
        self.act_show = QAction(self.icon("SP_FileDialogDetailedView"), "Показать данные", self)
        self.act_show.triggered.connect(self.show_data)
        self.act_structure = QAction(self.icon("SP_FileDialogContentsView"), "Структура БД (ALTER)", self)
        self.act_structure.triggered.connect(self.open_structure)
        self.act_types = QAction(self.icon("SP_FileDialogListView"), "Типы данных", self)
        self.act_types.triggered.connect(self.open_types)
        self.act_views = QAction(self.icon("SP_DesktopIcon"), "Представления", self)
        self.act_views.triggered.connect(self.open_views)
        self.act_demo = QAction(self.icon("SP_DialogApplyButton"), "Загрузить пример данных", self)
        self.act_demo.triggered.connect(self.load_demo)
        exit_action = QAction("Выход", self)
        exit_action.triggered.connect(self.close)

        self.insert_menu = QMenu("Внести данные", self)
        for title, form, requires in FORMS:
            action = self.insert_menu.addAction(title)
            action.triggered.connect(lambda _=False, f=form, r=requires, t=title: self.open_form(f, r, t))
        self.insert_button = QToolButton()
        self.insert_button.setText("Внести данные")
        self.insert_button.setIcon(self.icon("SP_FileIcon"))
        self.insert_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.insert_button.setMenu(self.insert_menu)
        self.insert_button.setPopupMode(QToolButton.InstantPopup)

        file_menu = self.menuBar().addMenu("Файл")
        file_menu.addAction(self.act_connect)
        file_menu.addAction(self.act_disconnect)
        file_menu.addSeparator()
        file_menu.addAction(exit_action)
        data_menu = self.menuBar().addMenu("Данные")
        data_menu.addAction(self.act_schema)
        data_menu.addAction(self.act_structure)
        data_menu.addAction(self.act_types)
        data_menu.addMenu(self.insert_menu)
        data_menu.addAction(self.act_show)
        data_menu.addAction(self.act_views)
        data_menu.addAction(self.act_demo)

        bar = QToolBar("Действия")
        bar.setMovable(False)
        bar.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        bar.addAction(self.act_connect)
        bar.addSeparator()
        bar.addAction(self.act_schema)
        bar.addAction(self.act_structure)
        bar.addAction(self.act_types)
        bar.addWidget(self.insert_button)
        bar.addAction(self.act_show)
        bar.addAction(self.act_views)
        bar.addSeparator()
        bar.addAction(self.act_demo)
        self.addToolBar(bar)

    # Центральная панель
    def build_central(self):
        title = QLabel("Журнал ML-экспериментов по обнаружению DDoS")
        title.setObjectName("title")
        subtitle = QLabel("Детекторы, захваты сетевого трафика, эксперименты и испытания моделей в PostgreSQL")
        subtitle.setObjectName("subtitle")
        self.cards = {}
        cards = QHBoxLayout()
        for key, caption in (("detector", "Детекторы"), ("experiment", "Эксперименты"), ("trial", "Испытания")):
            card = QLabel()
            card.setObjectName("card")
            card.setAlignment(Qt.AlignCenter)
            self.cards[key] = (card, caption)
            cards.addWidget(card)
        self.journal = QListWidget()
        journal_title = QLabel("События сессии")
        journal_title.setObjectName("subtitle")
        layout = QVBoxLayout()
        layout.setContentsMargins(20, 16, 20, 16)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(10)
        layout.addLayout(cards)
        layout.addSpacing(10)
        layout.addWidget(journal_title)
        layout.addWidget(self.journal, 1)
        central = QWidget()
        central.setLayout(layout)
        self.setCentralWidget(central)

    def event_log(self, text):
        self.journal.insertItem(0, f"{datetime.now():%H:%M:%S}  {text}")

    def set_connected(self, ok):
        for a in (self.act_schema, self.act_structure, self.act_types, self.act_show, self.act_views, self.act_demo,
                  self.act_disconnect):
            a.setEnabled(ok)
        self.insert_button.setEnabled(ok)
        self.insert_menu.setEnabled(ok)
        s = self.settings
        self.status.setText(f"● подключено: {s.user}@{s.host}:{s.port}/{s.dbname}" if ok else "○ нет подключения")
        self.refresh_cards()

    # Счётчики на карточках
    def refresh_cards(self):
        for key, (card, caption) in self.cards.items():
            value = "—"
            if self.db.is_open:
                try:
                    value = self.db.query(f"SELECT count(*) FROM {key}")[1][0][0]
                except AppError:
                    value = "нет таблицы"
            card.setText(f"<span style='font-size:20pt;color:#0f766e'><b>{value}</b></span><br>{caption}")

    # Подключение по сохранённым настройкам
    def try_saved_connection(self):
        if not self.settings.password:
            return
        try:
            self.db.open(self.settings)
        except AppError as e:
            self.event_log(f"Автоподключение не удалось: {e}")
            return
        self.event_log(f"Подключено к базе {self.settings.dbname}")
        self.set_connected(True)

    def connect_db(self):
        dialog = ConnectionDialog(self.settings, self)
        if dialog.exec_() != dialog.Accepted:
            return
        settings = dialog.settings()
        try:
            self.db.open(settings)
        except AppError as e:
            QMessageBox.critical(self, "Подключение", str(e))
            self.event_log("Ошибка подключения")
            self.set_connected(False)
            return
        self.settings = settings
        if dialog.remember.isChecked():
            settings.save()
        self.event_log(f"Подключено к базе {settings.dbname}")
        self.set_connected(True)

    def disconnect_db(self):
        self.db.close()
        self.event_log("Соединение закрыто")
        self.set_connected(False)

    # Создание схемы
    def create_schema(self):
        answer = QMessageBox.question(self, "Создать схему", "Схема netguard будет создана заново, "
                                                             "существующие данные в ней удалятся. Продолжить?")
        if answer != QMessageBox.Yes:
            return
        try:
            self.db.run_script("schema.sql")
        except AppError as e:
            QMessageBox.critical(self, "Создание схемы", str(e))
            return
        self.event_log("Создана схема netguard: 3 ENUM-типа и 5 таблиц")
        self.refresh_cards()

    def load_demo(self):
        try:
            self.db.run_script("demo_data.sql")
        except AppError as e:
            QMessageBox.critical(self, "Пример данных", str(e))
            return
        self.event_log("Загружен пример данных")
        self.refresh_cards()

    # Открытие формы ввода
    def open_form(self, form_cls, requires, title):
        try:
            for kind in requires or ():
                if not self.repo.lookup(kind):
                    QMessageBox.information(self, title, "Сначала добавьте связанные записи: детектор, захват "
                                                         "трафика и эксперимент — в зависимости от формы.")
                    return
            form = form_cls(self.repo, self)
        except AppError as e:
            QMessageBox.critical(self, title, str(e))
            return
        if form.exec_() == form.Accepted:
            self.event_log(f"Добавлена запись: {title}")
            self.refresh_cards()

    # Представления
    def open_views(self):
        try:
            window = ViewsWindow(self.db, self)
        except AppError as e:
            QMessageBox.critical(self, "Представления", str(e))
            return
        window.exec_()

    # Пользовательские типы
    def open_types(self):
        try:
            window = TypesWindow(self.db, self)
        except AppError as e:
            QMessageBox.critical(self, "Типы данных", str(e))
            return
        window.exec_()

    # Изменение структуры
    def open_structure(self):
        try:
            window = StructureWindow(self.db, self)
        except AppError as e:
            QMessageBox.critical(self, "Структура", str(e))
            return
        window.exec_()
        self.refresh_cards()

    def show_data(self):
        try:
            window = DataWindow(self.repo, self)
        except AppError as e:
            QMessageBox.critical(self, "Данные", str(e))
            return
        window.exec_()
        self.refresh_cards()

    def closeEvent(self, event):
        self.db.close()
        log.info("Приложение закрыто")
        super().closeEvent(event)
