import re
from dataclasses import dataclass, field

from psycopg import sql

from .config import SCHEMA
from .errors import AppError

IDENT = re.compile(r"^[^\W\d]\w{0,62}$")
TYPE = re.compile(r"^[^\W\d][\w ]*(\(\s*\d+\s*(,\s*\d+\s*)?\))?(\[\])?$")

FK_RULES = ["NO ACTION", "RESTRICT", "CASCADE", "SET NULL", "SET DEFAULT"]
AGGREGATES = ["COUNT", "COUNT DISTINCT", "SUM", "AVG", "MIN", "MAX"]
COMPARE = ["=", "<>", "<", "<=", ">", ">="]
PATTERN_OPS = ["LIKE", "ILIKE", "NOT LIKE", "~", "~*", "!~", "!~*", "SIMILAR TO", "NOT SIMILAR TO"]
SUB = "⟨подзапрос⟩"
OPERATORS = COMPARE + PATTERN_OPS + ["BETWEEN", "IN", "IS NULL", "IS NOT NULL"]
JOINS = ["INNER JOIN", "LEFT JOIN", "RIGHT JOIN", "FULL JOIN", "CROSS JOIN"]


def T(table):
    return sql.Identifier(SCHEMA, table)


def C(*parts):
    return sql.Identifier(*parts)


def V(value):
    return sql.Literal(value)


# Проверка имени объекта
def ident(name, what="имя"):
    name = (name or "").strip()
    if not IDENT.match(name):
        raise AppError(f"Недопустимое {what}: «{name}». Разрешены буквы, цифры и «_», первая — буква.")
    return name


# Проверка типа данных
def data_type(text):
    text = (text or "").strip()
    if not TYPE.match(text):
        raise AppError(f"Недопустимый тип данных: «{text}». Примеры: text, integer, numeric(8,2), varchar(40), text[].")
    return sql.SQL(text)


def required(value, what):
    if value is None or str(value).strip() == "":
        raise AppError(f"Заполните поле «{what}».")
    return value


# ALTER TABLE: описание действий
def add_column(table, name, typ, not_null=False, default=""):
    q = sql.SQL("ALTER TABLE {} ADD COLUMN {} {}").format(T(table), C(ident(name, "имя столбца")), data_type(typ))
    if default != "":
        q += sql.SQL(" DEFAULT {}").format(V(default))
    if not_null:
        q += sql.SQL(" NOT NULL")
    return q


def drop_column(table, column, cascade=False):
    q = sql.SQL("ALTER TABLE {} DROP COLUMN {}").format(T(table), C(column))
    return q + sql.SQL(" CASCADE") if cascade else q


def rename_column(table, column, new_name):
    return sql.SQL("ALTER TABLE {} RENAME COLUMN {} TO {}").format(T(table), C(column), C(ident(new_name, "новое имя")))


def rename_table(table, new_name):
    return sql.SQL("ALTER TABLE {} RENAME TO {}").format(T(table), C(ident(new_name, "новое имя таблицы")))


def change_type(table, column, typ, convert=False):
    t = data_type(typ)
    q = sql.SQL("ALTER TABLE {} ALTER COLUMN {} TYPE {}").format(T(table), C(column), t)
    return q + sql.SQL(" USING {}::{}").format(C(column), t) if convert else q


def set_not_null(table, column, enabled):
    word = "SET" if enabled else "DROP"
    return sql.SQL("ALTER TABLE {} ALTER COLUMN {} " + word + " NOT NULL").format(T(table), C(column))


def set_default(table, column, value):
    if value == "":
        return sql.SQL("ALTER TABLE {} ALTER COLUMN {} DROP DEFAULT").format(T(table), C(column))
    return sql.SQL("ALTER TABLE {} ALTER COLUMN {} SET DEFAULT {}").format(T(table), C(column), V(value))


def add_check(table, name, expression):
    expression = required(expression, "Условие").strip()
    if ";" in expression or "--" in expression:
        raise AppError("Условие CHECK не должно содержать «;» и «--».")
    return sql.SQL("ALTER TABLE {} ADD CONSTRAINT {} CHECK ({})").format(
        T(table), C(ident(name, "имя ограничения")), sql.SQL(expression))


def add_unique(table, name, columns):
    if not columns:
        raise AppError("Отметьте хотя бы один столбец.")
    return sql.SQL("ALTER TABLE {} ADD CONSTRAINT {} UNIQUE ({})").format(
        T(table), C(ident(name, "имя ограничения")), sql.SQL(", ").join(map(C, columns)))


def add_foreign_key(table, name, column, ref_table, ref_column, on_delete, on_update):
    if on_delete not in FK_RULES or on_update not in FK_RULES:
        raise AppError("Неизвестное правило ON DELETE / ON UPDATE.")
    return sql.SQL("ALTER TABLE {} ADD CONSTRAINT {} FOREIGN KEY ({}) REFERENCES {} ({}) "
                   "ON DELETE " + on_delete + " ON UPDATE " + on_update).format(
        T(table), C(ident(name, "имя ограничения")), C(column), T(ref_table), C(ref_column))


def drop_constraint(table, name, cascade=False):
    q = sql.SQL("ALTER TABLE {} DROP CONSTRAINT {}").format(T(table), C(name))
    return q + sql.SQL(" CASCADE") if cascade else q


# Условие отбора
def predicate(column, op, value):
    col = C(*column) if isinstance(column, tuple) else C(column)
    if op not in OPERATORS:
        raise AppError(f"Неизвестный оператор {op}.")
    if op in ("IS NULL", "IS NOT NULL"):
        return sql.SQL("{} " + op).format(col)
    if op in PATTERN_OPS:
        return sql.SQL("{}::text " + op + " {}").format(col, V(value or ""))
    if op == "BETWEEN":
        parts = [p.strip() for p in str(value or "").split("..")]
        if len(parts) != 2 or not all(parts):
            raise AppError("Для BETWEEN укажите границы через две точки: 0.8..0.95")
        return sql.SQL("{} BETWEEN {} AND {}").format(col, V(parts[0]), V(parts[1]))
    if op == "IN":
        items = [p.strip() for p in str(value or "").split(";") if p.strip()]
        if not items:
            raise AppError("Для IN перечислите значения через точку с запятой: protocol; botnet")
        return sql.SQL("{}::text IN ({})").format(col, sql.SQL(", ").join(map(V, items)))
    return sql.SQL("{} " + op + " {}").format(col, V(required(value, "Значение")))


def aggregate(func, column):
    if func not in AGGREGATES:
        raise AppError(f"Неизвестная агрегатная функция {func}.")
    if column == "*":
        if func != "COUNT":
            raise AppError(f"{func}(*) не бывает — выберите столбец.")
        return sql.SQL("count(*)")
    col = C(*column) if isinstance(column, tuple) else C(column)
    if func == "COUNT DISTINCT":
        return sql.SQL("count(DISTINCT {})").format(col)
    return sql.SQL(func.lower() + "({})").format(col)


GROUPING_MODES = {
    "plain": "обычный GROUP BY",
    "rollup": "ROLLUP — подитоги по иерархии и общий итог",
    "cube": "CUBE — итоги по всем сочетаниям",
    "sets": "GROUPING SETS — свои наборы группировок",
}
TOTAL_MARK = "Σ"


@dataclass
class QuerySpec:
    table: str
    columns: list = field(default_factory=list)
    aggregates: list = field(default_factory=list)
    conditions: list = field(default_factory=list)
    group_by: list = field(default_factory=list)
    having: list = field(default_factory=list)
    order_by: list = field(default_factory=list)
    limit: int = 0
    computed: list = field(default_factory=list)
    from_step: bool = False
    grouping: str = "plain"
    sets: list = field(default_factory=list)
    totals: bool = False


def grouped_columns(spec):
    if spec.grouping == "sets":
        out = []
        for s in spec.sets:
            out += [c for c in s if c not in out]
        return out
    return list(spec.group_by)


# Предложение GROUP BY в выбранном режиме
def group_clause(spec):
    if spec.grouping == "plain":
        return sql.SQL(", ").join(map(C, spec.group_by)) if spec.group_by else None
    if spec.grouping in ("rollup", "cube"):
        if not spec.group_by:
            raise AppError("Отметьте столбцы GROUP BY — по ним строятся подитоги.")
        return sql.SQL(spec.grouping.upper() + " ({})").format(sql.SQL(", ").join(map(C, spec.group_by)))
    if not spec.sets:
        raise AppError("Добавьте хотя бы один набор в матрицу GROUPING SETS.")
    return sql.SQL("GROUPING SETS ({})").format(
        sql.SQL(", ").join(sql.SQL("({})").format(sql.SQL(", ").join(map(C, s))) for s in spec.sets))


# Подпись уровня детализации строки итогов
def level_label(columns):
    parts = [sql.SQL("CASE WHEN GROUPING({c}) = 0 THEN {n} END").format(c=C(c), n=V(c)) for c in columns]
    return sql.SQL("coalesce(nullif(concat_ws(' + ', {}), ''), 'общий итог')").format(sql.SQL(", ").join(parts))


# Сборка SELECT из спецификации
def select(spec):
    grouped = grouped_columns(spec)
    aliases = {a for a, _ in spec.computed}
    plain_grouped = [c for c in grouped if c not in aliases]
    marks = spec.totals and spec.grouping != "plain"
    fields = []
    for c in spec.columns:
        if marks and c in plain_grouped:
            fields.append(sql.SQL("CASE WHEN GROUPING({c}) = 1 THEN {m} ELSE {c}::text END AS {c}").format(
                c=C(c), m=V(TOTAL_MARK)))
        else:
            fields.append(C(c))
    fields += [sql.SQL("{} AS {}").format(expr, C(alias)) for alias, expr in spec.computed]
    for func, column, alias in spec.aggregates:
        fields.append(sql.SQL("{} AS {}").format(aggregate(func, column), C(alias)))
    if marks and plain_grouped:
        fields.append(sql.SQL("{} AS {}").format(level_label(plain_grouped), C("уровень")))
    if not fields:
        raise AppError("Добавьте в выборку хотя бы один столбец или агрегат.")
    source = C(spec.table) if spec.from_step else T(spec.table)
    q = sql.SQL("SELECT {}\nFROM {} AS q").format(sql.SQL(", ").join(fields), source)
    if spec.conditions:
        parts = []
        for i, (link, column, op, value) in enumerate(spec.conditions):
            if i:
                parts.append(sql.SQL(" OR " if link == "OR" else " AND "))
            parts.append(op if column == SUB else predicate(column, op, value))
        q += sql.SQL("\nWHERE ") + sql.Composed(parts)
    clause = group_clause(spec)
    if clause is not None:
        q += sql.SQL("\nGROUP BY ") + clause
    if spec.having:
        conds = [sql.SQL("{} " + op + " {}").format(aggregate(f, c), V(required(v, "Значение HAVING")))
                 for f, c, op, v in spec.having if op in COMPARE]
        q += sql.SQL("\nHAVING ") + sql.SQL(" AND ").join(conds)
    if spec.order_by:
        q += sql.SQL("\nORDER BY ") + sql.SQL(", ").join(
            sql.SQL("{} " + ("DESC" if d == "DESC" else "ASC") + " NULLS LAST").format(C(c)) for c, d in spec.order_by)
    if spec.limit:
        q += sql.SQL("\nLIMIT {}").format(V(int(spec.limit)))
    return q


# Поиск по одному или нескольким текстовым столбцам
def text_search(table, columns, op, pattern):
    if not columns:
        raise AppError("В таблице нет текстовых столбцов для поиска.")
    if op not in PATTERN_OPS:
        raise AppError(f"Неизвестный вид поиска {op}.")
    joiner = " AND " if op.startswith(("NOT", "!")) else " OR "
    cond = sql.SQL(joiner).join(
        sql.SQL("coalesce({}::text, '') " + op + " {}").format(C(c), V(pattern or "")) for c in columns)
    return sql.SQL("SELECT * FROM {} WHERE {}").format(T(table), cond)


STRING_FUNCS = {
    "TRIM": ("Убрать пробелы по краям", ()),
    "LTRIM": ("Убрать пробелы слева", ()),
    "RTRIM": ("Убрать пробелы справа", ()),
    "UPPER": ("Верхний регистр", ()),
    "LOWER": ("Нижний регистр", ()),
    "INITCAP": ("Каждое слово с заглавной", ()),
    "SUBSTRING": ("Подстрока", ("с позиции", "длина")),
    "REPLACE": ("Замена", ("что", "на что")),
    "LPAD": ("Дополнить слева", ("до длины", "символ")),
    "RPAD": ("Дополнить справа", ("до длины", "символ")),
    "CONCAT": ("CONCAT с текстом", ("текст в конце",)),
    "PIPE": ("Склейка оператором ||", ("текст в начале",)),
    "LENGTH": ("Длина строки", ()),
    "POSITION": ("Позиция подстроки", ("подстрока",)),
}


# Выражение строковой функции
def string_call(name, arg, params):
    p = list(params) + ["", ""]
    if name in ("UPPER", "LOWER", "INITCAP", "TRIM", "LTRIM", "RTRIM", "LENGTH"):
        return sql.SQL(name.lower() + "({})").format(arg)
    if name == "SUBSTRING":
        start = int(required(p[0], "с позиции"))
        if p[1]:
            return sql.SQL("substring({} FROM {} FOR {})").format(arg, V(start), V(int(p[1])))
        return sql.SQL("substring({} FROM {})").format(arg, V(start))
    if name in ("LPAD", "RPAD"):
        return sql.SQL(name.lower() + "({}, {}, {})").format(arg, V(int(required(p[0], "до длины"))), V(p[1] or " "))
    if name == "CONCAT":
        return sql.SQL("concat({}, {})").format(arg, V(p[0]))
    if name == "PIPE":
        return sql.SQL("{} || {}").format(V(p[0]), arg)
    if name == "REPLACE":
        return sql.SQL("replace({}, {}, {})").format(arg, V(required(p[0], "что")), V(p[1]))
    if name == "POSITION":
        return sql.SQL("position({} IN {})").format(V(required(p[0], "подстрока")), arg)
    raise AppError(f"Неизвестная функция {name}.")


# Запрос строковых функций: по отдельности или цепочкой
def string_lab(table, column, steps, chain=False, limit=100):
    if not steps:
        raise AppError("Отметьте хотя бы одну функцию.")
    source = sql.SQL("{}::text").format(C(column))
    fields = [sql.SQL("{} AS {}").format(source, C("исходное значение"))]
    try:
        if chain:
            expr, names = source, []
            for name, params in steps:
                expr = sql.SQL("({})::text").format(string_call(name, expr, params))
                names.append(name)
            fields.append(sql.SQL("{} AS {}").format(expr, C(" → ".join(names))))
        else:
            for name, params in steps:
                fields.append(sql.SQL("{} AS {}").format(string_call(name, source, params), C(name)))
    except ValueError:
        raise AppError("Позиция, длина и смещение должны быть целыми числами.")
    return sql.SQL("SELECT {} FROM {} ORDER BY 1 LIMIT {}").format(sql.SQL(", ").join(fields), T(table), V(limit))


# Запрос мастера соединений
def join_query(tables, links, columns):
    if not tables:
        raise AppError("Выберите хотя бы одну таблицу.")
    fields = [sql.SQL("{} AS {}").format(C(alias, col), C(f"{alias}.{col}")) for alias, col in columns]
    q = sql.SQL("SELECT {}\nFROM {} {}").format(sql.SQL(", ").join(fields) if fields else sql.SQL("*"),
                                                 T(tables[0][1]), C(tables[0][0]))
    for alias, table in tables[1:]:
        link = links.get(alias)
        if link is None:
            raise AppError(f"Не задано соединение для таблицы {table}.")
        kind, left_alias, left_col, right_col = link
        if kind not in JOINS:
            raise AppError(f"Неизвестный тип соединения {kind}.")
        q += sql.SQL("\n" + kind + " {} {}").format(T(table), C(alias))
        if kind != "CROSS JOIN":
            q += sql.SQL(" ON {} = {}").format(C(left_alias, left_col), C(alias, right_col))
    return q


SUBQUERY_KINDS = {
    "IN": "значение входит в результат подзапроса",
    "NOT IN": "значение не входит в результат подзапроса",
    "ANY": "сравнение выполняется хотя бы для одного значения подзапроса",
    "ALL": "сравнение выполняется для всех значений подзапроса",
    "EXISTS": "подзапрос возвращает хотя бы одну строку",
    "NOT EXISTS": "подзапрос не возвращает ни одной строки",
    "SCALAR": "сравнение с одним значением, которое вычисляет подзапрос (агрегат)",
}


# Условие WHERE с вложенным SELECT
def subquery(kind, outer_column, op, inner_table, inner_column, inner_aggregate="", inner_filter=None, correlate=None):
    if kind not in SUBQUERY_KINDS:
        raise AppError(f"Неизвестный вид подзапроса {kind}.")
    if kind in ("EXISTS", "NOT EXISTS"):
        target = sql.SQL("1")
    elif kind == "SCALAR":
        target = aggregate(inner_aggregate or "AVG", ("s", required(inner_column, "столбец подзапроса")))
    else:
        target = C("s", required(inner_column, "столбец подзапроса"))
    inner = sql.SQL("SELECT {} FROM {} AS s").format(target, T(required(inner_table, "таблица подзапроса")))
    conds = []
    if inner_filter and inner_filter[0]:
        conds.append(predicate(("s", inner_filter[0]), inner_filter[1], inner_filter[2]))
    if correlate and correlate[0] and correlate[1]:
        conds.append(sql.SQL("{} = {}").format(C("s", correlate[0]), C("q", correlate[1])))
    if conds:
        inner += sql.SQL(" WHERE ") + sql.SQL(" AND ").join(conds)
    if kind in ("EXISTS", "NOT EXISTS"):
        return sql.SQL(kind + " ({})").format(inner)
    outer = C("q", required(outer_column, "столбец внешнего запроса"))
    if kind in ("IN", "NOT IN"):
        return sql.SQL("{} " + kind + " ({})").format(outer, inner)
    if op not in COMPARE:
        raise AppError("Выберите оператор сравнения.")
    if kind == "SCALAR":
        return sql.SQL("{} " + op + " ({})").format(outer, inner)
    return sql.SQL("{} " + op + " " + kind + " ({})").format(outer, inner)


def _value(kind, value):
    if kind == "столбец":
        return sql.SQL("{}::text").format(C(required(value, "столбец")))
    if kind == "NULL":
        return sql.SQL("NULL")
    return V(value)


# Простой CASE: CASE столбец WHEN значение THEN …
def case_simple(column, branches, otherwise=None):
    if not branches:
        raise AppError("Добавьте хотя бы одну ветку WHEN … THEN.")
    parts = [sql.SQL("WHEN {} THEN {}").format(V(w), _value(tk, t)) for w, tk, t in branches]
    q = sql.SQL("CASE {} ").format(C(required(column, "столбец"))) + sql.SQL(" ").join(parts)
    if otherwise:
        q += sql.SQL(" ELSE {}").format(_value(*otherwise))
    return q + sql.SQL(" END")


# Поисковый CASE: CASE WHEN условие THEN …
def case_searched(branches, otherwise=None):
    if not branches:
        raise AppError("Добавьте хотя бы одну ветку WHEN … THEN.")
    parts = [sql.SQL("WHEN {} THEN {}").format(predicate(c, op, v), _value(tk, t)) for c, op, v, tk, t in branches]
    q = sql.SQL("CASE ") + sql.SQL(" ").join(parts)
    if otherwise:
        q += sql.SQL(" ELSE {}").format(_value(*otherwise))
    return q + sql.SQL(" END")


# COALESCE: первый не-NULL из списка столбцов, затем запасное значение
def coalesce(columns, fallback="", as_text=True):
    if not columns:
        raise AppError("Выберите хотя бы один столбец для COALESCE.")
    args = [sql.SQL("{}::text").format(C(c)) if as_text else C(c) for c in columns]
    if fallback != "":
        args.append(V(fallback))
    return sql.SQL("coalesce({})").format(sql.SQL(", ").join(args))


# NULLIF: NULL, если значение совпало
def nullif(column, value, as_text=False):
    col = sql.SQL("{}::text").format(C(required(column, "столбец"))) if as_text else C(column)
    return sql.SQL("nullif({}, {})").format(col, V(value))


# Проверка шаблона на списке строк
def pattern_check(op, pattern, samples):
    if op not in PATTERN_OPS:
        raise AppError(f"Неизвестный вид поиска {op}.")
    samples = [s for s in samples if s != ""]
    if not samples:
        raise AppError("Введите хотя бы одну строку для проверки.")
    return sql.SQL("SELECT t.s AS {}, t.s " + op + " {} AS {} FROM unnest({}::text[]) AS t(s)").format(
        C("строка"), V(pattern), C("совпадает"), V(samples))


# Пользовательские типы
def create_enum(name, values):
    values = [v.strip() for v in values if v.strip()]
    if not values:
        raise AppError("Перечислите значения — по одному в строке.")
    if len(set(values)) != len(values):
        raise AppError("Значения ENUM повторяются.")
    return sql.SQL("CREATE TYPE {} AS ENUM ({})").format(T(ident(name, "имя типа")), sql.SQL(", ").join(map(V, values)))


def create_composite(name, fields):
    fields = [(f.strip(), t) for f, t in fields if f.strip()]
    if not fields:
        raise AppError("Добавьте хотя бы одно поле.")
    parts = [sql.SQL("{} {}").format(C(ident(f, "имя поля")), data_type(t)) for f, t in fields]
    return sql.SQL("CREATE TYPE {} AS ({})").format(T(ident(name, "имя типа")), sql.SQL(", ").join(parts))


def enum_add(type_name, value, place="", anchor=""):
    q = sql.SQL("ALTER TYPE {} ADD VALUE {}").format(T(type_name), V(required(value, "новое значение")))
    if place in ("BEFORE", "AFTER") and anchor:
        q += sql.SQL(" " + place + " {}").format(V(anchor))
    return q


def enum_rename(type_name, old, new):
    return sql.SQL("ALTER TYPE {} RENAME VALUE {} TO {}").format(T(type_name), V(required(old, "значение")),
                                                                  V(required(new, "новое значение")))


def attribute_add(type_name, name, typ):
    return sql.SQL("ALTER TYPE {} ADD ATTRIBUTE {} {}").format(T(type_name), C(ident(name, "имя поля")), data_type(typ))


def attribute_drop(type_name, name, cascade=False):
    q = sql.SQL("ALTER TYPE {} DROP ATTRIBUTE {}").format(T(type_name), C(required(name, "поле")))
    return q + sql.SQL(" CASCADE") if cascade else q


def attribute_rename(type_name, old, new):
    return sql.SQL("ALTER TYPE {} RENAME ATTRIBUTE {} TO {}").format(T(type_name), C(required(old, "поле")),
                                                                      C(ident(new, "новое имя поля")))


def type_rename(type_name, new):
    return sql.SQL("ALTER TYPE {} RENAME TO {}").format(T(type_name), C(ident(new, "новое имя типа")))


def type_drop(type_name, cascade=False):
    q = sql.SQL("DROP TYPE {}").format(T(type_name))
    return q + sql.SQL(" CASCADE") if cascade else q


# Новая таблица с произвольными типами
def create_table(name, columns):
    rows = [(c.strip(), t, nn, pk) for c, t, nn, pk in columns if c.strip()]
    if not rows:
        raise AppError("Добавьте хотя бы один столбец.")
    parts = []
    for col, typ, not_null, pk in rows:
        part = sql.SQL("{} {}").format(C(ident(col, "имя столбца")), data_type(typ))
        if not_null:
            part += sql.SQL(" NOT NULL")
        parts.append(part)
    keys = [c for c, _, _, pk in rows if pk]
    if keys:
        parts.append(sql.SQL("PRIMARY KEY ({})").format(sql.SQL(", ").join(map(C, keys))))
    return sql.SQL("CREATE TABLE {} ({})").format(T(ident(name, "имя таблицы")), sql.SQL(", ").join(parts))


# Вставка строки в любую таблицу
def insert_row(table, values):
    values = {k: v for k, v in values.items() if v != ""}
    if not values:
        raise AppError("Заполните хотя бы одно поле.")
    return sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        T(table), sql.SQL(", ").join(map(C, values)), sql.SQL(", ").join(map(V, values.values())))


SET_OPS = {
    "UNION": "все строки шагов без повторов",
    "UNION ALL": "все строки шагов вместе с повторами",
    "INTERSECT": "только строки, которые есть во всех шагах",
    "EXCEPT": "строки первого шага, которых нет в остальных",
}


# Запрос WITH из именованных шагов
def with_query(steps, final):
    if not steps:
        return final
    names = [n for n, _ in steps]
    if len(set(names)) != len(names):
        raise AppError("Имена шагов WITH не должны повторяться.")
    parts = [sql.SQL("{} AS (\n{}\n)").format(C(ident(n, "имя шага")), q) for n, q in steps]
    return sql.SQL("WITH ") + sql.SQL(",\n").join(parts) + sql.SQL("\n") + final


# Объединение шагов: UNION / INTERSECT / EXCEPT
def combine_steps(op, names):
    if op not in SET_OPS:
        raise AppError(f"Неизвестная операция {op}.")
    if len(names) < 2:
        raise AppError("Для объединения отметьте хотя бы два шага.")
    return sql.SQL("\n" + op + "\n").join(sql.SQL("SELECT * FROM {}").format(C(n)) for n in names)


def step_preview(name, limit=0):
    q = sql.SQL("SELECT * FROM {}").format(C(name))
    return q + sql.SQL(" LIMIT {}").format(V(limit)) if limit else q


VIEW_KINDS = {"VIEW": "VIEW", "MATERIALIZED": "MATERIALIZED VIEW"}


def _kind(kind):
    if kind not in VIEW_KINDS:
        raise AppError(f"Неизвестный вид представления {kind}.")
    return VIEW_KINDS[kind]


# Создание или замена представления
def create_view(name, kind, query, replace=False, with_data=True):
    target = T(ident(name, "имя представления"))
    if kind == "VIEW":
        head = "CREATE OR REPLACE VIEW" if replace else "CREATE VIEW"
        return sql.SQL(head + " {} AS\n").format(target) + query
    return (sql.SQL("CREATE MATERIALIZED VIEW {} AS\n").format(target) + query
            + sql.SQL("\nWITH DATA" if with_data else "\nWITH NO DATA"))


def comment_view(name, kind, text):
    return sql.SQL("COMMENT ON " + _kind(kind) + " {} IS {}").format(T(name), V(text))


def refresh_view(name):
    return sql.SQL("REFRESH MATERIALIZED VIEW {}").format(T(name))


def rename_view(name, kind, new_name):
    return sql.SQL("ALTER " + _kind(kind) + " {} RENAME TO {}").format(T(name), C(ident(new_name, "новое имя")))


def drop_view(name, kind, cascade=False):
    q = sql.SQL("DROP " + _kind(kind) + " {}").format(T(name))
    return q + sql.SQL(" CASCADE") if cascade else q


def view_rows(name, limit=1000):
    return sql.SQL("SELECT * FROM {} LIMIT {}").format(T(name), V(limit))


WINDOW_FUNCS = {
    "RANK": "ранг с пропусками после равных значений (1, 1, 3)",
    "DENSE_RANK": "ранг без пропусков (1, 1, 2)",
    "ROW_NUMBER": "порядковый номер строки в окне",
    "PERCENT_RANK": "относительный ранг от 0 до 1",
    "LAG": "значение из строки, которая выше на N позиций",
    "LEAD": "значение из строки, которая ниже на N позиций",
}
RANKING = ("RANK", "DENSE_RANK", "ROW_NUMBER", "PERCENT_RANK")


# Определение окна: PARTITION BY … ORDER BY …
def window_definition(partition, order):
    parts = []
    if partition:
        parts.append(sql.SQL("PARTITION BY ") + sql.SQL(", ").join(map(C, partition)))
    if order:
        parts.append(sql.SQL("ORDER BY ") + sql.SQL(", ").join(
            sql.SQL("{} " + ("DESC" if d == "DESC" else "ASC") + " NULLS LAST").format(C(c)) for c, d in order))
    return sql.SQL(" ").join(parts)


# Вызов оконной функции по имени окна
def window_call(func, window, column="", offset=1, default=""):
    if func not in WINDOW_FUNCS:
        raise AppError(f"Неизвестная оконная функция {func}.")
    over = sql.SQL(" OVER {}").format(C(required(window, "окно")))
    if func in RANKING:
        return sql.SQL(func.lower() + "()") + over
    try:
        offset = int(offset)
    except (TypeError, ValueError):
        raise AppError("Смещение должно быть целым числом.")
    if offset < 1:
        raise AppError("Смещение должно быть не меньше 1.")
    args = [C(required(column, "столбец")), V(offset)]
    if default != "":
        args.append(V(default))
    return sql.SQL(func.lower() + "({})").format(sql.SQL(", ").join(args)) + over


# Разница с соседней строкой
def window_delta(func, window, column, offset=1):
    neighbour = window_call(func, window, column, offset)
    if func == "LAG":
        return sql.SQL("{} - {}").format(C(column), neighbour)
    return sql.SQL("{} - {}").format(neighbour, C(column))


# Изменение в процентах относительно соседней строки
def window_percent(func, window, column, offset=1):
    neighbour = window_call(func, window, column, offset)
    base, other = (neighbour, C(column)) if func == "LAG" else (C(column), neighbour)
    return sql.SQL("round((100.0 * ({o} - {b}) / nullif({b}, 0))::numeric, 2)").format(o=other, b=base)


# Запрос с именованными окнами
def window_query(table, columns, conditions, windows, functions, top=None, order=None, from_step=False):
    if not windows:
        raise AppError("Опишите хотя бы одно окно.")
    if not functions:
        raise AppError("Добавьте хотя бы одну оконную функцию.")
    fields = [C(c) for c in columns] + [sql.SQL("{} AS {}").format(e, C(a)) for a, e in functions]
    source = C(table) if from_step else T(table)
    q = sql.SQL("SELECT {}\nFROM {} AS q").format(sql.SQL(", ").join(fields), source)
    if conditions:
        q += sql.SQL("\nWHERE ") + sql.SQL(" AND ").join(predicate(c, op, v) for c, op, v in conditions)
    defs = [sql.SQL("{} AS ({})").format(C(ident(n, "имя окна")), window_definition(p, o)) for n, p, o in windows]
    q += sql.SQL("\nWINDOW ") + sql.SQL(", ").join(defs)
    if top:
        alias, limit = top
        q = sql.SQL("SELECT * FROM (\n{}\n) AS r\nWHERE {} <= {}").format(q, C(alias), V(int(limit)))
    if order and order[0]:
        q += sql.SQL("\nORDER BY {} " + ("DESC" if order[1] == "DESC" else "ASC") + " NULLS LAST").format(C(order[0]))
    return q
