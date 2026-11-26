
import csv
import io
import re
import sys
import zipfile
from contextlib import closing

from pathlib import Path

from database import get_connection, quote_identifier


BATCH_SIZE = 2000
STAGING_TABLE = "staging_records"
STAGING_FTS = "staging_fts"
MAX_EXTRACTED_SIZE = 100 * 1024**3

csv.field_size_limit(sys.maxsize)


def clean_headers(headers):
    columns = []
    used = set()

    for index, header in enumerate(headers):

        name = re.sub(
            r"[^a-zA-Z0-9_]",
            "_",
            header.strip()
        )

        name = re.sub(r"_+", "_", name).strip("_").lower()

        if not name:
            name = f"column_{index + 1}"

        if name[0].isdigit():
            name = "col_" + name

        if name == "id":
            name = "csv_id"

        original = name
        suffix = 2

        while name in used:
            name = f"{original}_{suffix}"
            suffix += 1

        used.add(name)
        columns.append(name)

    if len(columns) > 1900:
        raise ValueError("Too many CSV columns.")

    return columns


def get_csv_files(archive):
    return [
        item for item in archive.infolist()
        if item.filename.lower().endswith(".csv")
        and not item.is_dir()
    ]


def get_first_schema(archive, csv_files):

    for item in csv_files:

        with archive.open(item) as source:

            with io.TextIOWrapper(
                source,
                encoding="utf-8-sig",
                newline=""
            ) as text_file:

                reader = csv.reader(text_file, strict=True)

                try:
                    return clean_headers(next(reader))
                except StopIteration:
                    continue

    raise ValueError("No CSV headers found.")


def create_staging_table(conn, columns):

    definitions = [
        f"{quote_identifier(col)} TEXT"
        for col in columns
    ]

    conn.execute(f"""
        CREATE TABLE staging_records (
            id INTEGER PRIMARY KEY,
            {", ".join(definitions)}
        )
    """)

    conn.commit()


def import_single_csv(
    conn,
    archive,
    file_info,
    columns,
    file_number,
    total_files,
    total_rows,
    progress_callback
):

    with archive.open(file_info) as source:

        text_file = io.TextIOWrapper(
            source,
            encoding="utf-8-sig",
            newline=""
        )

        reader = csv.reader(text_file, strict=True)

        try:
            headers = next(reader)
        except StopIteration:
            return total_rows

        if clean_headers(headers) != columns:
            raise ValueError(
                f"Column structure mismatch: {file_info.filename}"
            )

        column_names = ", ".join(
            quote_identifier(col) for col in columns
        )

        placeholders = ", ".join(
            ["?"] * len(columns)
        )

        insert_query = f"""
            INSERT INTO staging_records ({column_names})
            VALUES ({placeholders})
        """

        batch = []
        file_rows = 0

        for row in reader:

            if not row:
                continue

            if len(row) != len(columns):
                raise ValueError(
                    f"Invalid column count in {file_info.filename}, "
                    f"CSV line {reader.line_num}"
                )

            batch.append(row)

            if len(batch) >= BATCH_SIZE:

                conn.executemany(insert_query, batch)
                conn.commit()

                count = len(batch)
                total_rows += count
                file_rows += count
                batch.clear()

                progress_callback(
                    file_number,
                    total_files,
                    file_info.filename,
                    total_rows,
                    file_rows
                )

        if batch:

            conn.executemany(insert_query, batch)
            conn.commit()

            count = len(batch)
            total_rows += count
            file_rows += count

        text_file.detach()

    return total_rows


def build_staging_search_index(
    conn,
    columns,
    total_rows,
    progress_callback
):
    """
    Build a contentless FTS5 index in batches.

    Only the search index is stored here. Actual CSV values
    remain in staging_records.
    """

    fts_columns = ", ".join(
        quote_identifier(col) for col in columns
    )

    conn.execute(f"""
        CREATE VIRTUAL TABLE staging_fts
        USING fts5(
            {fts_columns},
            content='',
            tokenize='unicode61'
        )
    """)

    conn.commit()

    selected_columns = ", ".join(
        quote_identifier(col) for col in columns
    )

    insert_columns = ", ".join(
        quote_identifier(col) for col in columns
    )

    placeholders = ", ".join(
        ["?"] * (len(columns) + 1)
    )

    insert_query = f"""
        INSERT INTO staging_fts(rowid, {insert_columns})
        VALUES ({placeholders})
    """

    last_id = 0
    indexed_rows = 0

    while True:

        rows = conn.execute(f"""
            SELECT id, {selected_columns}
            FROM staging_records
            WHERE id > ?
            ORDER BY id
            LIMIT ?
        """, (last_id, BATCH_SIZE)).fetchall()

        if not rows:
            break

        values = [
            tuple(row)
            for row in rows
        ]

        conn.executemany(insert_query, values)
        conn.commit()

        last_id = rows[-1][0]
        indexed_rows += len(rows)

        progress_callback(
            indexed_rows,
            max(total_rows, 1),
            "Building search index...",
            total_rows,
            indexed_rows
        )

    if indexed_rows != total_rows:
        raise RuntimeError(
            "Search index row count does not match imported data."
        )


def import_zip(zip_path, progress_callback):

    zip_path = Path(zip_path)

    if not zip_path.is_file():
        raise FileNotFoundError(
            f"ZIP file not found: {zip_path}"
        )

    if not zipfile.is_zipfile(zip_path):
        raise ValueError("Invalid ZIP file.")

    with zipfile.ZipFile(zip_path, "r") as archive:

        csv_files = get_csv_files(archive)

        if not csv_files:
            raise ValueError("No CSV files found.")

        total_size = sum(
            item.file_size for item in csv_files
        )

        if total_size > MAX_EXTRACTED_SIZE:
            raise ValueError(
                "Extracted CSV data exceeds 100 GB."
            )

        columns = get_first_schema(
            archive,
            csv_files
        )

        total_rows = 0

        with closing(get_connection()) as conn:

            # Remove staging tables from a previous failed import.
            conn.execute("DROP TABLE IF EXISTS staging_fts")
            conn.execute("DROP TABLE IF EXISTS staging_records")
            conn.commit()

            create_staging_table(conn, columns)

            # Import CSV files in sequence.
            for index, file_info in enumerate(csv_files, 1):

                total_rows = import_single_csv(
                    conn,
                    archive,
                    file_info,
                    columns,
                    index,
                    len(csv_files),
                    total_rows,
                    progress_callback
                )

                if index % 5 == 0:
                    conn.execute(
                        "PRAGMA wal_checkpoint(PASSIVE)"
                    )

            # Create the separate search index.
            build_staging_search_index(
                conn,
                columns,
                total_rows,
                progress_callback
            )

            progress_callback(
                100,
                100,
                "Finalizing database...",
                total_rows,
                total_rows
            )

            # Small atomic replacement transaction.
            with conn:

                conn.execute(
                    "DROP TABLE IF EXISTS records_fts"
                )

                conn.execute(
                    "DROP TABLE IF EXISTS records"
                )

                conn.execute("""
                    ALTER TABLE staging_records
                    RENAME TO records
                """)

                conn.execute("""
                    ALTER TABLE staging_fts
                    RENAME TO records_fts
                """)

            conn.execute("PRAGMA optimize")
            conn.execute(
                "PRAGMA wal_checkpoint(TRUNCATE)"
            )

        return {
            "files": len(csv_files),
            "rows": total_rows,
            "columns": len(columns),
            "size_gb": round(
                total_size / (1024 ** 3),
                2
            )
        }
