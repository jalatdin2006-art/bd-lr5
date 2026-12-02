import datetime as dt
from decimal import Decimal

from PyQt5.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PyQt5.QtGui import QColor, QFont
from PyQt5.QtWidgets import QAbstractItemView, QHeaderView, QTableView

EMPTY = "∅"


# Представление значения в ячейке
def display(value):
    if value is None:
        return EMPTY
    if isinstance(value, bool):
        return "да" if value else "нет"
    if isinstance(value, Decimal):
        if value.as_tuple().exponent < -4:
            value = round(value, 4)
        return format(value.normalize(), "f")
    if isinstance(value, dt.datetime):
        return value.strftime("%d.%m.%Y %H:%M")
    if isinstance(value, dt.date):
        return value.strftime("%d.%m.%Y")
    if isinstance(value, (list, tuple)):
        return ", ".join(map(str, value)) if value else "—"
    return str(value)


def sort_key(value):
    if value is None:
        return ""
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    return display(value)


# Модель строк результата
class RowsModel(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.columns, self.rows = [], []
        self.highlight = None
        self.cell_color = None

    def set_rows(self, columns, rows):
        self.beginResetModel()
        self.columns, self.rows = list(columns), list(rows)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        value = self.rows[index.row()][index.column()]
        if role == Qt.DisplayRole:
            return display(value)
        if role == Qt.UserRole:
            return sort_key(value)
        marked = self.highlight is not None and self.highlight(self.rows[index.row()])
        if role == Qt.BackgroundRole and marked:
            return QColor("#fff1cc")
        if role == Qt.FontRole and marked:
            font = QFont()
            font.setBold(True)
            return font
        if role == Qt.ForegroundRole and self.cell_color is not None and value is not None:
            color = self.cell_color(self.columns[index.column()], value)
            if color:
                return QColor(color)
        if role == Qt.ForegroundRole and value is None:
            return QColor("#9aa5b1")
        if role == Qt.TextAlignmentRole and isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role != Qt.DisplayRole:
            return None
        return self.columns[section] if orientation == Qt.Horizontal else section + 1

    def row(self, i):
        return self.rows[i]


# Таблица с сортировкой по щелчку на заголовке
def make_table(parent=None):
    model = RowsModel(parent)
    proxy = QSortFilterProxyModel(parent)
    proxy.setSourceModel(model)
    proxy.setSortRole(Qt.UserRole)
    view = QTableView(parent)
    view.setModel(proxy)
    view.setSortingEnabled(True)
    view.sortByColumn(-1, Qt.AscendingOrder)
    view.setAlternatingRowColors(True)
    view.setSelectionBehavior(QAbstractItemView.SelectRows)
    view.setSelectionMode(QAbstractItemView.SingleSelection)
    view.setEditTriggers(QAbstractItemView.NoEditTriggers)
    view.verticalHeader().setVisible(False)
    view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    view.horizontalHeader().setStretchLastSection(True)
    return view, model, proxy
