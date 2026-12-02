import logging
from logging.handlers import RotatingFileHandler

from .config import LOG_DIR


# Настройка журнала приложения
def setup_logging():
    LOG_DIR.mkdir(exist_ok=True)
    handler = RotatingFileHandler(LOG_DIR / "netguard.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("[%(asctime)s] %(levelname)-5s %(name)s: %(message)s",
                                           datefmt="%Y-%m-%d %H:%M:%S"))
    root = logging.getLogger("netguard")
    root.setLevel(logging.INFO)
    if not root.handlers:
        root.addHandler(handler)
    return root
