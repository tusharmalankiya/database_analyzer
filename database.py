
import re
import sqlite3
from pathlib import Path
from contextlib import closing

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "csv_database.db"


def get_connection():
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(DB_PATH), timeout=60)
    conn.row_factory = sqlite3.Row

    conn.execute("PRAGMA busy_timeout=60000")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA cache_size=-262144")
    conn.execute("PRAGMA temp_store=FILE")

    return conn


def quote_identifier(name):
    return '"' + name.replace('"', '""') + '"'


def database_exists():
    if not DB_PATH.exists():
        return False

    with closing(get_connection()) as conn:
        return conn.execute("""
            SELECT 1
            FROM sqlite_master
            WHERE type='table' AND name='records'
        """).fetchone() is not None

def get_columns(conn):
    rows = conn.execute("""
        SELECT name
        FROM pragma_table_info('records')
        WHERE name != 'id'
        ORDER BY cid
    """).fetchall()

    return [row["name"] for row in rows]


def make_search_query(search):
    words = re.findall(r"\w+", search, flags=re.UNICODE)

    if not words:
        return ""

    return " AND ".join(
        '"' + word.replace('"', '""') + '"*'
        for word in words
    )


def get_record_count(conn, search=""):
    if search.strip():
        query = make_search_query(search)

        if not query:
            return 0

        return conn.execute("""
            SELECT COUNT(*)
            FROM records_fts
            WHERE records_fts MATCH ?
        """, (query,)).fetchone()[0]

    return conn.execute("""
        SELECT COUNT(*) FROM records
    """).fetchone()[0]


def search_records(conn, columns, search="", limit=50, offset=0):
    selected = ", ".join(
        "records." + quote_identifier(col)
        for col in ["id"] + columns
    )

    if search.strip():
        query = make_search_query(search)

        if not query:
            return []

        sql_query = f"""
            SELECT {selected}
            FROM records
            JOIN records_fts
                ON records.id = records_fts.rowid
            WHERE records_fts MATCH ?
            ORDER BY records.id
            LIMIT ? OFFSET ?
        """

        params = (query, limit, offset)

    else:
        sql_query = f"""
            SELECT {selected}
            FROM records
            ORDER BY records.id
            LIMIT ? OFFSET ?
        """

        params = (limit, offset)

    return conn.execute(sql_query, params).fetchall()
