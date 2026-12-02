import logging

import psycopg
from psycopg import sql

from .config import SCHEMA, SQL_DIR
from .errors import AppError, explain

log = logging.getLogger("netguard.db")


class Database:
    def __init__(self):
        self.conn = None
        self.settings = None

    @property
    def is_open(self):
        return self.conn is not None and not self.conn.closed

    # Подключение
    def open(self, settings):
        self.close()
        log.info("Подключение к %s@%s:%s/%s", settings.user, settings.host, settings.port, settings.dbname)
        params = dict(host=settings.host, port=settings.port, user=settings.user, password=settings.password,
                      connect_timeout=5)
        try:
            self._create_database_if_missing(params, settings.dbname)
            self.conn = psycopg.connect(dbname=settings.dbname, autocommit=True,
                                        options=f"-c search_path={SCHEMA},public", **params)
        except psycopg.Error as e:
            log.error("Подключение не удалось: %s", e)
            raise AppError("Не удалось подключиться к PostgreSQL: проверьте хост, порт, пользователя и пароль, "
                           "а также что сервер запущен.") from e
        self.settings = settings
        log.info("Подключение установлено")

    def _create_database_if_missing(self, params, dbname):
        with psycopg.connect(dbname="postgres", autocommit=True, **params) as admin:
            if admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", (dbname,)).fetchone() is None:
                admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))
                log.info("DDL: CREATE DATABASE %s", dbname)

    # Отключение
    def close(self):
        if self.is_open:
            self.conn.close()
            log.info("Соединение закрыто")
        self.conn = None

    def _check(self):
        if not self.is_open:
            raise AppError("Нет подключения к базе данных.")

    # Выполнение SQL-скрипта
    def run_script(self, filename):
        self._check()
        script = (SQL_DIR / filename).read_text(encoding="utf-8")
        try:
            with self.conn.transaction():
                self.conn.execute(script)
        except psycopg.Error as e:
            log.error("Скрипт %s: ROLLBACK [%s] %s", filename, e.sqlstate, e)
            raise AppError(explain(e)) from e
        log.info("Выполнен скрипт %s", filename)

    # SQL-текст запроса
    def render(self, query):
        self._check()
        return query.as_string(self.conn) if hasattr(query, "as_string") else str(query)

    # Пакет DDL-команд одной транзакцией
    def run_batch(self, statements):
        self._check()
        step = 0
        try:
            with self.conn.transaction():
                for step, statement in enumerate(statements, 1):
                    self.conn.execute(statement)
                    log.info("DDL: %s", self.render(statement))
        except psycopg.Error as e:
            log.error("Пакет DDL: ROLLBACK на шаге %s [%s] %s", step, e.sqlstate, e)
            raise AppError(f"Шаг {step} из {len(statements)}: {explain(e, 'ddl')}\n"
                           f"Все изменения пакета отменены (ROLLBACK).") from e
        log.info("Пакет DDL из %s команд: COMMIT", len(statements))

    # Изменение данных в транзакции
    def modify(self, query, params=None, action="save", label=""):
        self._check()
        try:
            with self.conn.transaction():
                cur = self.conn.execute(query, params)
                result = cur.fetchone() if cur.description else cur.rowcount
        except psycopg.Error as e:
            log.error("%s: ROLLBACK [%s] %s", label or "DML", e.sqlstate, e)
            raise AppError(explain(e, action)) from e
        log.info("%s: COMMIT", label or "DML")
        return result

    # Выборка
    def query(self, query, params=None):
        self._check()
        try:
            cur = self.conn.execute(query, params)
            return [c.name for c in cur.description], cur.fetchall()
        except psycopg.Error as e:
            log.error("SELECT [%s] %s", e.sqlstate, e)
            raise AppError(explain(e)) from e

    # Пользовательская выборка с записью в журнал
    def run_select(self, query):
        text = self.render(query)
        log.info("SELECT: %s", " ".join(text.split()))
        columns, rows = self.query(query)
        return columns, rows, text

    def scalar_list(self, query, params=None):
        return [r[0] for r in self.query(query, params)[1]]
