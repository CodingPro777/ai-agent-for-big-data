"""DuckDB 数据库操作封装"""
import duckdb
import pandas as pd
from pathlib import Path
from typing import Optional, Tuple
import uuid
from core.i18n import t

# 数据目录
DATA_DIR = Path(__file__).parent.parent / "data"
DATA_DIR.mkdir(exist_ok=True)
DB_PATH = DATA_DIR / "analytics.duckdb"


class Database:
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or DB_PATH
        self.conn = None

    def connect(self):
        """连接数据库"""
        if self.conn is None:
            self.conn = duckdb.connect(str(self.db_path))
        return self.conn

    def close(self):
        """关闭连接"""
        if self.conn:
            self.conn.close()
            self.conn = None

    def get_schema_from_file(self, file_path: str) -> pd.DataFrame:
        """从文件获取 schema，不入库"""
        conn = duckdb.connect(":memory:")

        query = f"DESCRIBE SELECT * FROM {self._build_read_query(file_path)}"
        df = conn.execute(query).df()
        conn.close()
        return df

    def preview_file(self, file_path: str, limit: int = 5) -> pd.DataFrame:
        """预览文件内容"""
        conn = duckdb.connect(":memory:")

        query = f"SELECT * FROM {self._build_read_query(file_path)} LIMIT {limit}"
        df = conn.execute(query).df()
        conn.close()
        return df

    def import_file(self, file_path: str, table_name: str) -> int:
        """导入文件到数据库"""
        conn = self.connect()
        
        # 先删除旧表
        conn.execute(f"DROP TABLE IF EXISTS {table_name}")

        query = f"CREATE TABLE {table_name} AS SELECT * FROM {self._build_read_query(file_path)}"
        conn.execute(query)
        
        # 返回行数
        count = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
        return count

    def upsert_file(self, file_path: str, table_name: str, primary_keys: list[str]) -> int:
        """按主键增量导入（Upsert）"""
        if not primary_keys:
            raise ValueError(t("主键不能为空", "Primary keys required"))

        conn = self.connect()
        if not self.table_exists(table_name):
            return self.import_file(file_path, table_name)

        temp_table = f"_incoming_{uuid.uuid4().hex}"
        conn.execute(
            f"CREATE TEMP TABLE {temp_table} AS SELECT * FROM {self._build_read_query(file_path)}"
        )

        try:
            target_cols = conn.execute(f"PRAGMA table_info('{table_name}')").df()
            source_cols = conn.execute(f"PRAGMA table_info('{temp_table}')").df()
            target_names = target_cols["name"].tolist()
            source_names = source_cols["name"].tolist()

            if set(target_names) != set(source_names):
                raise ValueError(
                    t(
                        "增量导入失败：源数据列结构与目标表不一致",
                        "Incremental import failed: source columns do not match target table",
                    )
                )

            missing_keys = [key for key in primary_keys if key not in target_names]
            if missing_keys:
                raise ValueError(
                    t(
                        f"增量导入失败：主键列不存在 {missing_keys}",
                        f"Incremental import failed: primary key(s) missing {missing_keys}",
                    )
                )

            on_clause = " AND ".join(
                [
                    f"t.{self._quote_identifier(key)} = s.{self._quote_identifier(key)}"
                    for key in primary_keys
                ]
            )
            update_clause = ", ".join(
                [
                    f"{self._quote_identifier(col)} = s.{self._quote_identifier(col)}"
                    for col in target_names
                ]
            )
            insert_cols = ", ".join([self._quote_identifier(col) for col in target_names])
            insert_vals = ", ".join([f"s.{self._quote_identifier(col)}" for col in target_names])

            merge_sql = f"""
MERGE INTO {table_name} AS t
USING {temp_table} AS s
ON {on_clause}
WHEN MATCHED THEN UPDATE SET {update_clause}
WHEN NOT MATCHED THEN INSERT ({insert_cols}) VALUES ({insert_vals})
"""
            conn.execute(merge_sql)
        finally:
            conn.execute(f"DROP TABLE IF EXISTS {temp_table}")

        count = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
        return count

    def execute_query(self, sql: str) -> Tuple[pd.DataFrame, str]:
        """执行 SQL 查询，返回结果和错误信息"""
        conn = self.connect()
        try:
            result = conn.execute(sql).df()
            return result, None
        except Exception as e:
            return None, str(e)

    def get_table_info(self, table_name: str) -> pd.DataFrame:
        """获取表结构"""
        conn = self.connect()
        return conn.execute(f"DESCRIBE {table_name}").df()

    def list_tables(self, include_meta: bool = True) -> list:
        """列出所有表"""
        conn = self.connect()
        result = conn.execute("SHOW TABLES").df()
        tables = result['name'].tolist() if not result.empty else []
        if include_meta:
            return tables
        return [t for t in tables if not t.startswith("_meta_")]

    def table_exists(self, table_name: str) -> bool:
        """检查表是否存在"""
        return table_name in self.list_tables(include_meta=True)

    def _build_read_query(self, file_path: str) -> str:
        if file_path.endswith('.csv'):
            return f"read_csv_auto('{file_path}')"
        if file_path.endswith(('.xlsx', '.xls')):
            return f"read_xlsx('{file_path}')"
        raise ValueError(
            t(
                f"不支持的文件格式: {file_path}",
                f"Unsupported file format: {file_path}",
            )
        )

    @staticmethod
    def _quote_identifier(name: str) -> str:
        escaped = name.replace('"', '""')
        return f'"{escaped}"'


# 全局实例
db = Database()
