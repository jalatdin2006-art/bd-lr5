import json
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SETTINGS_FILE = ROOT / "settings.json"
SQL_DIR = ROOT / "sql"
LOG_DIR = ROOT / "logs"
SCHEMA = "netguard"


@dataclass
class ConnectionSettings:
    host: str = "localhost"
    port: int = 5432
    dbname: str = "mlops_lr5"
    user: str = "postgres"
    password: str = ""

    # Загрузка из settings.json
    @classmethod
    def load(cls):
        if SETTINGS_FILE.exists():
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
        return cls()

    # Сохранение в settings.json
    def save(self):
        SETTINGS_FILE.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
