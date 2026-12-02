from PyQt5.QtCore import QDate, QDateTime
from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QDateEdit, QDateTimeEdit, QDialog, QDoubleSpinBox, QFormLayout, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QTextEdit, QVBoxLayout, QWidget,
)

from ..errors import AppError

NOT_SET = "— не назначен —"


def text_or_none(edit):
    value = edit.text().strip()
    return value or None


def split_list(edit):
    return [p.strip() for p in edit.text().split(",") if p.strip()]


def date_edit(value=None):
    w = QDateEdit(value or QDate.currentDate())
    w.setCalendarPopup(True)
    w.setDisplayFormat("dd.MM.yyyy")
    return w


def to_date(edit):
    return edit.date().toPyDate()


# Общая форма добавления записи
class EntityForm(QDialog):
    title = ""
    table = ""
    hint = ""

    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.setWindowTitle(self.title)
        self.setModal(True)
        self.setMinimumWidth(500)
        self.form = QFormLayout()
        self.form.setVerticalSpacing(10)
        header = QLabel(self.title)
        header.setObjectName("title")
        save = QPushButton("Сохранить")
        save.clicked.connect(self.save)
        cancel = QPushButton("Закрыть")
        cancel.setObjectName("secondary")
        cancel.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        layout = QVBoxLayout(self)
        layout.addWidget(header)
        if self.hint:
            note = QLabel(self.hint)
            note.setObjectName("subtitle")
            note.setWordWrap(True)
            layout.addWidget(note)
        layout.addLayout(self.form)
        layout.addLayout(buttons)
        self.build()

    def build(self):
        raise NotImplementedError

    def values(self):
        raise NotImplementedError

    def combo(self, kind, optional=False):
        c = QComboBox()
        if optional:
            c.addItem(NOT_SET, None)
        for key, label in self.repo.lookup(kind):
            c.addItem(label, key)
        return c

    def enum_combo(self, type_name):
        c = QComboBox()
        c.addItems(self.repo.enum_values(type_name))
        return c

    # Сохранение через параметризованный INSERT
    def save(self):
        try:
            self.repo.insert(self.table, self.values())
        except AppError as e:
            QMessageBox.critical(self, "Запись не сохранена (ROLLBACK)", str(e))
            return
        QMessageBox.information(self, "Готово", "Запись сохранена.")
        self.accept()


class AnalystForm(EntityForm):
    title = "Новый аналитик"
    table = "analyst"

    def build(self):
        self.full_name = QLineEdit()
        self.email = QLineEdit()
        self.email.setPlaceholderText("name@company.ru")
        self.hired_on = date_edit()
        self.form.addRow("ФИО *", self.full_name)
        self.form.addRow("E-mail *", self.email)
        self.form.addRow("Дата найма", self.hired_on)

    def values(self):
        return {"full_name": text_or_none(self.full_name), "email": text_or_none(self.email),
                "hired_on": to_date(self.hired_on)}


class DetectorForm(EntityForm):
    title = "Новый детектор (модель ИИ)"
    table = "detector"
    hint = "Код — заглавные латинские буквы, цифры, «_» или «-», например GBM-EDGE."

    def build(self):
        self.code = QLineEdit()
        self.title_edit = QLineEdit()
        self.family = self.enum_combo("algo_family")
        self.params = QLineEdit()
        self.params.setPlaceholderText("целое число, например 250000")
        self.active = QCheckBox("используется в продакшене")
        self.active.setChecked(True)
        self.labels = QLineEdit()
        self.labels.setPlaceholderText("через запятую: edge, gpu")
        self.form.addRow("Код *", self.code)
        self.form.addRow("Название *", self.title_edit)
        self.form.addRow("Семейство алгоритма *", self.family)
        self.form.addRow("Число параметров", self.params)
        self.form.addRow("", self.active)
        self.form.addRow("Метки (массив)", self.labels)

    def values(self):
        return {"code": text_or_none(self.code), "title": text_or_none(self.title_edit),
                "family": self.family.currentText(), "params_count": text_or_none(self.params),
                "is_active": self.active.isChecked(), "labels": split_list(self.labels)}


class CaptureForm(EntityForm):
    title = "Новый захват трафика"
    table = "traffic_capture"

    def build(self):
        self.name = QLineEdit()
        box = QWidget()
        grid = QGridLayout(box)
        grid.setContentsMargins(0, 0, 0, 0)
        self.vectors = []
        for i, v in enumerate(self.repo.enum_values("vector_kind")):
            cb = QCheckBox(v)
            grid.addWidget(cb, i // 2, i % 2)
            self.vectors.append(cb)
        self.packets = QLineEdit()
        self.packets.setPlaceholderText("млн пакетов, например 12.5")
        self.ports = QLineEdit()
        self.ports.setPlaceholderText("через запятую: 80, 443, 53")
        self.date_from = date_edit(QDate.currentDate().addDays(-7))
        self.date_to = date_edit()
        self.form.addRow("Название *", self.name)
        self.form.addRow("Векторы атак (ENUM[]) *", box)
        self.form.addRow("Объём, млн пакетов *", self.packets)
        self.form.addRow("Целевые порты (integer[])", self.ports)
        self.form.addRow("Начало захвата *", self.date_from)
        self.form.addRow("Окончание захвата *", self.date_to)

    def values(self):
        return {"capture_name": text_or_none(self.name), "vectors": [c.text() for c in self.vectors if c.isChecked()],
                "packets_mln": text_or_none(self.packets), "target_ports": split_list(self.ports),
                "captured_from": to_date(self.date_from), "captured_to": to_date(self.date_to)}


class ExperimentForm(EntityForm):
    title = "Новый эксперимент"
    table = "experiment"

    def build(self):
        self.detector = self.combo("detector")
        self.capture = self.combo("traffic_capture")
        self.owner = self.combo("analyst", optional=True)
        self.name = QLineEdit()
        self.vector = self.enum_combo("vector_kind")
        self.hypothesis = QTextEdit()
        self.hypothesis.setFixedHeight(70)
        self.launched = date_edit()
        self.form.addRow("Детектор (FK) *", self.detector)
        self.form.addRow("Захват трафика (FK) *", self.capture)
        self.form.addRow("Ответственный (FK)", self.owner)
        self.form.addRow("Название *", self.name)
        self.form.addRow("Целевой вектор *", self.vector)
        self.form.addRow("Гипотеза", self.hypothesis)
        self.form.addRow("Дата запуска", self.launched)

    def values(self):
        return {"detector_id": self.detector.currentData(), "capture_id": self.capture.currentData(),
                "owner_id": self.owner.currentData(), "name": text_or_none(self.name),
                "focus_vector": self.vector.currentText(),
                "hypothesis": self.hypothesis.toPlainText().strip() or None, "launched_on": to_date(self.launched)}


class TrialForm(EntityForm):
    title = "Новое испытание"
    table = "trial"
    hint = "Для статуса finished обязательно укажите accuracy и F1. Метрики — числа от 0 до 1."

    def build(self):
        self.experiment = self.combo("experiment")
        self.attempt = QSpinBox()
        self.attempt.setRange(1, 99)
        self.outcome = self.enum_combo("trial_outcome")
        self.started = QDateTimeEdit(QDateTime.currentDateTime())
        self.started.setCalendarPopup(True)
        self.started.setDisplayFormat("dd.MM.yyyy HH:mm")
        self.train_time = QLineEdit()
        self.train_time.setPlaceholderText("01:30:00 или 2 hours 15 minutes")
        self.accuracy = QLineEdit()
        self.f1 = QLineEdit()
        self.fp_rate = QLineEdit()
        self.threshold = QDoubleSpinBox()
        self.threshold.setRange(0, 1)
        self.threshold.setSingleStep(0.05)
        self.threshold.setValue(0.5)
        self.gpu = QCheckBox("обучение на GPU")
        self.features = QLineEdit()
        self.features.setPlaceholderText("через запятую: syn_rate, ttl")
        for w in (self.accuracy, self.f1, self.fp_rate):
            w.setPlaceholderText("0 … 1")
        self.form.addRow("Эксперимент (FK) *", self.experiment)
        self.form.addRow("Номер попытки *", self.attempt)
        self.form.addRow("Статус *", self.outcome)
        self.form.addRow("Начало", self.started)
        self.form.addRow("Время обучения (interval)", self.train_time)
        self.form.addRow("Accuracy", self.accuracy)
        self.form.addRow("F1", self.f1)
        self.form.addRow("Доля ложных срабатываний", self.fp_rate)
        self.form.addRow("Порог решения", self.threshold)
        self.form.addRow("", self.gpu)
        self.form.addRow("Важные признаки (text[])", self.features)

    def values(self):
        return {"experiment_id": self.experiment.currentData(), "attempt": self.attempt.value(),
                "outcome": self.outcome.currentText(), "started": self.started.dateTime().toPyDateTime(),
                "train_time": text_or_none(self.train_time), "accuracy": text_or_none(self.accuracy),
                "f1": text_or_none(self.f1), "fp_rate": text_or_none(self.fp_rate),
                "threshold": round(self.threshold.value(), 2), "used_gpu": self.gpu.isChecked(),
                "top_features": split_list(self.features)}


FORMS = [
    ("Аналитик", AnalystForm, None),
    ("Детектор (модель ИИ)", DetectorForm, None),
    ("Захват трафика", CaptureForm, None),
    ("Эксперимент", ExperimentForm, ("detector", "traffic_capture")),
    ("Испытание", TrialForm, ("experiment",)),
]
