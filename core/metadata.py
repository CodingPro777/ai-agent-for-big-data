"""Metadata management and statistics."""
from __future__ import annotations

import json
import re
from datetime import datetime

import duckdb

from core.database import db

META_TABLES = "_meta_tables"
META_COLUMNS = "_meta_columns"
META_KEYS = "_meta_keys"


def sanitize_table_name(file_name: str, prefix: str = "stg_") -> str:
    base = re.sub(r"\.[^.]+$", "", file_name)
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", base).strip("_").lower()
    if not cleaned:
        cleaned = "data"
    if cleaned[0].isdigit():
        cleaned = f"_{cleaned}"
    return f"{prefix}{cleaned}"


def ensure_metadata_tables():
    conn = db.connect()
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS {META_TABLES} (
            table_name TEXT PRIMARY KEY,
            source_file TEXT,
            row_count BIGINT,
            updated_at TIMESTAMP
        )
    """)
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS {META_COLUMNS} (
            table_name TEXT,
            column_name TEXT,
            column_type TEXT,
            null_count BIGINT,
            distinct_count BIGINT,
            min_value TEXT,
            max_value TEXT,
            avg_value DOUBLE,
            top_values_json TEXT,
            updated_at TIMESTAMP,
            PRIMARY KEY (table_name, column_name)
        )
    """)
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS {META_KEYS} (
            table_name TEXT PRIMARY KEY,
            key_columns_json TEXT,
            confirmed_by_user BOOLEAN,
            updated_at TIMESTAMP
        )
    """)


def infer_primary_keys_from_file(file_path: str) -> list[str]:
    conn = duckdb.connect(":memory:")
    relation = db._build_read_query(file_path)
    schema_df = conn.execute(f"DESCRIBE SELECT * FROM {relation}").df()
    columns = schema_df["column_name"].tolist()
    if not columns:
        return []

    total_rows = conn.execute(f"SELECT COUNT(*) AS cnt FROM {relation}").fetchone()[0]
    if total_rows == 0:
        return []

    candidates = []
    for col in columns:
        col_ref = _quote_identifier(col)
        stats = conn.execute(
            f"""
            SELECT
                COUNT(DISTINCT {col_ref}) AS distinct_count,
                SUM(CASE WHEN {col_ref} IS NULL THEN 1 ELSE 0 END) AS null_count
            FROM {relation}
            """
        ).fetchone()
        distinct_count, null_count = stats
        if distinct_count == total_rows and null_count == 0:
            candidates.append(col)

    conn.close()
    return candidates


def update_table_metadata(
    table_name: str,
    source_file: str | None = None,
    primary_keys: list[str] | None = None,
    confirmed_by_user: bool = False,
):
    ensure_metadata_tables()
    conn = db.connect()
    schema_df = db.get_table_info(table_name)
    columns = schema_df["column_name"].tolist()
    if not columns:
        return

    row_count = conn.execute(f"SELECT COUNT(*) AS cnt FROM {table_name}").fetchone()[0]
    updated_at = datetime.utcnow()

    conn.execute(f"DELETE FROM {META_TABLES} WHERE table_name = ?", [table_name])
    conn.execute(
        f"INSERT INTO {META_TABLES} (table_name, source_file, row_count, updated_at)"
        " VALUES (?, ?, ?, ?)",
        [table_name, source_file, row_count, updated_at],
    )

    conn.execute(f"DELETE FROM {META_COLUMNS} WHERE table_name = ?", [table_name])

    for _, row in schema_df.iterrows():
        col = row["column_name"]
        col_type = str(row["column_type"])
        col_ref = _quote_identifier(col)

        stats = conn.execute(
            f"""
            SELECT
                SUM(CASE WHEN {col_ref} IS NULL THEN 1 ELSE 0 END) AS null_count,
                COUNT(DISTINCT {col_ref}) AS distinct_count
            FROM {table_name}
            """
        ).fetchone()
        null_count, distinct_count = stats

        min_value = None
        max_value = None
        avg_value = None
        top_values = None

        if _is_numeric_type(col_type):
            stats = conn.execute(
                f"""
                SELECT MIN({col_ref}), MAX({col_ref}), AVG({col_ref})
                FROM {table_name}
                """
            ).fetchone()
            min_value, max_value, avg_value = stats
        elif _is_time_type(col_type):
            stats = conn.execute(
                f"""
                SELECT MIN({col_ref}), MAX({col_ref})
                FROM {table_name}
                """
            ).fetchone()
            min_value, max_value = stats

        try:
            top_rows = conn.execute(
                f"""
                SELECT {col_ref} AS value, COUNT(*) AS cnt
                FROM {table_name}
                GROUP BY {col_ref}
                ORDER BY cnt DESC
                LIMIT 5
                """
            ).fetchall()
            top_values = [
                {"value": str(value), "count": int(cnt)} for value, cnt in top_rows
            ]
        except Exception:
            top_values = None

        conn.execute(
            f"""
            INSERT INTO {META_COLUMNS} (
                table_name, column_name, column_type, null_count, distinct_count,
                min_value, max_value, avg_value, top_values_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                table_name,
                col,
                col_type,
                int(null_count or 0),
                int(distinct_count or 0),
                str(min_value) if min_value is not None else None,
                str(max_value) if max_value is not None else None,
                float(avg_value) if avg_value is not None else None,
                json.dumps(top_values, ensure_ascii=False) if top_values is not None else None,
                updated_at,
            ],
        )

    if primary_keys is not None:
        conn.execute(f"DELETE FROM {META_KEYS} WHERE table_name = ?", [table_name])
        conn.execute(
            f"""
            INSERT INTO {META_KEYS} (table_name, key_columns_json, confirmed_by_user, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            [
                table_name,
                json.dumps(primary_keys),
                bool(confirmed_by_user),
                updated_at,
            ],
        )


def get_table_summaries(tables: list[str] | None = None) -> list[dict]:
    ensure_metadata_tables()
    conn = db.connect()
    if tables is None:
        tables = db.list_tables(include_meta=False)

    summaries = []
    for table in tables:
        meta_row = conn.execute(
            f"SELECT row_count, source_file FROM {META_TABLES} WHERE table_name = ?",
            [table],
        ).fetchone()
        if meta_row is None:
            update_table_metadata(table)
            meta_row = conn.execute(
                f"SELECT row_count, source_file FROM {META_TABLES} WHERE table_name = ?",
                [table],
            ).fetchone()
        row_count, source_file = meta_row if meta_row else (0, None)

        key_row = conn.execute(
            f"SELECT key_columns_json FROM {META_KEYS} WHERE table_name = ?",
            [table],
        ).fetchone()
        key_columns = []
        if key_row and key_row[0]:
            try:
                key_columns = json.loads(key_row[0])
            except json.JSONDecodeError:
                key_columns = []

        columns = conn.execute(
            f"""
            SELECT column_name, column_type, null_count, distinct_count, min_value, max_value
            FROM {META_COLUMNS}
            WHERE table_name = ?
            ORDER BY column_name
            """,
            [table],
        ).fetchall()

        summary_lines = [
            f"Table: {table}",
            f"Rows: {row_count}",
            f"Source: {source_file or 'unknown'}",
            f"Primary keys: {', '.join(key_columns) if key_columns else 'unknown'}",
            "Columns:",
        ]
        for col_name, col_type, nulls, distincts, min_v, max_v in columns:
            summary_lines.append(
                f"- {col_name} ({col_type}) nulls={nulls} distinct={distincts} min={min_v} max={max_v}"
            )
        summary_text = "\n".join(summary_lines)
        summaries.append(
            {
                "table_name": table,
                "row_count": row_count,
                "primary_keys": key_columns,
                "summary": summary_text,
            }
        )

    return summaries


def get_primary_keys(table_name: str) -> list[str]:
    ensure_metadata_tables()
    conn = db.connect()
    row = conn.execute(
        f"SELECT key_columns_json FROM {META_KEYS} WHERE table_name = ?",
        [table_name],
    ).fetchone()
    if not row or not row[0]:
        return []
    try:
        return json.loads(row[0])
    except json.JSONDecodeError:
        return []


def _is_numeric_type(col_type: str) -> bool:
    upper = col_type.upper()
    return any(
        token in upper
        for token in ["INT", "DOUBLE", "FLOAT", "DECIMAL", "REAL", "NUMERIC", "BIGINT"]
    )


def _is_time_type(col_type: str) -> bool:
    upper = col_type.upper()
    return any(token in upper for token in ["DATE", "TIMESTAMP", "TIME"])


def _quote_identifier(name: str) -> str:
    escaped = name.replace('"', '""')
    return f'"{escaped}"'
