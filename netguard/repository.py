from psycopg import sql

from .config import SCHEMA

TABLES = {
    "analyst": "Аналитики",
    "detector": "Детекторы",
    "traffic_capture": "Захваты трафика",
    "experiment": "Эксперименты",
    "trial": "Испытания",
}

CASTS = {
    "vectors": "vector_kind[]",
    "target_ports": "integer[]",
    "labels": "varchar(30)[]",
    "top_features": "text[]",
}

DELETE_RULES = {
    "a": "NO ACTION — удаление будет отклонено",
    "r": "RESTRICT — удаление будет отклонено",
    "c": "CASCADE — эти строки удалятся вместе с записью",
    "n": "SET NULL — ссылка в этих строках станет пустой",
    "d": "SET DEFAULT — ссылка получит значение по умолчанию",
}

SUMMARY_SQL = """
SELECT t.trial_id                                   AS "№",
       e.name                                       AS "Эксперимент",
       d.code                                       AS "Детектор",
       d.family::text                               AS "Семейство",
       c.capture_name                               AS "Захват трафика",
       e.focus_vector::text                         AS "Вектор",
       t.attempt                                    AS "Попытка",
       t.outcome::text                              AS "Статус",
       to_char(t.started, 'DD.MM.YYYY HH24:MI')     AS "Начало",
       t.train_time::text                           AS "Обучение",
       t.accuracy                                   AS "Accuracy",
       t.f1                                         AS "F1",
       t.fp_rate                                    AS "FPR",
       t.threshold                                  AS "Порог",
       CASE WHEN t.used_gpu THEN 'GPU' ELSE 'CPU' END AS "Ресурс",
       array_to_string(t.top_features, ', ')        AS "Признаки",
       coalesce(a.full_name, '—')                   AS "Ответственный"
FROM trial t
JOIN experiment e      ON e.experiment_id = t.experiment_id
JOIN detector d        ON d.detector_id = e.detector_id
JOIN traffic_capture c ON c.capture_id = e.capture_id
LEFT JOIN analyst a    ON a.analyst_id = e.owner_id
WHERE (%(vector)s::vector_kind IS NULL OR e.focus_vector = %(vector)s::vector_kind)
  AND (%(family)s::algo_family IS NULL OR d.family = %(family)s::algo_family)
  AND (%(outcome)s::trial_outcome IS NULL OR t.outcome = %(outcome)s::trial_outcome)
  AND (%(date_from)s::date IS NULL OR t.started::date >= %(date_from)s::date)
  AND (%(date_to)s::date IS NULL OR t.started::date <= %(date_to)s::date)
  AND (%(min_f1)s::numeric IS NULL OR t.f1 >= %(min_f1)s::numeric)
  AND (NOT %(gpu_only)s::boolean OR t.used_gpu)
  AND (%(text)s::text IS NULL OR e.name ILIKE '%%' || %(text)s::text || '%%')
ORDER BY t.started DESC
"""


class Repository:
    def __init__(self, db):
        self.db = db

    # Значения перечисления
    def enum_values(self, type_name):
        return self.db.scalar_list(
            "SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
            "JOIN pg_namespace n ON n.oid = t.typnamespace WHERE n.nspname = %s AND t.typname = %s "
            "ORDER BY e.enumsortorder", (SCHEMA, type_name))

    # Справочники для выпадающих списков
    def lookup(self, kind):
        queries = {
            "analyst": "SELECT analyst_id, full_name FROM analyst ORDER BY full_name",
            "detector": "SELECT detector_id, code || ' — ' || title FROM detector ORDER BY code",
            "traffic_capture": "SELECT capture_id, capture_name FROM traffic_capture ORDER BY capture_name",
            "experiment": "SELECT e.experiment_id, e.name || ' (' || d.code || ')' FROM experiment e "
                          "JOIN detector d ON d.detector_id = e.detector_id ORDER BY e.name",
        }
        return self.db.query(queries[kind])[1]

    # Вставка строки с параметрами
    def insert(self, table, values):
        columns = list(values)
        placeholders = [sql.SQL("%s::" + CASTS[c]) if c in CASTS else sql.SQL("%s") for c in columns]
        query = sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING 1").format(
            sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, columns)), sql.SQL(", ").join(placeholders))
        self.db.modify(query, list(values.values()), label=f"INSERT {table}")

    # Сводка испытаний
    def summary(self, filters):
        return self.db.query(SUMMARY_SQL, filters)

    # Содержимое таблицы
    def table_rows(self, table):
        return self.db.query(sql.SQL("SELECT * FROM {} ORDER BY 1").format(sql.Identifier(table)))

    # Строки, ссылающиеся на запись
    def dependants(self, table, key):
        refs = self.db.query(
            "SELECT cl.relname, a.attname, c.confdeltype FROM pg_constraint c "
            "JOIN pg_class cl ON cl.oid = c.conrelid "
            "JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1] "
            "WHERE c.contype = 'f' AND c.confrelid = to_regclass(%s)", (f"{SCHEMA}.{table}",))[1]
        out = []
        for child, column, rule in refs:
            count = self.db.query(sql.SQL("SELECT count(*) FROM {} WHERE {} = %s").format(
                sql.Identifier(child), sql.Identifier(column)), (key,))[1][0][0]
            if count:
                out.append((child, count, DELETE_RULES.get(rule, rule)))
        return out

    # Удаление записи по первичному ключу
    def delete(self, table, key_column, key):
        query = sql.SQL("DELETE FROM {} WHERE {} = %s").format(sql.Identifier(table), sql.Identifier(key_column))
        return self.db.modify(query, (key,), action="delete", label=f"DELETE {table} {key_column}={key}")
