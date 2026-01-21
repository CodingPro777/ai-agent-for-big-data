"""QA Agent - 基于数据回答用户问题"""
import json
import re
from core.llm import llm_client
from core.database import db
from core.executor import safe_execute_sql, extract_sql_from_response
from core.charts import create_chart

SYSTEM_PROMPT_BASE = """你是一个数据分析助手，负责回答用户关于数据的问题。

你可以：
1. 编写 SQL 查询数据
2. 解释分析结果
3. 在需要时生成图表

规则：
- 如果需要查询数据，先输出 SQL
- SQL 必须是 DuckDB 兼容语法
- 回答要简洁明了
- 如果用户问题需要可视化或明确要求图表，请额外输出一个 JSON 代码块
- 如果用户明确要求图表，必须给出查询 SQL
- SQL/JSON 代码块必须保持原格式，不要翻译关键字或键名

JSON 格式：
```json
{
    "chart_type": "bar|line|scatter|pie|heatmap|table|histogram|none",
    "chart_config": {
        "x": "x轴列名",
        "y": "y轴列名",
        "color": "分组列名（可选）",
        "title": "图表标题"
    }
}
```

- 如果不需要图表，chart_type 设为 "none" 或不输出 JSON

如果需要执行 SQL，使用以下格式：
```sql
你的查询语句
```

然后等待执行结果后再做解释。
"""

CHART_PROMPT_BASE = """你是一个数据可视化助手，负责为查询结果生成图表配置。

输出格式（严格 JSON）：
```json
{
    "chart_type": "bar|line|scatter|pie|heatmap|table|histogram|none",
    "chart_config": {
        "x": "x轴列名",
        "y": "y轴列名",
        "color": "分组列名（可选）",
        "title": "图表标题"
    }
}
```

规则：
- chart_type 只能是: bar, line, scatter, pie, heatmap, table, histogram, none
- x/y 必须来自查询结果列名
- color 可选
- 如果不适合可视化，chart_type 为 "none"
- 如果用户指定了图表偏好，优先遵循
- 仅输出 JSON 代码块，不要输出其他内容
"""

SQL_PROMPT = """你是一个数据分析助手，负责生成查询 SQL。

规则：
- 必须输出 DuckDB 兼容的 SQL
- 仅输出 SQL 代码块
- 使用已有表进行查询
- 如果用户明确要图表，优先生成适合可视化的聚合结果
"""


def _t(language: str, zh: str, en: str) -> str:
    return zh if language == "zh" else en


def _build_system_prompt(language: str) -> str:
    lang_rule = "请用中文回答。" if language == "zh" else "Please answer in English."
    title_rule = "图表标题使用中文。" if language == "zh" else "Chart titles should be in English."
    return "\n".join([SYSTEM_PROMPT_BASE, lang_rule, title_rule])


def _build_chart_prompt(language: str) -> str:
    title_rule = "图表标题使用中文。" if language == "zh" else "Chart titles should be in English."
    return "\n".join([CHART_PROMPT_BASE, title_rule])

ALLOWED_CHART_TYPES = {"bar", "line", "scatter", "pie", "heatmap", "table", "histogram", "none"}
CHART_TYPE_ALIASES = {
    "bar_chart": "bar",
    "barplot": "bar",
    "柱状图": "bar",
    "条形图": "bar",
    "条形": "bar",
    "line_chart": "line",
    "折线图": "line",
    "折线": "line",
    "scatter_plot": "scatter",
    "散点图": "scatter",
    "散点": "scatter",
    "pie_chart": "pie",
    "饼图": "pie",
    "heat_map": "heatmap",
    "热力图": "heatmap",
    "histogram": "histogram",
    "直方图": "histogram",
    "直方": "histogram",
    "table": "table",
    "表格": "table",
    "none": "none",
    "无": "none",
}


def normalize_chart_type(chart_type: str) -> str:
    if not chart_type:
        return "none"
    if not isinstance(chart_type, str):
        return "none"
    normalized = chart_type.strip().lower()
    if normalized in ALLOWED_CHART_TYPES:
        return normalized
    return CHART_TYPE_ALIASES.get(chart_type.strip(), "none")


def detect_chart_intent(question: str):
    q_lower = question.lower()
    type_keywords = {
        "bar": ["柱状", "条形", "bar"],
        "line": ["折线", "line"],
        "scatter": ["散点", "scatter"],
        "pie": ["饼图", "pie"],
        "heatmap": ["热力", "heatmap"],
        "histogram": ["直方", "histogram"],
        "table": ["表格", "table"],
    }
    for chart_type, keywords in type_keywords.items():
        if any(kw in question or kw in q_lower for kw in keywords):
            return True, chart_type

    request_keywords = ["图表", "可视化", "画图", "绘图", "chart", "plot", "graph"]
    if any(kw in question or kw in q_lower for kw in request_keywords):
        return True, None

    return False, None


def extract_chart_spec(response: str):
    json_blocks = re.findall(r'```(?:json)?\s*(.*?)\s*```', response, re.DOTALL | re.IGNORECASE)
    for block in json_blocks:
        try:
            obj = json.loads(block)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and "chart_type" in obj:
            return obj
    if '"chart_type"' in response:
        key_index = response.find('"chart_type"')
        start = response.rfind("{", 0, key_index)
        if start != -1:
            depth = 0
            for i in range(start, len(response)):
                if response[i] == "{":
                    depth += 1
                elif response[i] == "}":
                    depth -= 1
                if depth == 0:
                    candidate = response[start:i + 1]
                    try:
                        obj = json.loads(candidate)
                    except json.JSONDecodeError:
                        break
                    if isinstance(obj, dict) and "chart_type" in obj:
                        return obj
                    break
    return None


class QAAgent:
    def __init__(self, language: str = "zh"):
        self.messages = []
        self.context = ""
        self.language = language
        self.table_name = None

    def set_language(self, language: str):
        self.language = language
        if self.table_name:
            self.set_context(self.table_name)
    
    def set_context(self, table_name: str):
        """设置数据上下文"""
        self.table_name = table_name
        try:
            table_info = db.get_table_info(table_name)
            tables = db.list_tables(include_meta=False)
            
            self.context = f"""
{_t(self.language, "当前可用的数据表", "Available tables")}: {', '.join(tables)}

{_t(self.language, "主表", "Main table")} {table_name} {_t(self.language, "的结构", "schema")}:
{table_info.to_string()}
"""
        except Exception as e:
            self.context = _t(
                self.language,
                f"无法获取表信息: {str(e)}",
                f"Unable to fetch table info: {str(e)}",
            )
    
    def ask(self, question: str) -> dict:
        """回答用户问题"""
        
        result = {
            "answer": "",
            "sql": None,
            "data": None,
            "chart": None,
            "chart_error": None,
            "error": None
        }

        chart_requested, chart_preference = detect_chart_intent(question)
        chart_preference_hint = chart_preference or _t(self.language, "未指定", "Not specified")
        chart_requested_hint = _t(self.language, "是", "Yes") if chart_requested else _t(self.language, "否", "No")
        
        # 构建消息
        self.messages.append({
            "role": "user",
            "content": (
                f"{self.context}\n\n"
                f"{_t(self.language, '用户问题', 'Question')}: {question}\n\n"
                f"{_t(self.language, '图表需求', 'Chart needed')}: {chart_requested_hint}\n"
                f"{_t(self.language, '图表偏好', 'Chart preference')}: {chart_preference_hint}"
            ),
        })
        
        # 调用 LLM
        response = llm_client.chat_with_history(_build_system_prompt(self.language), self.messages)
        chart_spec = extract_chart_spec(response)
        
        # 检查是否包含 SQL
        sql = extract_sql_from_response(response)

        sql_from_fallback = False
        if not sql and chart_requested:
            sql = self._request_sql(question, chart_preference)
            if sql:
                sql_from_fallback = True

        if sql:
            result["sql"] = sql
            df, error = safe_execute_sql(sql)
            
            if error:
                result["error"] = error
                assistant_content = response
                if sql_from_fallback:
                    assistant_content = f"```sql\n{sql}\n```"
                self.messages.append({"role": "assistant", "content": assistant_content})
                self.messages.append({
                    "role": "user", 
                    "content": (
                        f"{_t(self.language, 'SQL 执行出错', 'SQL execution error')}: {error}\n"
                        f"{_t(self.language, '请修正查询。', 'Please fix the query.')}"
                    )
                })
                response = llm_client.chat_with_history(_build_system_prompt(self.language), self.messages)
                chart_spec = extract_chart_spec(response) or chart_spec
                
                # 再次尝试
                sql = extract_sql_from_response(response)
                if sql:
                    df, error = safe_execute_sql(sql)
                    result["sql"] = sql
                    if not error:
                        result["data"] = df
                        result["error"] = None
                        self._maybe_build_chart(
                            result,
                            question,
                            df,
                            sql,
                            chart_spec,
                            chart_requested,
                            chart_preference,
                        )
                        self.messages.append({"role": "assistant", "content": response})
                        self.messages.append({
                            "role": "user",
                            "content": (
                                f"{_t(self.language, '查询结果', 'Query result')}:\n{df.to_string()}\n\n"
                                f"{_t(self.language, '请解释这个结果。', 'Please explain this result.')}"
                            )
                        })
                        response = llm_client.chat_with_history(_build_system_prompt(self.language), self.messages)
            else:
                result["data"] = df
                self._maybe_build_chart(
                    result,
                    question,
                    df,
                    sql,
                    chart_spec,
                    chart_requested,
                    chart_preference,
                )
                
                # 让 LLM 解释结果
                if sql_from_fallback:
                    self.messages.append({"role": "assistant", "content": f"```sql\n{sql}\n```"})
                else:
                    self.messages.append({"role": "assistant", "content": response})
                self.messages.append({
                    "role": "user",
                    "content": (
                        f"{_t(self.language, '查询结果', 'Query result')}:\n{df.to_string()}\n\n"
                        f"{_t(self.language, '请解释这个结果。', 'Please explain this result.')}"
                    )
                })
                response = llm_client.chat_with_history(_build_system_prompt(self.language), self.messages)
        
        result["answer"] = response
        self.messages.append({"role": "assistant", "content": response})
        
        return result
    
    def clear_history(self):
        """清空对话历史"""
        self.messages = []

    def _maybe_build_chart(
        self,
        result: dict,
        question: str,
        df,
        sql: str,
        chart_spec: dict,
        chart_requested: bool,
        chart_preference: str,
    ):
        if df is None or df.empty:
            return

        chart_type = None
        chart_config = {}

        if chart_spec:
            chart_type = normalize_chart_type(chart_spec.get("chart_type"))
            chart_config = chart_spec.get("chart_config") or {}

        if chart_type in ("none", "table"):
            chart_type = None

        if chart_requested or chart_type:
            if not chart_type or not chart_config:
                inferred = self._request_chart_spec(
                    question,
                    df,
                    sql,
                    chart_preference,
                )
                if inferred:
                    inferred_type = normalize_chart_type(inferred.get("chart_type"))
                    if inferred_type not in ("none", "table"):
                        chart_type = inferred_type
                        chart_config = inferred.get("chart_config") or chart_config

            if chart_type and chart_type not in ("none", "table"):
                try:
                    result["chart"] = create_chart(
                        df,
                        chart_type,
                        chart_config,
                        language=self.language,
                    )
                except Exception as e:
                    result["chart_error"] = str(e)

    def _request_chart_spec(self, question: str, df, sql: str, chart_preference: str):
        columns_info = "\n".join([
            f"- {col}: {dtype}" for col, dtype in df.dtypes.items()
        ])
        preview_df = df.head(10)
        preview_info = preview_df.to_string(index=False) if not preview_df.empty else _t(
            self.language,
            "无数据",
            "No data",
        )
        chart_hint = chart_preference or _t(self.language, "未指定", "Not specified")

        user_message = f"""
## {_t(self.language, "用户问题", "Question")}
{question}

## SQL
{sql}

## {_t(self.language, "查询结果列", "Result columns")}
{columns_info}

## {_t(self.language, "数据样例（前10行）", "Sample data (first 10 rows)")}
{preview_info}

## {_t(self.language, "图表偏好", "Chart preference")}
{chart_hint}

{_t(self.language, "请根据结果选择合适的图表类型，并给出图表配置。", "Choose an appropriate chart type and provide chart config.")}
"""

        response = llm_client.chat(_build_chart_prompt(self.language), user_message)
        return extract_chart_spec(response)

    def _request_sql(self, question: str, chart_preference: str):
        chart_hint = chart_preference or _t(self.language, "未指定", "Not specified")
        user_message = f"""
{self.context}

{_t(self.language, "用户问题", "Question")}: {question}
{_t(self.language, "图表偏好", "Chart preference")}: {chart_hint}

{_t(self.language, "请输出查询 SQL。", "Please output the SQL query.")}
"""

        response = llm_client.chat(SQL_PROMPT, user_message)
        return extract_sql_from_response(response)
