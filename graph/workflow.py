"""LangGraph 工作流定义"""
from typing import TypedDict, Optional
from langgraph.graph import StateGraph, END

from agents.schema_agent import check_schema_for_database
from agents.etl_agent import import_and_transform
from agents.analysis_agent import analyze_and_visualize
from core.metadata import update_table_metadata


class AnalysisState(TypedDict):
    """工作流状态"""
    # 输入
    user_requirement: str
    preferred_tables: Optional[list[str]]
    language: str
    
    # Schema 检查结果
    schema_result: Optional[dict]
    is_feasible: bool
    selected_tables: Optional[list[str]]
    join_keys: Optional[list[dict]]
    
    # ETL 结果
    etl_result: Optional[dict]
    table_name: Optional[str]
    
    # 分析结果
    analysis_result: Optional[dict]
    
    # 错误信息
    error: Optional[str]
    
    # 当前阶段
    stage: str


def schema_check_node(state: AnalysisState) -> AnalysisState:
    """Schema 检查节点"""
    result = check_schema_for_database(
        state["user_requirement"],
        preferred_tables=state.get("preferred_tables"),
        language=state.get("language", "zh"),
    )
    return {
        **state,
        "schema_result": result,
        "is_feasible": result.get("feasible", False),
        "selected_tables": result.get("selected_tables", []),
        "join_keys": result.get("join_keys", []),
        "stage": "schema_checked",
    }


def etl_node(state: AnalysisState) -> AnalysisState:
    """ETL 节点"""
    result = import_and_transform(
        state["user_requirement"],
        state.get("selected_tables") or [],
        state.get("schema_result") or {},
        language=state.get("language", "zh"),
    )

    created_tables = result.get("created_tables") or []
    table_name = result.get("table_name")
    for created in created_tables or ([] if not table_name else [table_name]):
        try:
            update_table_metadata(created)
        except Exception:
            pass
    
    return {
        **state,
        "etl_result": result,
        "table_name": result.get("table_name"),
        "stage": "etl_completed"
    }


def analysis_node(state: AnalysisState) -> AnalysisState:
    """分析节点"""
    table_name = state.get("table_name")
    selected_tables = state.get("selected_tables") or []
    created_tables = (state.get("etl_result") or {}).get("created_tables") or []
    if created_tables:
        tables_for_analysis = created_tables
    else:
        tables_for_analysis = [table_name] if table_name else selected_tables

    result = analyze_and_visualize(
        tables_for_analysis,
        state["user_requirement"],
        join_keys=state.get("join_keys"),
        language=state.get("language", "zh"),
    )
    
    return {
        **state,
        "analysis_result": result,
        "stage": "analysis_completed"
    }


def next_step(state: AnalysisState) -> str:
    """判断是否继续"""
    if not state.get("is_feasible", False):
        return "end"
    return "etl"


def create_workflow():
    """创建工作流"""
    workflow = StateGraph(AnalysisState)
    
    # 添加节点
    workflow.add_node("schema_check", schema_check_node)
    workflow.add_node("etl", etl_node)
    workflow.add_node("analysis", analysis_node)
    
    # 设置入口
    workflow.set_entry_point("schema_check")
    
    # 添加条件边
    workflow.add_conditional_edges(
        "schema_check",
        next_step,
        {
            "etl": "etl",
            "analysis": "analysis",
            "end": END
        }
    )
    
    # 添加普通边
    workflow.add_edge("etl", "analysis")
    workflow.add_edge("analysis", END)
    
    return workflow.compile()


# 全局工作流实例
analysis_workflow = create_workflow()


def run_analysis(file_path: str, user_requirement: str, language: str = "zh") -> AnalysisState:
    """运行完整分析流程（兼容旧入口）"""
    initial_state: AnalysisState = {
        "user_requirement": user_requirement,
        "preferred_tables": None,
        "language": language,
        "schema_result": None,
        "is_feasible": False,
        "selected_tables": None,
        "join_keys": None,
        "etl_result": None,
        "table_name": None,
        "analysis_result": None,
        "error": None,
        "stage": "init"
    }
    
    result = analysis_workflow.invoke(initial_state)
    return result


def run_analysis_from_table(
    table_name: str,
    user_requirement: str,
    language: str = "zh",
) -> AnalysisState:
    """使用指定表名运行分析流程"""
    initial_state: AnalysisState = {
        "user_requirement": user_requirement,
        "preferred_tables": [table_name],
        "language": language,
        "schema_result": None,
        "is_feasible": False,
        "etl_result": None,
        "table_name": table_name,
        "selected_tables": [table_name],
        "join_keys": None,
        "analysis_result": None,
        "error": None,
        "stage": "init",
    }

    result = analysis_workflow.invoke(initial_state)
    return result


def run_analysis_from_database(
    user_requirement: str,
    preferred_tables: Optional[list[str]] = None,
    language: str = "zh",
) -> AnalysisState:
    """扫描全库后运行分析流程"""
    initial_state: AnalysisState = {
        "user_requirement": user_requirement,
        "preferred_tables": preferred_tables,
        "language": language,
        "schema_result": None,
        "is_feasible": False,
        "selected_tables": None,
        "join_keys": None,
        "etl_result": None,
        "table_name": None,
        "analysis_result": None,
        "error": None,
        "stage": "init",
    }

    result = analysis_workflow.invoke(initial_state)
    return result
