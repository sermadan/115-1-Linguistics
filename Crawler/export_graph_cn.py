import os
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

MEDIA_COLORS = {
    "新華社": "#9467bd",     # 紫色
    "新華網": "#9467bd",     # 紫色
    "人民日報": "#d62728",   # 紅色
    "人民網": "#d62728",     # 紅色
    "BBC中文": "#17becf",    # 青藍色（僅顯示於直方條圖）
    "BBC中文網": "#17becf",  # 青藍色（相容主程式檔名/媒體欄）
    "南方都市報": "#2c2ca0",
}


def _calc_first_has_title(df):
    """計算每篇文章「首稱（第 1 個）」是否有職稱（100% 或 0%）"""
    if "第1個_排列方式" in df.columns:
        s = df["第1個_排列方式"].astype(str)
        return (s.str.contains("職稱在前") | s.str.contains("職稱在後")).astype(float) * 100
    first_total = df["第1~n個_總次數"] - df["第2~n個_總次數"]
    first_titled = (
        (df["第1~n個_職稱在前"] - df["第2~n個_職稱在前"])
        + (df["第1~n個_職稱在後"] - df["第2~n個_職稱在後"])
    )
    return (first_titled / first_total.replace(0, pd.NA)) * 100


def aggregate_by_freq(dataframe, freq_code):
    """將單一媒體的 DataFrame 按 'D'(每日) 或 'W-MON'(每週) 彙整"""
    df_copy = dataframe.copy()
    df_copy["第1個_職稱比例(%)"] = _calc_first_has_title(df_copy)
    df_copy.loc[df_copy["第2~n個_總次數"] == 0, "第2~n個_職稱比例(%)"] = pd.NA

    grouped = df_copy.set_index("日期").resample(freq_code).agg({
        "標題": "count",
        "第1個_職稱比例(%)": "mean",
        "第1~n個_職稱比例(%)": "mean",
        "第2~n個_職稱比例(%)": "mean",
    }).reset_index()

    grouped = grouped[grouped["標題"] > 0].copy()
    grouped["第1個_職稱比例(%)"] = grouped["第1個_職稱比例(%)"].round(2)
    grouped["第1~n個_職稱比例(%)"] = grouped["第1~n個_職稱比例(%)"].round(2)
    grouped["第2~n個_職稱比例(%)"] = grouped["第2~n個_職稱比例(%)"].round(2)
    return grouped


def generate_multi_media_comparison(csv_files, target_name="習近平", auto_open=True):
    """讀取多份報紙 CSV，產生 2×3 網格跨媒體比較互動圖表"""
    media_dfs = {}
    for path in csv_files:
        if os.path.exists(path):
            df_temp = pd.read_csv(path, encoding="utf-8-sig")
            if not df_temp.empty:
                df_temp["日期"] = pd.to_datetime(df_temp["發布日期"])
                m_name = df_temp["媒體"].dropna().unique()[0]
                media_dfs[m_name] = df_temp
        else:
            print(f"[提示] 尚未找到 {path}，將先比較目前已存在的媒體。")

    if len(media_dfs) < 1:
        print("[錯誤] 沒有任何可用的 CSV 檔案可供繪圖。")
        return

    media_names = list(media_dfs.keys())
    print(f"準備進行 2×3 跨媒體並排比較，載入媒體：{media_names}")

    fig = make_subplots(
        rows=2, cols=3,
        vertical_spacing=0.16,
        horizontal_spacing=0.06,
        subplot_titles=(
            "首稱（第 1 個）職稱比例趨勢 (%)",
            "全篇（第 1~n 個）職稱比例趨勢 (%)",
            "後續（第 2~n 個）職稱比例趨勢 (%)",
            "首稱（第 1 個）排列整體佔比 (%)",
            "全篇（第 1~n 個）排列整體佔比 (%)",
            "後續（第 2~n 個）排列整體佔比 (%)"
        )
    )

    daily_trace_indices = []
    weekly_trace_indices = []
    static_bar_indices = []

    # 不畫折線圖的媒體名單（僅顯示在下方直方條圖）
    BAR_ONLY_MEDIA = {"BBC中文", "BBC中文網"}

    # --- Row 1：三欄時間趨勢折線圖（Col 1: 第1個 / Col 2: 第1~n個 / Col 3: 第2~n個）---
    trend_cols = [
        ("第1個_職稱比例(%)", "首稱"),
        ("第1~n個_職稱比例(%)", "全篇"),
        ("第2~n個_職稱比例(%)", "後續"),
    ]

    for m_name in media_names:
        if m_name in BAR_ONLY_MEDIA:
            continue

        df_m = media_dfs[m_name]
        color = MEDIA_COLORS.get(m_name, None)
        df_daily = aggregate_by_freq(df_m, "D")
        df_weekly = aggregate_by_freq(df_m, "W-MON")

        for col_idx, (metric_col, label_prefix) in enumerate(trend_cols, start=1):
            # 每日圖層
            fig.add_trace(go.Scatter(
                x=df_daily["日期"], y=df_daily[metric_col],
                mode="lines+markers",
                name=f"{m_name} (日)",
                legendgroup=m_name,
                showlegend=(col_idx == 1),
                line=dict(color=color, width=2),
                marker=dict(size=5),
                hovertemplate=f"<b>{m_name}</b><br>日期: %{{x|%Y-%m-%d}}<br>{label_prefix}職稱比例: %{{y}}%<extra></extra>",
                visible=True
            ), row=1, col=col_idx)
            daily_trace_indices.append(len(fig.data) - 1)

            # 每週圖層
            fig.add_trace(go.Scatter(
                x=df_weekly["日期"], y=df_weekly[metric_col],
                mode="lines+markers",
                name=f"{m_name} (週)",
                legendgroup=m_name,
                showlegend=(col_idx == 1),
                line=dict(color=color, width=3),
                marker=dict(size=7),
                hovertemplate=f"<b>{m_name}</b><br>週起始日: %{{x|%Y-%m-%d}}<br>{label_prefix}職稱比例: %{{y}}%<extra></extra>",
                visible=False
            ), row=1, col=col_idx)
            weekly_trace_indices.append(len(fig.data) - 1)

    # --- Row 2：三欄整體排列長條圖（Col 1: 第1個 / Col 2: 第1~n個 / Col 3: 第2~n個）---
    categories = ["1_職稱在前", "2_職稱在後", "3_僅用姓名"]
    for m_name in media_names:
        df_m = media_dfs[m_name]
        color = MEDIA_COLORS.get(m_name, None)

        # Col 1: 第 1 個（首稱）
        if "第1個_排列方式" in df_m.columns:
            first_s = df_m["第1個_排列方式"].astype(str)
            c1_f = first_s.str.contains("職稱在前").sum()
            c2_f = first_s.str.contains("職稱在後").sum()
            c3_f = first_s.str.contains("僅用姓名").sum()
        else:
            c1_f = (df_m["第1~n個_職稱在前"] - df_m["第2~n個_職稱在前"]).sum()
            c2_f = (df_m["第1~n個_職稱在後"] - df_m["第2~n個_職稱在後"]).sum()
            c3_f = (df_m["第1~n個_僅用姓名"] - df_m["第2~n個_僅用姓名"]).sum()

        # Col 2: 第 1~n 個（全篇）
        c1_a = df_m["第1~n個_職稱在前"].sum()
        c2_a = df_m["第1~n個_職稱在後"].sum()
        c3_a = df_m["第1~n個_僅用姓名"].sum()

        # Col 3: 第 2~n 個（後續）
        c1_s = df_m["第2~n個_職稱在前"].sum()
        c2_s = df_m["第2~n個_職稱在後"].sum()
        c3_s = df_m["第2~n個_僅用姓名"].sum()

        bar_datasets = [
            (1, "首稱 (第1個)", [c1_f, c2_f, c3_f]),
            (2, "全篇 (第1~n個)", [c1_a, c2_a, c3_a]),
            (3, "後續 (第2~n個)", [c1_s, c2_s, c3_s]),
        ]

        for col_idx, stage_label, counts in bar_datasets:
            tot = sum(counts)
            ratios = [round(c / tot * 100, 2) if tot > 0 else 0 for c in counts]
            fig.add_trace(go.Bar(
                x=categories,
                y=ratios,
                name=f"{m_name} (長條)" if m_name in BAR_ONLY_MEDIA else m_name,
                legendgroup=m_name,
                # BBC 沒有折線圖圖例，因此在第 1 個長條圖顯示圖例
                showlegend=(m_name in BAR_ONLY_MEDIA and col_idx == 1),
                marker_color=color,
                text=[f"{r}%" for r in ratios],
                textposition="auto",
                hovertemplate=f"<b>{m_name} ({stage_label})</b><br>類別: %{{x}}<br>佔比: %{{y}}%<extra></extra>",
                visible=True
            ), row=2, col=col_idx)
            static_bar_indices.append(len(fig.data) - 1)

    # --- 切換按鈕狀態 ---
    total_traces = len(fig.data)
    vis_daily = [False] * total_traces
    vis_weekly = [False] * total_traces

    for i in daily_trace_indices:
        vis_daily[i] = True
    for i in weekly_trace_indices:
        vis_weekly[i] = True
    for i in static_bar_indices:
        vis_daily[i] = True
        vis_weekly[i] = True

    fig.update_layout(
        title=f"多報跨媒體比較（2×3）：「{target_name}」稱謂結構（{' vs. '.join(media_names)}）",
        barmode="group",
        hovermode="closest",
        height=760,
        template="plotly_white",
        dragmode=False,
        updatemenus=[
            dict(
                type="buttons",
                direction="right",
                x=0.0,
                y=1.10,
                showactive=True,
                buttons=[
                    dict(
                        label="📅 每日趨勢 (Daily)",
                        method="update",
                        args=[
                            {"visible": vis_daily},
                            {"title": f"多報跨媒體比較（2×3）：「{target_name}」稱謂結構 — 【每日趨勢】"}
                        ]
                    ),
                    dict(
                        label="📊 每週趨勢 (Weekly)",
                        method="update",
                        args=[
                            {"visible": vis_weekly},
                            {"title": f"多報跨媒體比較（2×3）：「{target_name}」稱謂結構 — 【每週趨勢】"}
                        ]
                    ),
                ],
            )
        ]
    )

    fig.update_xaxes(fixedrange=True)
    fig.update_yaxes(fixedrange=True, range=[0, 105])
    fig.update_yaxes(title_text="職稱比例 (%)", row=1, col=1)
    fig.update_yaxes(title_text="排列佔比 (%)", row=2, col=1)

    output_html = f"多報跨媒體比較_{target_name}_2x3圖表.html"
    fig.write_html(output_html, config={"displayModeBar": False})
    print(f"[成功] 已產生 2×3 跨媒體比較圖表：{output_html}")

    if auto_open:
        fig.show(config={"displayModeBar": False})


if __name__ == "__main__":
    media_csv_list = [
        "新華社_習近平_每日隨機抽10篇.csv",
        "人民日報_習近平_每日隨機抽10篇.csv",
        "南方都市報_習近平_每日隨機抽10篇.csv",
        "BBC中文網_習近平_每日隨機抽10篇.csv",
        "BBC中文_習近平_每日隨機抽10篇.csv",
    ]

    generate_multi_media_comparison(media_csv_list, target_name="習近平", auto_open=True)