from PyQt5.QtGui import QColor, QPalette

ACCENT = "#0f766e"

STYLE = """
QWidget { font-family: "Segoe UI", "Noto Sans", sans-serif; font-size: 10pt; color: #1f2933; }
QMainWindow, QDialog { background: #f3f5f7; }
QMenuBar { background: #ffffff; }
QToolBar { background: #ffffff; border: none; border-bottom: 1px solid #d9dee3; spacing: 4px; padding: 6px; }
QToolButton { padding: 6px 10px; border-radius: 6px; }
QToolButton:hover { background: #e6f4f1; }
QToolButton:disabled { color: #9aa5b1; }
QPushButton { background: #0f766e; color: white; border: none; border-radius: 6px; padding: 7px 16px; }
QPushButton:hover { background: #115e59; }
QPushButton:disabled { background: #a7c4c0; }
QPushButton#secondary { background: #e2e8f0; color: #1f2933; }
QPushButton#secondary:hover { background: #cbd2d9; }
QPushButton#danger { background: #b42318; }
QPushButton#danger:hover { background: #912018; }
QLineEdit, QComboBox, QDateEdit, QDateTimeEdit, QSpinBox, QDoubleSpinBox, QTextEdit {
    background: #ffffff; border: 1px solid #cbd2d9; border-radius: 5px; padding: 4px 6px; }
QLineEdit:focus, QComboBox:focus, QTextEdit:focus { border: 1px solid #0f766e; }
QGroupBox { background: #ffffff; border: 1px solid #d9dee3; border-radius: 8px; margin-top: 16px; padding: 12px 10px 10px 10px; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 4px; color: #0f766e; font-weight: 600; }
QHeaderView::section { background: #e6f4f1; padding: 6px; border: none; border-right: 1px solid #d9dee3; font-weight: 600; }
QTableView { background: #ffffff; alternate-background-color: #f6faf9; gridline-color: #e4e7eb;
             selection-background-color: #99d5cc; selection-color: #1f2933; border: 1px solid #d9dee3; }
QTabWidget::pane { border: 1px solid #d9dee3; background: #ffffff; border-radius: 6px; }
QTabBar::tab { background: #e4e7eb; padding: 7px 16px; border-top-left-radius: 6px; border-top-right-radius: 6px; margin-right: 2px; }
QTabBar::tab:selected { background: #ffffff; color: #0f766e; border-bottom: 2px solid #0f766e; }
QListWidget { background: #ffffff; border: 1px solid #d9dee3; border-radius: 6px; }
QStatusBar { background: #ffffff; border-top: 1px solid #d9dee3; }
QLabel#title { font-size: 17pt; font-weight: 600; color: #0f766e; }
QLabel#subtitle { color: #52606d; }
QLabel#card { background: #ffffff; border: 1px solid #d9dee3; border-radius: 10px; padding: 14px; font-size: 11pt; }
QLabel#stats { color: #334e68; padding: 4px; }
"""


# Светлая палитра независимо от темы ОС
def apply_theme(app):
    app.setStyle("Fusion")
    palette = QPalette()
    for role, color in [(QPalette.Window, "#f3f5f7"), (QPalette.WindowText, "#1f2933"), (QPalette.Base, "#ffffff"),
                        (QPalette.AlternateBase, "#f6faf9"), (QPalette.Text, "#1f2933"), (QPalette.Button, "#e2e8f0"),
                        (QPalette.ButtonText, "#1f2933"), (QPalette.Highlight, "#99d5cc"),
                        (QPalette.HighlightedText, "#1f2933"), (QPalette.ToolTipBase, "#ffffff"),
                        (QPalette.ToolTipText, "#1f2933")]:
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    app.setStyleSheet(STYLE)
