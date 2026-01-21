"""Analysis Agent - 执行分析和生成可视化"""
import json
import re
from core.llm import llm_client
from core.database import db
from core.executor import safe_execute_sql
from core.charts import create_chart

SYSTEM_PROMPT_BASE = """你是一个数据分析师，负责执行数据分析并生成可视化。

你的任务：
1. 根据用户需求，编写分析 SQL
2. 指定合适的可视化类型

数据表信息会在用户消息中提供（可能包含多张表）。

输出格式（严格遵循 JSON）：
```json
{
    "analysis_sql": "SELECT ... FROM ...",
    "chart_type": "bar|line|scatter|pie|table|heatmap|histogram",
    "chart_config": {
        "x": "x轴列名",
        "y": "y轴列名",
        "color": "分组列名（可选）",
        "title": "图表标题"
    },
    "insight": "分析洞察说明"
}
```

规则：
- SQL 必须是有效的 DuckDB 语法
- chart_type 只能是: bar, line, scatter, pie, table, heatmap, histogram
- 如果不需要图表，chart_type 设为 "table"
- 如有多表，优先使用提供的关联键进行 JOIN
- 除 JSON 代码块外不要输出任何内容
"""


def _t(language: str, zh: str, en: str) -> str:
    return zh if language == "zh" else en


def _build_system_prompt(language: str) -> str:
    lang_rules = (
        "- insight 用中文简要说明发现\n- chart_config.title 使用中文"
        if language == "zh"
        else "- insight should be in English\n- chart_config.title should be in English"
    )
    return SYSTEM_PROMPT_BASE + "\n" + lang_rules


def analyze_and_visualize(
    table_names: list[str],
    user_requirement: str,
    join_keys: list[dict] | None = None,
    language: str = "zh",
) -> dict:
    """执行分析并生成可视化"""
    
    result = {
        "success": False,
        "data": None,
        "chart": None,
        "insight": None,
        "error": None
    }
    
    table_names = list(dict.fromkeys(table_names))
    if not table_names:
        result["error"] = _t(
            language,
            "未提供可分析的数据表",
            "No tables available for analysis",
        )
        return result

    tables_info = []
    previews_info = []
    for table in table_names:
        try:
            table_info = db.get_table_info(table)
            columns_info = table_info.to_string()
            tables_info.append(
                f"## {_t(language, '数据表', 'Table')}: {table}\n{columns_info}"
            )
        except Exception as e:
            result["error"] = _t(
                language,
                f"无法获取表信息: {str(e)}",
                f"Unable to fetch table info: {str(e)}",
            )
            return result

        preview_df, _ = db.execute_query(f"SELECT * FROM {table} LIMIT 5")
        preview_info = preview_df.to_string() if preview_df is not None else _t(
            language,
            "无法预览",
            "Unable to preview",
        )
        previews_info.append(
            f"## {_t(language, '数据预览', 'Preview')}: {table}\n{preview_info}"
        )

    join_hint_text = ""
    if join_keys:
        join_hint_text = "\n".join(
            [
                f"- {item.get('left_table')}.{item.get('left_column')} = "
                f"{item.get('right_table')}.{item.get('right_column')}"
                for item in join_keys
            ]
        )

    tables_block = "\n\n".join(tables_info)
    previews_block = "\n\n".join(previews_info)

    join_hint = join_hint_text or _t(language, "无", "None")
    user_message = f"""
{tables_block}

{previews_block}

## {_t(language, "可用关联键建议", "Join key suggestions")}
{join_hint}

## {_t(language, "分析需求", "Analysis request")}
{user_requirement}

{_t(language, "请生成分析 SQL 和可视化配置。", "Please generate analysis SQL and visualization config.")}
"""
    
    response = llm_client.chat(_build_system_prompt(language), user_message)
    
    # 解析 JSON 响应
    json_match = re.search(r'```json\s*(.*?)\s*```', response, re.DOTALL)
    if not json_match:
        result["error"] = _t(
            language,
            "无法解析 AI 响应",
            "Unable to parse AI response",
        )
        result["llm_response"] = response
        return result
    
    try:
        config = json.loads(json_match.group(1))
    except json.JSONDecodeError as e:
        result["error"] = _t(
            language,
            f"JSON 解析错误: {str(e)}",
            f"JSON parse error: {str(e)}",
        )
        result["llm_response"] = response
        return result
    
    # 执行分析 SQL
    sql = config.get("analysis_sql", "")
    df, error = safe_execute_sql(sql)
    
    if error:
        result["error"] = _t(
            language,
            f"SQL 执行错误: {error}",
            f"SQL execution error: {error}",
        )
        result["sql"] = sql
        return result
    
    result["data"] = df
    result["sql"] = sql
    result["insight"] = config.get("insight", "")
    
    # 生成图表
    chart_type = config.get("chart_type", "table")
    chart_config = config.get("chart_config", {})
    
    try:
        chart = create_chart(df, chart_type, chart_config, language=language)
        result["chart"] = chart
    except Exception as e:
        result["chart_error"] = str(e)
    
    result["success"] = True
    return result
