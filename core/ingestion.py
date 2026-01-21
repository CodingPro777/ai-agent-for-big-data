"""File ingestion helpers."""
from core.database import db
from core.metadata import update_table_metadata
from core.i18n import t


def ingest_file(
    file_path: str,
    table_name: str,
    mode: str,
    primary_keys: list[str] | None = None,
    source_file: str | None = None,
) -> int:
    if mode == "overwrite":
        row_count = db.import_file(file_path, table_name)
    elif mode == "incremental":
        row_count = db.upsert_file(file_path, table_name, primary_keys or [])
    else:
        raise ValueError(t(f"未知导入模式: {mode}", f"Unknown import mode: {mode}"))

    update_table_metadata(
        table_name=table_name,
        source_file=source_file,
        primary_keys=primary_keys or [],
        confirmed_by_user=True,
    )
    return row_count
