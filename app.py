"""AI 数据分析平台 - Streamlit 主程序"""
import os
import streamlit as st
import pandas as pd
from pathlib import Path

from graph.workflow import run_analysis_from_database
from agents.qa_agent import QAAgent
from core.database import db
from core.ingestion import ingest_file
from core.metadata import (
    sanitize_table_name,
    infer_primary_keys_from_file,
    get_primary_keys,
)

# 页面配置
st.set_page_config(
    page_title="AI Data Analysis Platform",
    page_icon="📊",
    layout="wide"
)

# 初始化 session state
if "stage" not in st.session_state:
    st.session_state.stage = "upload"  # upload, review, analyzing, complete
if "lang" not in st.session_state:
    st.session_state.lang = "zh"
os.environ["APP_LANGUAGE"] = st.session_state.lang
if "analysis_result" not in st.session_state:
    st.session_state.analysis_result = None
if "qa_agent" not in st.session_state:
    st.session_state.qa_agent = QAAgent(language=st.session_state.lang)
if "chat_history" not in st.session_state:
    st.session_state.chat_history = []
if "data_source" not in st.session_state:
    st.session_state.data_source = "upload"
if "table_name" not in st.session_state:
    st.session_state.table_name = None
if "upload_configs" not in st.session_state:
    st.session_state.upload_configs = []
if "uploaded_file_names" not in st.session_state:
    st.session_state.uploaded_file_names = []
if "preferred_tables" not in st.session_state:
    st.session_state.preferred_tables = None


def bi(zh: str, en: str) -> str:
    return zh if st.session_state.lang == "zh" else en


DATA_SOURCE_LABELS = {
    "upload": bi("上传文件", "Upload files"),
    "database": bi("使用已有数据库", "Use existing database"),
}

IMPORT_MODE_LABELS = {
    "overwrite": bi("覆盖", "Overwrite"),
    "incremental": bi("增量（按主键）", "Incremental (by primary key)"),
}


def save_uploaded_file(uploaded_file) -> str:
    """保存上传的文件"""
    # 创建临时目录
    upload_dir = Path("data/uploads")
    upload_dir.mkdir(parents=True, exist_ok=True)
    
    file_path = upload_dir / uploaded_file.name
    with open(file_path, "wb") as f:
        f.write(uploaded_file.getbuffer())
    
    return str(file_path)


def prepare_upload_configs(uploaded_files):
    configs = []
    seen_tables = set()
    for uploaded_file in uploaded_files:
        file_path = save_uploaded_file(uploaded_file)
        base_name = sanitize_table_name(uploaded_file.name)
        table_name = base_name
        suffix = 1
        while table_name in seen_tables:
            suffix += 1
            table_name = f"{base_name}_{suffix}"
        seen_tables.add(table_name)
        table_exists = db.table_exists(table_name)
        mode = "incremental" if table_exists else "overwrite"

        try:
            schema_df = db.get_schema_from_file(file_path)
            columns = schema_df["column_name"].tolist()
        except Exception:
            columns = []

        primary_keys = get_primary_keys(table_name) if table_exists else []
        if not primary_keys:
            primary_keys = infer_primary_keys_from_file(file_path)

        configs.append({
            "file_name": uploaded_file.name,
            "file_path": file_path,
            "table_name": table_name,
            "mode": mode,
            "columns": columns,
            "primary_keys": primary_keys,
        })
    return configs


def reset_state():
    """重置状态"""
    st.session_state.stage = "upload"
    st.session_state.analysis_result = None
    st.session_state.qa_agent = QAAgent(language=st.session_state.lang)
    st.session_state.chat_history = []
    st.session_state.data_source = "upload"
    st.session_state.table_name = None
    st.session_state.upload_configs = []
    st.session_state.uploaded_file_names = []
    st.session_state.preferred_tables = None


# 顶部语言切换
_, lang_col = st.columns([1, 0.12])
with lang_col:
    toggle_label = "English" if st.session_state.lang == "zh" else "中文"
    if st.button(toggle_label, use_container_width=True):
        st.session_state.lang = "en" if st.session_state.lang == "zh" else "zh"
        os.environ["APP_LANGUAGE"] = st.session_state.lang
        if "qa_agent" in st.session_state:
            st.session_state.qa_agent.set_language(st.session_state.lang)
        st.rerun()

# 标题
st.title("📊 " + bi("AI 数据分析平台", "AI Data Analysis Platform"))
st.markdown(bi("上传数据文件，输入分析需求，AI 自动完成分析", "Upload data files, enter analysis needs, and let AI complete the analysis."))

# 侧边栏
with st.sidebar:
    st.header("⚙️ " + bi("设置", "Settings"))
    
    if st.button("🔄 " + bi("重新开始", "Restart"), use_container_width=True):
        reset_state()
        st.rerun()
    
    st.markdown("---")
    st.markdown("### " + bi("使用说明", "How to Use"))
    instructions = "\n".join([
        "1. 上传 CSV/Excel 或直接使用已有数据库",
        "2. 输入分析需求",
        "3. AI 自动检查数据可行性",
        "4. 自动执行分析并生成图表",
        "5. 可以继续追问",
    ]) if st.session_state.lang == "zh" else "\n".join([
        "1. Upload CSV/Excel or use existing database",
        "2. Enter analysis needs",
        "3. AI checks data feasibility",
        "4. Run analysis and generate charts",
        "5. Ask follow-up questions",
    ])
    st.markdown(instructions)
    
    st.markdown("---")
    st.markdown("### " + bi("当前数据库", "Current Database"))
    tables = db.list_tables(include_meta=False)
    if tables:
        for t in tables:
            st.code(t)
    else:
        st.info(bi("暂无数据表", "No tables yet"))


# 主内容区
if st.session_state.stage == "upload":
    st.markdown("### " + bi("数据来源", "Data Source"))
    st.radio(
        bi("选择数据来源", "Choose data source"),
        list(DATA_SOURCE_LABELS.keys()),
        key="data_source",
        horizontal=True,
        label_visibility="collapsed",
        format_func=lambda x: DATA_SOURCE_LABELS.get(x, x),
    )

    # 数据来源
    col1, col2 = st.columns([1, 1])
    
    with col1:
        if st.session_state.data_source == "upload":
            st.subheader("📁 " + bi("上传数据文件", "Upload Data Files"))
            uploaded_files = st.file_uploader(
                bi("支持 CSV、Excel 格式", "Supports CSV and Excel formats"),
                type=["csv", "xlsx", "xls"],
                accept_multiple_files=True,
            )

            if uploaded_files:
                file_names = [f.name for f in uploaded_files]
                if file_names != st.session_state.uploaded_file_names:
                    st.session_state.uploaded_file_names = file_names
                    st.session_state.upload_configs = prepare_upload_configs(uploaded_files)

                st.success(bi(f"✅ 已选择 {len(uploaded_files)} 个文件", f"✅ Selected {len(uploaded_files)} file(s)"))
                for config in st.session_state.upload_configs:
                    st.markdown(f"**{config['file_name']}** → `{config['table_name']}`")
                    with st.expander(bi(f"预览 {config['file_name']}", f"Preview {config['file_name']}")):
                        try:
                            if config["file_name"].endswith('.csv'):
                                preview_df = pd.read_csv(config["file_path"], nrows=5)
                            else:
                                preview_df = pd.read_excel(config["file_path"], nrows=5)
                            st.dataframe(preview_df, use_container_width=True)
                        except Exception as e:
                            st.error(bi(f"预览失败: {str(e)}", f"Preview failed: {str(e)}"))
            else:
                st.session_state.upload_configs = []
                st.session_state.uploaded_file_names = []
        else:
            st.subheader("🗄️ " + bi("当前数据库", "Current Database"))
            tables = db.list_tables(include_meta=False)
            if not tables:
                st.info(bi("数据库暂无数据表，请先上传文件。", "No tables found. Please upload files first."))
            else:
                st.markdown("**" + bi("可用数据表", "Available Tables") + "**")
                for t in tables:
                    st.code(t)
    
    with col2:
        st.subheader("💡 " + bi("输入分析需求", "Enter Analysis Request"))
        user_requirement = st.text_area(
            bi("描述你想分析什么", "Describe what you want to analyze"),
            placeholder=bi(
                "例如：\n- 分析用户留存率趋势\n- 按地区统计销售额\n- 找出消费最高的用户",
                "Example:\n- Analyze user retention trends\n- Sales by region\n- Find top spenders",
            ),
            height=150
        )
        
        if st.button("🚀 " + bi("开始分析", "Start Analysis"), type="primary", use_container_width=True):
            if not user_requirement:
                st.error(bi("请输入分析需求", "Please enter your analysis request"))
            elif st.session_state.data_source == "upload" and not st.session_state.upload_configs:
                st.error(bi("请先上传文件", "Please upload files first"))
            elif st.session_state.data_source == "database" and not db.list_tables(include_meta=False):
                st.error(bi("数据库暂无可用数据表", "No available tables in the database"))
            else:
                if st.session_state.data_source == "database":
                    st.session_state.preferred_tables = None
                st.session_state.stage = (
                    "review" if st.session_state.data_source == "upload" else "analyzing"
                )
                st.session_state.user_requirement = user_requirement
                st.rerun()

elif st.session_state.stage == "review":
    st.subheader("✅ " + bi("上传审核", "Upload Review"))
    if not st.session_state.upload_configs:
        st.warning(bi("没有待入库的文件，请返回重新选择。", "No files pending import. Please go back and select files."))
        if st.button("⬅ " + bi("返回上传", "Back to Upload")):
            st.session_state.stage = "upload"
            st.rerun()
    else:
        with st.form("review_form"):
            for idx, config in enumerate(st.session_state.upload_configs):
                st.markdown(f"**{config['file_name']}** → `{config['table_name']}`")
                mode_key = f"mode_{config['table_name']}_{idx}"
                if mode_key not in st.session_state:
                    st.session_state[mode_key] = config["mode"]
                mode = st.radio(
                    bi("导入方式", "Import Mode"),
                    options=["overwrite", "incremental"],
                    key=mode_key,
                    horizontal=True,
                    format_func=lambda x: IMPORT_MODE_LABELS.get(x, x),
                )

                pk_key = f"pk_{config['table_name']}_{idx}"
                if pk_key not in st.session_state:
                    st.session_state[pk_key] = config["primary_keys"]

                if mode == "incremental":
                    if not config["columns"]:
                        st.warning(bi("无法读取列信息，请确认文件格式。", "Could not read column info. Please check the file format."))
                    st.multiselect(
                        bi("主键列", "Primary Key Columns"),
                        options=config["columns"],
                        default=st.session_state[pk_key],
                        key=pk_key,
                    )
                else:
                    st.markdown(bi("使用覆盖模式，主键可选。", "Overwrite mode selected; primary keys are optional."))

                st.markdown("---")

            submitted = st.form_submit_button(bi("确认入库并开始分析", "Confirm Import and Start Analysis"))

        if submitted:
            errors = []
            preferred_tables = []
            for idx, config in enumerate(st.session_state.upload_configs):
                mode_key = f"mode_{config['table_name']}_{idx}"
                pk_key = f"pk_{config['table_name']}_{idx}"
                mode = st.session_state.get(mode_key, config["mode"])
                primary_keys = st.session_state.get(pk_key, [])

                if mode == "incremental" and not primary_keys:
                    errors.append(bi(
                        f"{config['file_name']}：增量导入必须选择主键",
                        f"{config['file_name']}: Incremental import requires primary keys",
                    ))
                    continue

                try:
                    ingest_file(
                        file_path=config["file_path"],
                        table_name=config["table_name"],
                        mode=mode,
                        primary_keys=primary_keys,
                        source_file=config["file_name"],
                    )
                    preferred_tables.append(config["table_name"])
                except Exception as e:
                    errors.append(bi(
                        f"{config['file_name']}：{str(e)}",
                        f"{config['file_name']}: {str(e)}",
                    ))

            if errors:
                st.error("；".join(errors))
            else:
                st.session_state.preferred_tables = preferred_tables
                st.session_state.stage = "analyzing"
                st.rerun()

        if st.button("⬅ " + bi("返回上传", "Back to Upload")):
            st.session_state.stage = "upload"
            st.rerun()

elif st.session_state.stage == "analyzing":
    st.subheader("⏳ " + bi("正在分析...", "Analyzing..."))
    
    progress = st.progress(0)
    status = st.empty()
    
    # 运行分析
    status.text("🔍 " + bi("检查数据结构...", "Checking schema..."))
    progress.progress(20)
    
    result = run_analysis_from_database(
        st.session_state.user_requirement,
        preferred_tables=st.session_state.preferred_tables,
        language=st.session_state.lang,
    )
    
    progress.progress(100)
    st.session_state.analysis_result = result
    st.session_state.stage = "complete"
    
    # 设置 QA Agent 上下文
    selected_tables = result.get("selected_tables") or []
    table_name = result.get("table_name") or (selected_tables[0] if selected_tables else None)
    if table_name:
        st.session_state.qa_agent.set_context(table_name)
    
    st.rerun()

elif st.session_state.stage == "complete":
    result = st.session_state.analysis_result
    
    # 检查可行性
    if not result.get("is_feasible", False):
        st.error("❌ " + bi("数据不满足分析需求", "Data does not meet the analysis requirements"))
        schema_result = result.get("schema_result", {})
        reason_text = schema_result.get("reason", bi("未知", "Unknown"))
        st.warning(f"{bi('原因', 'Reason')}: {reason_text}")
        
        if schema_result.get("missing_info"):
            st.info(f"{bi('缺失信息', 'Missing info')}: {schema_result['missing_info']}")
        
        if st.button(bi("重新上传", "Upload Again")):
            reset_state()
            st.rerun()
    else:
        # 显示分析结果
        st.success("✅ " + bi("分析完成", "Analysis Complete"))
        
        # Tab 布局
        tab1, tab2, tab3, tab4 = st.tabs([
            "📊 " + bi("分析结果", "Results"),
            "🔧 " + bi("ETL 详情", "ETL Details"),
            "📋 " + bi("数据预览", "Data Preview"),
            "💬 " + bi("追问", "Follow-ups"),
        ])
        
        with tab1:
            analysis_result = result.get("analysis_result", {})
            
            if analysis_result.get("insight"):
                st.markdown("### 💡 " + bi("分析洞察", "Insights"))
                st.info(analysis_result["insight"])
            
            if analysis_result.get("chart"):
                st.markdown("### 📈 " + bi("可视化", "Visualization"))
                st.plotly_chart(analysis_result["chart"], use_container_width=True)
            
            if analysis_result.get("data") is not None:
                st.markdown("### 📋 " + bi("数据结果", "Data Results"))
                st.dataframe(analysis_result["data"], use_container_width=True)
            
            if analysis_result.get("sql"):
                with st.expander(bi("查看 SQL", "View SQL")):
                    st.code(analysis_result["sql"], language="sql")
        
        with tab2:
            etl_result = result.get("etl_result", {})
            selected_tables = result.get("selected_tables") or []
            table_name = result.get("table_name")
            created_tables = etl_result.get("created_tables") or []

            if selected_tables:
                st.markdown("**" + bi("选中的数据表", "Selected Tables") + "**:")
                for t in selected_tables:
                    st.code(t)

            if created_tables:
                st.markdown("**" + bi("ETL 输出表", "ETL Output Tables") + "**:")
                for t in created_tables:
                    st.code(t)
            elif table_name:
                st.markdown(bi(f"**ETL 输出表**: `{table_name}`", f"**ETL Output Table**: `{table_name}`"))
            
            if etl_result.get("transformations"):
                st.markdown("### " + bi("转换记录", "Transformations"))
                for i, t in enumerate(etl_result["transformations"]):
                    status = "✅" if t.get("success") else "❌"
                    st.markdown(bi(f"{status} 转换 {i+1}", f"{status} Transformation {i+1}"))
                    st.code(t.get("sql", ""), language="sql")
                    if t.get("error"):
                        st.error(t["error"])
            
            if etl_result.get("llm_response"):
                with st.expander(bi("AI 转换说明", "AI Transformation Notes")):
                    st.markdown(etl_result["llm_response"])
        
        with tab3:
            preview_tables = []
            etl_result = result.get("etl_result", {})
            created_tables = etl_result.get("created_tables") or []
            preview_tables.extend(created_tables)
            if result.get("table_name"):
                preview_tables.append(result.get("table_name"))
            preview_tables.extend(result.get("selected_tables") or [])

            preview_tables = list(dict.fromkeys([t for t in preview_tables if t]))
            if not preview_tables:
                st.info(bi("暂无可预览的数据表", "No tables available for preview"))
            else:
                preview_table = st.selectbox(bi("选择要预览的表", "Select a table to preview"), preview_tables)
                try:
                    df, _ = db.execute_query(f"SELECT * FROM {preview_table} LIMIT 100")
                    if df is not None:
                        st.dataframe(df, use_container_width=True)
                except Exception as e:
                    st.error(bi(f"无法加载数据: {str(e)}", f"Failed to load data: {str(e)}"))
        
        with tab4:
            st.markdown("### 💬 " + bi("继续追问", "Follow-up Questions"))
            st.markdown(bi("基于当前数据，你可以继续提问", "Based on current data, you can ask more questions"))
            
            # 显示历史
            for msg in st.session_state.chat_history:
                with st.chat_message(msg["role"]):
                    st.markdown(msg["content"])
                    if msg.get("chart") is not None:
                        st.plotly_chart(msg["chart"], use_container_width=True)
                    if msg.get("data") is not None:
                        st.dataframe(msg["data"])
            
            # 输入
            question = st.chat_input(bi("输入你的问题...", "Enter your question..."))
            
            if question:
                # 用户消息
                st.session_state.chat_history.append({
                    "role": "user",
                    "content": question
                })
                
                with st.chat_message("user"):
                    st.markdown(question)
                
                # AI 回答
                with st.chat_message("assistant"):
                    with st.spinner(bi("思考中...", "Thinking...")):
                        qa_result = st.session_state.qa_agent.ask(question)
                    
                    st.markdown(qa_result["answer"])
                    
                    if qa_result.get("chart") is not None:
                        st.plotly_chart(qa_result["chart"], use_container_width=True)
                    
                    if qa_result.get("data") is not None:
                        st.dataframe(qa_result["data"])
                    
                    if qa_result.get("sql"):
                        with st.expander(bi("查看 SQL", "View SQL")):
                            st.code(qa_result["sql"], language="sql")
                
                st.session_state.chat_history.append({
                    "role": "assistant",
                    "content": qa_result["answer"],
                    "data": qa_result.get("data"),
                    "chart": qa_result.get("chart"),
                })
                
                st.rerun()


# 页脚
st.markdown("---")
st.markdown(bi("*基于 LangGraph + DuckDB + OpenRouter 构建*", "*Built with LangGraph + DuckDB + OpenRouter*"))
