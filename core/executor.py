"""SQL 和代码安全执行器"""
import re
from typing import Tuple, Optional
import pandas as pd
from .database import db
from .i18n import t


# 危险关键词黑名单
DANGEROUS_KEYWORDS = [
    'DROP DATABASE',
    'DROP SCHEMA', 
    'TRUNCATE',
    'DELETE FROM',  # 不带 WHERE 的删除
    'ATTACH',
    'DETACH',
    'COPY TO',  # 防止数据导出到任意路径
]

# 允许的 SQL 操作
ALLOWED_OPERATIONS = [
    'SELECT',
    'CREATE TABLE',
    'CREATE VIEW',
    'DROP TABLE',
    'DROP VIEW',
    'INSERT INTO',
    'UPDATE',
    'WITH',
]


def validate_sql(sql: str) -> Tuple[bool, Optional[str]]:
    """验证 SQL 是否安全"""
    sql_upper = sql.upper().strip()
    
    # 检查危险关键词
    for keyword in DANGEROUS_KEYWORDS:
        if keyword in sql_upper:
            return False, t(
                f"不允许的操作: {keyword}",
                f"Operation not allowed: {keyword}",
            )
    
    # 检查是否以允许的操作开头
    is_allowed = any(sql_upper.startswith(op) for op in ALLOWED_OPERATIONS)
    if not is_allowed:
        return False, t("不支持的 SQL 操作", "Unsupported SQL operation")
    
    # 检查 DELETE 是否有 WHERE
    if 'DELETE FROM' in sql_upper and 'WHERE' not in sql_upper:
        return False, t("DELETE 必须包含 WHERE 条件", "DELETE must include a WHERE clause")
    
    return True, None


def safe_execute_sql(sql: str) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
    """安全执行 SQL"""
    # 先验证
    is_valid, error = validate_sql(sql)
    if not is_valid:
        return None, error
    
    # 执行
    return db.execute_query(sql)


def extract_sql_from_response(response: str) -> Optional[str]:
    """从 LLM 响应中提取 SQL"""
    # 匹配 ```sql ... ``` 代码块
    pattern = r'```sql\s*(.*?)\s*```'
    matches = re.findall(pattern, response, re.DOTALL | re.IGNORECASE)
    
    if matches:
        return matches[0].strip()
    
    # 匹配 ``` ... ``` 代码块
    pattern = r'```\s*(.*?)\s*```'
    matches = re.findall(pattern, response, re.DOTALL)
    
    if matches:
        # 检查是否看起来像 SQL
        first_match = matches[0].strip()
        if any(kw in first_match.upper() for kw in ['SELECT', 'CREATE', 'WITH']):
            return first_match
    
    return None


def extract_python_from_response(response: str) -> Optional[str]:
    """从 LLM 响应中提取 Python 代码"""
    pattern = r'```python\s*(.*?)\s*```'
    matches = re.findall(pattern, response, re.DOTALL | re.IGNORECASE)
    
    if matches:
        return matches[0].strip()
    
    return None
