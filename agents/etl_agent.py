"""ETL Agent - 数据导入和转换"""
import re

from core.llm import llm_client
from core.database import db
from core.executor import safe_execute_sql

SYSTEM_PROMPT_BASE = """你是一个数据工程师，负责设计数据转换逻辑。

你的任务：
1. 根据用户的分析需求，设计必要的数据转换 SQL（仅在必要时）
2. 生成 DuckDB 兼容的 SQL 语句

规则：
- 使用 DuckDB SQL 语法
- 可用的数据表会在用户消息中提供
- 如需创建新表，使用 `CREATE TABLE xxx AS SELECT ...`
- 如需创建视图，使用 `CREATE VIEW xxx AS SELECT ...`
- 表命名遵循维度建模规范：stg_/dim_/fact_/bridge_ 前缀
- 只输出必要的转换，不要过度工程化
- 若已有表足以回答问题，不要创建新表
- 如需创建维度模型：dim_ 表放描述性字段，fact_ 表放度量和外键，bridge_ 用于多对多
- 可以创建多个表，但必须最小化且满足维度建模规范
- 如果无需转换，只返回一句话，不要输出 SQL 代码块

输出格式：
1. 先解释你的转换思路
2. 然后输出 SQL 代码块（可多个，每个代码块仅包含一条 SQL）

示例：
```sql
CREATE TABLE fact_sales AS 
SELECT 
    order_id,
    user_id,
    CAST(order_date AS DATE) AS order_date,
    COALESCE(amount, 0) AS amount
FROM stg_sales
WHERE order_id IS NOT NULL;
```
"""


def _t(language: str, zh: str, en: str) -> str:
    return zh if language == "zh" else en


def _build_system_prompt(language: str) -> str:
    if language == "zh":
        lang_rule = "请使用中文解释转换思路。"
        no_transform = "如果数据已经足够干净，不需要转换，直接回复\"数据无需转换，可直接分析\"。"
        date_dim_rule = (
            "如果用户需求涉及按天/周/月/季/年等时间粒度聚合，且当前没有日期维度表，"
            "请创建 dim_date（包含 date、year、quarter、month、week、day、weekday、is_weekend 等字段），"
            "日期范围应来自事实表的最小/最大日期列，并通过日期列与事实表关联。"
        )
    else:
        lang_rule = "Explain the transformation in English."
        no_transform = "If data is clean, reply \"No transformation needed.\"."
        date_dim_rule = (
            "If the request needs time aggregation (day/week/month/quarter/year) and there is no date dimension, "
            "create dim_date (date, year, quarter, month, week, day, weekday, is_weekend). "
            "Use the fact table's min/max date range and join by date."
        )
    return "\n".join([SYSTEM_PROMPT_BASE, lang_rule, no_transform, date_dim_rule])


def _extract_sql_blocks(response: str) -> list[str]:
    blocks = re.findall(r'```sql\s*(.*?)\s*```', response, re.DOTALL | re.IGNORECASE)
    if not blocks:
        generic_blocks = re.findall(r'```\s*(.*?)\s*```', response, re.DOTALL)
        for block in generic_blocks:
            if any(kw in block.upper() for kw in ["SELECT", "CREATE", "WITH", "INSERT", "UPDATE"]):
                blocks.append(block)
    return [block.strip() for block in blocks if block.strip()]


def _split_sql_statements(sql: str) -> list[str]:
    statements = []
    current = []
    in_single = False
    in_double = False

    for ch in sql:
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double

        if ch == ";" and not in_single and not in_double:
            stmt = "".join(current).strip()
            if stmt:
                statements.append(stmt)
            current = []
            continue

        current.append(ch)

    tail = "".join(current).strip()
    if tail:
        statements.append(tail)

    return statements


def _is_create_statement(sql: str) -> bool:
    return bool(re.match(r'^\s*CREATE\s+(TABLE|VIEW)\s+', sql, re.IGNORECASE))


def _extract_created_table(sql: str) -> str | None:
    match = re.search(r'CREATE\s+(TABLE|VIEW)\s+([\"\\w\\.]+)', sql, re.IGNORECASE)
    if not match:
        return None
    raw_name = match.group(2).strip().strip('"')
    return raw_name.split(".")[-1]


def _detect_no_transform(response: str, language: str) -> bool:
    text = response.lower()
    if language == "zh":
        keywords = ["无需转换", "不需要转换", "无需进行转换", "无需etl", "无需 etl", "可直接分析"]
    else:
        keywords = [
            "no transformation",
            "no transform",
            "no etl",
            "no need to transform",
            "no transformation needed",
            "no transformation is needed",
            "no transformation required",
            "data is clean",
            "can analyze directly",
            "can be analyzed directly",
            "no preprocessing",
        ]
    return any(k in text for k in keywords)


def import_and_transform(
    user_requirement: str,
    selected_tables: list[str],
    schema_info: dict,
    language: str = "zh",
) -> dict:
    """基于现有表执行转换"""

    selected_tables = list(dict.fromkeys(selected_tables))
    result = {
        "success": False,
        "table_name": None,
        "created_tables": [],
        "transformations": [],
        "error": None,
        "source_tables": selected_tables,
    }

    if not selected_tables:
        result["error"] = _t(
            language,
            "未选择可用数据表",
            "No tables selected",
        )
        return result

    tables_info = []
    for table in selected_tables:
        try:
            table_info = db.get_table_info(table)
            tables_info.append(
                f"## {_t(language, '表', 'Table')} {table}\n{table_info.to_string()}"
            )
        except Exception as e:
            result["error"] = _t(
                language,
                f"无法获取表结构: {str(e)}",
                f"Unable to fetch table schema: {str(e)}",
            )
            return result

    tables_context = "\n\n".join(tables_info)
    user_message = f"""
{tables_context}

## {_t(language, "用户分析需求", "Analysis request")}
{_t(language, "说明", "Details")}: {user_requirement}

{_t(language, "请判断是否需要数据转换，如果需要，请生成转换 SQL。", "Decide whether a transformation is needed. If so, generate the SQL.")}
"""

    response = llm_client.chat(_build_system_prompt(language), user_message)
    no_transform_hit = _detect_no_transform(response, language)

    sql_blocks = _extract_sql_blocks(response)
    statements = []
    for block in sql_blocks:
        statements.extend(_split_sql_statements(block))

    create_statements = [s for s in statements if _is_create_statement(s)]
    non_create_statements = [s for s in statements if not _is_create_statement(s)]

    if no_transform_hit and not create_statements:
        result["success"] = True
        result["llm_response"] = response
        return result

    for statement in non_create_statements:
        result["transformations"].append({
            "sql": statement,
            "success": False,
            "error": _t(
                language,
                "仅允许 CREATE TABLE/VIEW 作为 ETL 结果。",
                "Only CREATE TABLE/VIEW statements are allowed for ETL output.",
            ),
        })

    for statement in create_statements:
        df, error = safe_execute_sql(statement)
        if error:
            result["transformations"].append({
                "sql": statement,
                "success": False,
                "error": error
            })
            continue

        result["transformations"].append({
            "sql": statement,
            "success": True,
            "error": None
        })
        created = _extract_created_table(statement)
        if created and created not in result["created_tables"]:
            result["created_tables"].append(created)

    if result["created_tables"]:
        result["table_name"] = result["created_tables"][-1]

    result["success"] = True
    result["llm_response"] = response

    return result
