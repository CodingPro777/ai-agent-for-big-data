"""Plotly chart helpers."""
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go


def _normalize_chart_columns(df, x, y, color):
    columns = list(df.columns)
    if not columns:
        return None, None, None

    if x not in columns:
        x = columns[0]

    numeric_cols = [
        col for col in columns if pd.api.types.is_numeric_dtype(df[col])
    ]
    if y not in columns:
        y = next((col for col in numeric_cols if col != x), None)

    if color not in columns:
        color = None

    return x, y, color


def _split_columns_by_type(df):
    numeric_cols = [
        col for col in df.columns if pd.api.types.is_numeric_dtype(df[col])
    ]
    categorical_cols = [col for col in df.columns if col not in numeric_cols]
    return numeric_cols, categorical_cols


def _prefer_categorical_axis(df, x, y):
    numeric_cols, categorical_cols = _split_columns_by_type(df)
    if not categorical_cols:
        return x, y

    x_is_numeric = x in numeric_cols
    y_is_numeric = y in numeric_cols if y else False
    y_is_categorical = y in categorical_cols if y else False

    if x_is_numeric and y_is_numeric:
        x = categorical_cols[0]
    elif x_is_numeric and y_is_categorical:
        x, y = y, x
    elif x_is_numeric and not y:
        x = categorical_cols[0]

    if y is None or y in categorical_cols:
        y = next((col for col in numeric_cols if col != x), None)

    return x, y


def _coerce_categorical(df, x):
    if x is None:
        return df
    if pd.api.types.is_numeric_dtype(df[x]):
        df = df.copy()
        df[x] = df[x].astype(str)
    return df


def _table_figure(df, title):
    fig = go.Figure(data=[go.Table(
        header=dict(values=list(df.columns)),
        cells=dict(values=[df[col] for col in df.columns]),
    )])
    fig.update_layout(title=title)
    return fig


def create_chart(df, chart_type: str, config: dict, language: str | None = None):
    """Create a Plotly chart from a dataframe and config."""
    lang = (language or "").lower()
    default_title = "分析结果" if lang == "zh" else "Analysis Results"
    title = config.get("title") or default_title
    x = config.get("x")
    y = config.get("y")
    color = config.get("color")
    raw_y = y

    if df is None or df.empty:
        return _table_figure(pd.DataFrame(), title)

    x, y, color = _normalize_chart_columns(df, x, y, color)

    if chart_type == "histogram":
        if raw_y is None or raw_y not in df.columns:
            y = None
        fig = px.histogram(df, x=x, y=y, color=color, title=title)
    elif chart_type == "bar":
        x, y = _prefer_categorical_axis(df, x, y)
        plot_df = _coerce_categorical(df, x)
        if y is None:
            counts = plot_df[x].value_counts(dropna=False).reset_index()
            counts.columns = [x, "count"]
            fig = px.bar(counts, x=x, y="count", title=title)
        else:
            fig = px.bar(plot_df, x=x, y=y, color=color, title=title)
    elif chart_type == "line":
        if y is None:
            fig = _table_figure(df, title)
        else:
            fig = px.line(df, x=x, y=y, color=color, title=title)
    elif chart_type == "scatter":
        if y is None:
            fig = _table_figure(df, title)
        else:
            fig = px.scatter(df, x=x, y=y, color=color, title=title)
    elif chart_type == "pie":
        if raw_y is None or raw_y not in df.columns:
            y = None
        x, y = _prefer_categorical_axis(df, x, y)
        plot_df = _coerce_categorical(df, x)
        fig = px.pie(plot_df, names=x, values=y, title=title)
    elif chart_type == "heatmap":
        fig = px.imshow(df, title=title)
    else:  # table
        fig = _table_figure(df, title)

    return fig
