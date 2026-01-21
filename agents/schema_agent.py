"""Schema Agent - 检查文件结构，判断是否满足分析需求"""
from core.llm import llm_client
from core.database import db

SYSTEM_PROMPT_BASE = """你是一个数据分析专家，负责评估数据集是否能满足用户的分析需求。

你的任务：
1. 分析用户提供的数据结构（列名、数据类型、样本数据）
2. 理解用户的分析需求
3. 判断数据是否能支持该分析

输出格式（严格遵循）：
```json
{
    "feasible": true/false,
    "reason": "判断理由",
    "available_columns": ["可用于分析的列"],
    "missing_info": "缺少的信息（如果 feasible=false）",
    "suggested_analysis": "建议的分析方向"
}
```

注意：
- 要务实判断，不要过于严格
- 如果数据基本能满足需求，就返回 feasible=true
- 只有明显缺少关键字段时才返回 false
- 除 JSON 代码块外不要输出任何内容
"""

SYSTEM_PROMPT_DB_BASE = """你是一个数据分析专家，负责从多个数据表中选择最适合的表（或表组合）来满足用户需求。

你的任务：
1. 阅读各数据表的结构和统计信息
2. 根据用户需求选择最合适的表或表组合
3. 如果需要跨表关联，给出合理的关联键

输出格式（严格遵循）：
```json
{
    "feasible": true/false,
    "reason": "判断理由",
    "selected_tables": ["table_a", "table_b"],
    "join_keys": [
        {
            "left_table": "table_a",
            "left_column": "user_id",
            "right_table": "table_b",
            "right_column": "user_id"
        }
    ],
    "missing_info": "缺少的信息（如果 feasible=false）",
    "suggested_analysis": "建议的分析方向"
}
```

规则：
- 优先选择满足需求且数据最完整的表
- 如果单表足够，selected_tables 只返回一个表
- 如果需要关联，join_keys 可以为空数组或多条
- 如有推荐表清单，优先考虑这些表
- 除 JSON 代码块外不要输出任何内容
"""


def _t(language: str, zh: str, en: str) -> str:
    return zh if language == "zh" else en


def _build_system_prompt(language: str) -> str:
    if language == "zh":
        lang_rule = "请使用中文填写 reason/missing_info/suggested_analysis 等字符串字段。"
    else:
        lang_rule = "Please fill reason/missing_info/suggested_analysis in English."
    return SYSTEM_PROMPT_BASE + "\n" + lang_rule


def _build_system_prompt_db(language: str) -> str:
    if language == "zh":
        lang_rule = "请使用中文填写 reason/missing_info/suggested_analysis 等字符串字段。"
    else:
        lang_rule = "Please fill reason/missing_info/suggested_analysis in English."
    return SYSTEM_PROMPT_DB_BASE + "\n" + lang_rule


def check_schema(file_path: str, user_requirement: str, language: str = "zh") -> dict:
    """检查文件结构是否满足分析需求"""
    
    # 获取 schema
    try:
        schema_df = db.get_schema_from_file(file_path)
        preview_df = db.preview_file(file_path, limit=5)
    except Exception as e:
        return {
            "feasible": False,
            "reason": _t(
                language,
                f"无法读取文件: {str(e)}",
                f"Unable to read file: {str(e)}",
            ),
            "available_columns": [],
            "missing_info": _t(language, "文件读取失败", "File read failed"),
            "suggested_analysis": None,
        }
    
    # 构建 prompt
    return _analyze_schema(schema_df, preview_df, user_requirement, language)


def check_schema_for_table(table_name: str, user_requirement: str, language: str = "zh") -> dict:
    """检查数据库表结构是否满足分析需求"""
    try:
        schema_df = db.get_table_info(table_name)
        preview_df, preview_error = db.execute_query(
            f"SELECT * FROM {table_name} LIMIT 5"
        )
        if preview_error:
            raise RuntimeError(preview_error)
        if preview_df is None:
            preview_df = schema_df.head(0)
    except Exception as e:
        return {
            "feasible": False,
            "reason": _t(
                language,
                f"无法读取数据表: {str(e)}",
                f"Unable to read table: {str(e)}",
            ),
            "available_columns": [],
            "missing_info": _t(language, "数据表读取失败", "Table read failed"),
            "suggested_analysis": None
        }

    return _analyze_schema(schema_df, preview_df, user_requirement, language)


def check_schema_for_database(
    user_requirement: str,
    preferred_tables: list[str] | None = None,
    language: str = "zh",
) -> dict:
    from core.metadata import get_table_summaries

    summaries = get_table_summaries()
    if not summaries:
        return {
            "feasible": False,
            "reason": _t(language, "数据库中暂无可用表", "No tables available in database"),
            "selected_tables": [],
            "join_keys": [],
            "missing_info": _t(language, "缺少数据表", "Missing data tables"),
            "suggested_analysis": None,
        }

    preferred_tables = preferred_tables or []
    preferred_text = ", ".join(preferred_tables) if preferred_tables else _t(language, "无", "None")
    summaries_text = "\n\n".join([s["summary"] for s in summaries])

    user_message = f"""
## {_t(language, "用户需求", "User request")}
{user_requirement}

## {_t(language, "推荐表（如满足需求请优先）", "Preferred tables (if suitable)")}
{preferred_text}

## {_t(language, "数据库表概览", "Database overview")}
{summaries_text}

{_t(language, "请根据需求选择最合适的表或表组合。", "Select the most suitable table(s) for the request.")}
"""

    response = llm_client.chat(_build_system_prompt_db(language), user_message)
    return _parse_database_response(response, summaries, language)


def _analyze_schema(schema_df, preview_df, user_requirement: str, language: str) -> dict:
    schema_info = schema_df.to_string()
    preview_info = preview_df.to_string()

    user_message = f"""
## {_t(language, "数据结构", "Schema")}
{schema_info}

## {_t(language, "数据样本（前5行）", "Sample data (first 5 rows)")}
{preview_info}

## {_t(language, "用户需求", "User request")}
{user_requirement}

{_t(language, "请分析这个数据集是否能满足用户的分析需求。", "Assess whether this dataset satisfies the user's request.")}
"""

    response = llm_client.chat(_build_system_prompt(language), user_message)
    return _parse_schema_response(response, schema_df, preview_df, language)


def _parse_schema_response(response: str, schema_df, preview_df, language: str) -> dict:
    import json
    import re

    json_match = re.search(r'```json\s*(.*?)\s*```', response, re.DOTALL)
    if json_match:
        try:
            result = json.loads(json_match.group(1))
            result["schema"] = schema_df.to_dict('records')
            result["preview"] = preview_df.to_dict('records')
            return result
        except json.JSONDecodeError:
            pass

    return {
        "feasible": True,
        "reason": _t(
            language,
            "无法解析 AI 响应，默认继续",
            "Unable to parse AI response; proceeding by default",
        ),
        "available_columns": schema_df['column_name'].tolist(),
        "missing_info": None,
        "suggested_analysis": response,
        "schema": schema_df.to_dict('records'),
        "preview": preview_df.to_dict('records')
    }


def _parse_database_response(response: str, summaries: list[dict], language: str) -> dict:
    import json
    import re

    json_match = re.search(r'```json\s*(.*?)\s*```', response, re.DOTALL)
    if json_match:
        try:
            result = json.loads(json_match.group(1))
            selected_tables = result.get("selected_tables")
            if isinstance(selected_tables, str):
                result["selected_tables"] = [selected_tables]
            elif selected_tables is None:
                result["selected_tables"] = []
            available = {item["table_name"] for item in summaries}
            result["selected_tables"] = [
                t for t in result["selected_tables"] if t in available
            ]
            join_keys = result.get("join_keys")
            if join_keys is None:
                result["join_keys"] = []
            result["table_summaries"] = summaries
            return result
        except json.JSONDecodeError:
            pass

    # 解析失败，选择最大表兜底
    largest = sorted(summaries, key=lambda x: x.get("row_count", 0), reverse=True)
    selected = [largest[0]["table_name"]] if largest else []
    return {
        "feasible": bool(selected),
        "reason": _t(
            language,
            "无法解析 AI 响应，已选择行数最多的表",
            "Unable to parse AI response; selected the largest table",
        ),
        "selected_tables": selected,
        "join_keys": [],
        "missing_info": None if selected else _t(
            language,
            "数据库无可用表",
            "No tables available in database",
        ),
        "suggested_analysis": response,
        "table_summaries": summaries,
    }
