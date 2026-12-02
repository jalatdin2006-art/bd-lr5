from .config import SCHEMA

COLUMNS_SQL = """
SELECT column_name,
       CASE data_type
            WHEN 'USER-DEFINED' THEN udt_name
            WHEN 'ARRAY' THEN ltrim(udt_name, '_') || '[]'
            WHEN 'character varying' THEN 'varchar(' || character_maximum_length || ')'
            WHEN 'numeric' THEN 'numeric(' || numeric_precision || ',' || numeric_scale || ')'
            ELSE data_type END,
       is_nullable = 'YES',
       column_default
FROM information_schema.columns
WHERE table_schema = %s AND table_name = %s
ORDER BY ordinal_position
"""

CONSTRAINTS_SQL = """
SELECT c.conname,
       CASE c.contype WHEN 'p' THEN 'PRIMARY KEY' WHEN 'f' THEN 'FOREIGN KEY' WHEN 'u' THEN 'UNIQUE'
                      WHEN 'c' THEN 'CHECK' WHEN 'n' THEN 'NOT NULL' ELSE c.contype::text END,
       pg_get_constraintdef(c.oid)
FROM pg_constraint c
JOIN pg_class t ON t.oid = c.conrelid
JOIN pg_namespace n ON n.oid = t.relnamespace
WHERE n.nspname = %s AND t.relname = %s AND c.contype <> 'n'
ORDER BY c.contype, c.conname
"""

LINKS_SQL = """
SELECT src.relname, sa.attname, dst.relname, da.attname
FROM pg_constraint c
JOIN pg_class src ON src.oid = c.conrelid
JOIN pg_class dst ON dst.oid = c.confrelid
JOIN pg_namespace n ON n.oid = src.relnamespace
JOIN pg_attribute sa ON sa.attrelid = c.conrelid AND sa.attnum = c.conkey[1]
JOIN pg_attribute da ON da.attrelid = c.confrelid AND da.attnum = c.confkey[1]
WHERE c.contype = 'f' AND n.nspname = %s
"""

TYPES_SQL = """
SELECT t.typname,
       CASE t.typtype WHEN 'e' THEN 'ENUM' ELSE 'COMPOSITE' END,
       CASE WHEN t.typtype = 'e' THEN
            (SELECT string_agg(e.enumlabel, ', ' ORDER BY e.enumsortorder) FROM pg_enum e WHERE e.enumtypid = t.oid)
       ELSE (SELECT string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum)
             FROM pg_attribute a WHERE a.attrelid = t.typrelid AND a.attnum > 0 AND NOT a.attisdropped) END,
       (SELECT string_agg(DISTINCT c.relname || '.' || a.attname, ', ')
          FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
         WHERE a.atttypid IN (t.oid, t.typarray) AND c.relkind = 'r' AND NOT a.attisdropped)
FROM pg_type t
JOIN pg_namespace n ON n.oid = t.typnamespace
LEFT JOIN pg_class r ON r.oid = t.typrelid
WHERE n.nspname = %s AND (t.typtype = 'e' OR (t.typtype = 'c' AND r.relkind = 'c'))
ORDER BY 2 DESC, 1
"""

VIEWS_SQL = """
SELECT c.relname,
       CASE c.relkind WHEN 'v' THEN 'VIEW' ELSE 'MATERIALIZED' END,
       c.relkind = 'v' OR c.relispopulated,
       obj_description(c.oid, 'pg_class'),
       pg_get_viewdef(c.oid, true)
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = %s AND c.relkind IN ('v', 'm')
ORDER BY c.relkind DESC, c.relname
"""

TEXTUAL = ("text", "varchar", "character", "char", "USER-DEFINED")


# Сведения о структуре базы
class Catalog:
    def __init__(self, db):
        self.db = db

    def tables(self):
        return self.db.scalar_list(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = %s AND table_type = 'BASE TABLE' ORDER BY table_name", (SCHEMA,))

    def columns(self, table):
        return self.db.query(COLUMNS_SQL, (SCHEMA, table))[1]

    def column_names(self, table):
        return [c[0] for c in self.columns(table)]

    def text_columns(self, table):
        enums = set(self.user_types())
        return [name for name, typ, *_ in self.columns(table)
                if typ.startswith(("text", "varchar", "character")) or typ in enums]

    def constraints(self, table):
        return self.db.query(CONSTRAINTS_SQL, (SCHEMA, table))[1]

    def links(self):
        return self.db.query(LINKS_SQL, (SCHEMA,))[1]

    def user_types(self):
        return self.db.scalar_list(
            "SELECT t.typname FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace "
            "WHERE n.nspname = %s AND t.typtype = 'e' ORDER BY 1", (SCHEMA,))


    def types(self):
        return self.db.query(TYPES_SQL, (SCHEMA,))[1]

    def all_type_names(self):
        return [row[0] for row in self.types()]

    def enum_labels(self, name):
        return self.db.scalar_list(
            "SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
            "JOIN pg_namespace n ON n.oid = t.typnamespace WHERE n.nspname = %s AND t.typname = %s "
            "ORDER BY e.enumsortorder", (SCHEMA, name))

    def fields(self, name):
        return self.db.query(
            "SELECT a.attname, format_type(a.atttypid, a.atttypmod) FROM pg_type t "
            "JOIN pg_namespace n ON n.oid = t.typnamespace JOIN pg_attribute a ON a.attrelid = t.typrelid "
            "WHERE n.nspname = %s AND t.typname = %s AND a.attnum > 0 AND NOT a.attisdropped ORDER BY a.attnum",
            (SCHEMA, name))[1]

    def views(self):
        return self.db.query(VIEWS_SQL, (SCHEMA,))[1]

    def relation_columns(self, name):
        return self.db.query(
            "SELECT a.attname, format_type(a.atttypid, a.atttypmod) FROM pg_attribute a "
            "JOIN pg_class c ON c.oid = a.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = %s AND c.relname = %s AND a.attnum > 0 AND NOT a.attisdropped ORDER BY a.attnum",
            (SCHEMA, name))[1]
