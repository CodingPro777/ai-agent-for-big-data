# AI 数据分析平台 / AI Data Analysis Platform

基于 LangGraph + DuckDB + LiteLLM + Streamlit 的本地对话式数据分析平台。

English README: [README.en.md](README.en.md)

## Getting Started / 快速开始

本项目支持多种 AI Provider，只需在 `.env` 中配置 `LLM_PROVIDER` 等字段即可切换模型服务。

### How It Works / 工作流程

1. **上传文件** / Upload CSV/Excel files
2. **智能预检** / Schema Agent 判断可行性
3. **自动入库** / 导入 DuckDB
4. **数据转换** / ETL Agent 生成 SQL 清洗与转换
5. **分析可视化** / Analysis Agent 产出图表与洞察
6. **追问对话** / QA Agent 支持继续提问

```
用户上传文件 + 输入分析需求
        ↓
   [Schema Agent] - 检查文件结构，判断可行性
        ↓
   [ETL Agent] - 导入 DuckDB，执行转换
        ↓
   [Analysis Agent] - 执行分析，生成图表
        ↓
   [QA Agent] - 回答用户追问
```

## Key Features / 核心功能

- **文件上传**：支持 CSV、Excel
- **智能预检**：自动判断数据是否满足需求
- **自动入库**：导入 DuckDB
- **数据转换**：AI 生成 SQL 清洗、建模
- **可视化**：自动生成图表
- **对话问答**：基于数据持续追问

## Screenshots / 示例截图

![界面截图 / Screenshot](images/Screenshot%202026-01-20%20at%207.41.56%E2%80%AFPM.png)

## How to Install / 安装

### Prerequisites / 环境要求

- Python 3.10+
- 可用的 AI Provider（或本地 Ollama）

### Quick Start / 快速开始

```bash
# 1. 进入项目目录
cd ai-agent-for-big-data

# 2. 创建虚拟环境
python -m venv venv

# 3. 激活虚拟环境
# Windows:
venv\Scripts\activate
# Mac/Linux:
source venv/bin/activate

# 4. 安装依赖
pip install -r requirements.txt

# 5. 配置环境变量
cp .env.example .env
# 编辑 .env，配置 LLM_PROVIDER / LLM_MODEL / LLM_API_KEY
```

### Run / 启动

```bash
streamlit run app.py
```

浏览器会自动打开 `http://localhost:8501`

## Configuration / 配置

`.env` 关键字段：

- `LLM_PROVIDER`：openai / anthropic / openrouter / gemini / deepseek / ollama
- `LLM_MODEL`：模型名称（不同 Provider 对应不同命名）
- `LLM_API_KEY`：API Key（Ollama 可为空）
- `LLM_API_BASE`：可选，自定义 API Base（如 Ollama 或私有网关）
- `MAX_TOKENS`：可选，响应最大 tokens

## Supported AI Providers / 支持的 AI Providers

| Provider | Local/Cloud | Notes |
|----------|-------------|-------|
| **Ollama** | Local | 本地模型，需设置 `LLM_API_BASE`（默认 `http://localhost:11434`） |
| **OpenAI** | Cloud | GPT-4o, GPT-4o-mini |
| **Anthropic** | Cloud | Claude 3.5 Sonnet |
| **Google Gemini** | Cloud | Gemini 1.5 Flash/Pro |
| **OpenRouter** | Cloud | 聚合模型入口 |
| **DeepSeek** | Cloud | DeepSeek Chat |

## Usage / 使用流程

1. 上传 CSV/Excel 文件（支持多文件）或直接使用已有数据库
2. 若上传文件，选择覆盖/增量并确认主键
3. 输入分析需求（例如：用户留存趋势、按地区统计销售额）
4. AI 自动扫描数据库并判断可行性
5. 满足则自动执行分析并生成图表
6. 可继续追问

## Project Structure / 项目结构

```
ai-agent-for-big-data/
├── app.py              # Streamlit 主程序
├── agents/
│   ├── schema_agent.py    # 文件结构检查
│   ├── etl_agent.py       # 数据导入转换
│   ├── analysis_agent.py  # 分析可视化
│   └── qa_agent.py        # 问答
├── core/
│   ├── database.py        # DuckDB 操作
│   ├── llm.py             # LiteLLM 客户端
│   └── executor.py        # SQL 安全执行
├── graph/
│   └── workflow.py        # LangGraph 工作流
├── requirements.txt
├── .env.example
└── README.md
```

## Sample Data / 示例数据

项目包含 `sample_data/` 目录，提供示例 CSV 文件。

## Notes / 注意事项

- 本地测试版，不含 Docker 隔离
- 单用户模式
- 数据存储在 `data/analytics.duckdb`

## Tech Stack / 技术栈

- LangGraph
- DuckDB
- LiteLLM
- Streamlit
- Plotly

## Roadmap / 后续扩展

- [ ] Docker 容器隔离
- [ ] 多租户支持
- [ ] dbt 集成
- [ ] 更多图表类型
