import logging
import sys
from pathlib import Path

import PyQt5
from PyQt5.QtCore import QCoreApplication
from PyQt5.QtWidgets import QApplication

from netguard.logger import setup_logging
from netguard.ui.main_window import MainWindow
from netguard.ui.theme import apply_theme


# Путь к плагинам Qt (нужен, если в пути к проекту есть кириллица)
def fix_qt_plugins():
    plugins = Path(PyQt5.__file__).resolve().parent / "Qt5" / "plugins"
    if plugins.exists():
        QCoreApplication.setLibraryPaths([str(plugins)])


def main():
    setup_logging()
    logging.getLogger("netguard").info("Приложение запущено")
    fix_qt_plugins()
    app = QApplication(sys.argv)
    apply_theme(app)
    window = MainWindow()
    window.show()
    window.try_saved_connection()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
