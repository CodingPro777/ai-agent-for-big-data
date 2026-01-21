# AI Data Analysis Platform

Local conversational data analysis platform based on LangGraph + DuckDB + LiteLLM + Streamlit.

Chinese README: [README.md](README.md)

## Getting Started

This project supports multiple AI providers. Configure `LLM_PROVIDER` and related settings in `.env` to switch models.

### How It Works

1. **Upload files** (CSV/Excel)
2. **Schema check** (Schema Agent)
3. **Ingest** into DuckDB
4. **Transform** with AI-generated SQL (ETL Agent)
5. **Analyze & visualize** (Analysis Agent)
6. **Follow-up Q&A** (QA Agent)

```
Upload files + analysis request
        ↓
   [Schema Agent] - feasibility check
        ↓
   [ETL Agent] - ingest + transform
        ↓
   [Analysis Agent] - analyze + chart
        ↓
   [QA Agent] - follow-up questions
```

## Key Features

- **File upload**: CSV/Excel support
- **Schema validation**: feasibility checks before analysis
- **Auto ingest**: data loaded into DuckDB
- **ETL**: AI-generated SQL cleaning/modeling
- **Visualization**: charts generated automatically
- **Conversational Q&A**: follow-up questions on the data

## Screenshots

![App Screenshot](images/Screenshot%202026-01-20%20at%207.41.56%E2%80%AFPM.png)

## Installation

### Prerequisites

- Python 3.10+
- AI provider access (or local Ollama)

### Quick Start

```bash
# 1. Enter the project directory
cd ai-agent-for-big-data

# 2. Create a virtual environment
python -m venv venv

# 3. Activate the virtual environment
# Windows:
venv\Scripts\activate
# Mac/Linux:
source venv/bin/activate

# 4. Install dependencies
pip install -r requirements.txt

# 5. Configure environment variables
cp .env.example .env
# Edit .env and set LLM_PROVIDER / LLM_MODEL / LLM_API_KEY
```

### Run

```bash
streamlit run app.py
```

Open `http://localhost:8501` in your browser.

## Configuration

Key fields in `.env`:

- `LLM_PROVIDER`: openai / anthropic / openrouter / gemini / deepseek / ollama
- `LLM_MODEL`: model name per provider
- `LLM_API_KEY`: API key (not needed for Ollama)
- `LLM_API_BASE`: optional, custom API base (Ollama or gateways)
- `MAX_TOKENS`: optional, max response tokens

## Supported AI Providers

| Provider | Local/Cloud | Notes |
|----------|-------------|-------|
| **Ollama** | Local | Set `LLM_API_BASE` (default `http://localhost:11434`) |
| **OpenAI** | Cloud | GPT-4o, GPT-4o-mini |
| **Anthropic** | Cloud | Claude 3.5 Sonnet |
| **Google Gemini** | Cloud | Gemini 1.5 Flash/Pro |
| **OpenRouter** | Cloud | Aggregated model access |
| **DeepSeek** | Cloud | DeepSeek Chat |

## Usage

1. Upload CSV/Excel files (multi-file supported) or use existing database
2. Choose overwrite/incremental and confirm primary keys
3. Enter an analysis request (e.g., retention trend, sales by region)
4. AI checks feasibility and selects tables
5. Analysis runs and charts are generated
6. Ask follow-up questions

## Project Structure

```
ai-agent-for-big-data/
├── app.py              # Streamlit app
├── agents/
│   ├── schema_agent.py    # schema check
│   ├── etl_agent.py       # ETL transformations
│   ├── analysis_agent.py  # analysis + visualization
│   └── qa_agent.py        # Q&A
├── core/
│   ├── database.py        # DuckDB utilities
│   ├── llm.py             # LiteLLM client
│   └── executor.py        # SQL safety checks
├── graph/
│   └── workflow.py        # LangGraph workflow
├── requirements.txt
├── .env.example
└── README.md
```

## Sample Data

The `sample_data/` directory includes example CSV files.

## Notes

- Local testing only, no Docker isolation
- Single-user mode
- Data stored in `data/analytics.duckdb`

## Tech Stack

- LangGraph
- DuckDB
- LiteLLM
- Streamlit
- Plotly

## Roadmap

- [ ] Docker isolation
- [ ] Multi-tenant support
- [ ] dbt integration
- [ ] More chart types
