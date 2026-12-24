import os
import glob
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots


def aggregate_by_freq(dataframe, freq_code):
    """
    將單一媒體的 DataFrame 按 'D'(每日) 或 'W-MON'(每週) 彙整
    """
    df_copy = dataframe.copy()
    # 若該篇整篇只出現 1 次領導人 (第2~n個_總次數 == 0)，將第2~n個比例設為 NaN，計算平均時自動排除
    df_copy.loc[df_copy["第2~n個_總次數"] == 0, "第2~n個_職稱比例(%)"] = pd.NA

    grouped = df_copy.set_index("日期").resample(freq_code).agg({
        "標題": "count",                         # 該時間區間的文章篇數
        "第1~n個_職稱比例(%)": "mean",          # 全篇平均職稱提及比例
        "第2~n個_職稱比例(%)": "mean",          # 後續提及平均職稱比例 (自動忽略 NaN)
        "第1~n個_職稱在前": "sum",              # 職稱在前總次數
        "第1~n個_職稱在後": "sum",              # 職稱在後總次數
        "第1~n個_僅用姓名": "sum",              # 僅用姓名總次數
        "第1~n個_總次數": "sum"                 # 總提及次數
    }).reset_index()

    # 過濾掉沒有新聞的日期區間，避免折線圖掉到 0
    grouped = grouped[grouped["標題"] > 0].copy()

    # 計算該時間段內「三種排列方式」各自佔比 (%)
    grouped["職稱在前_佔比(%)"] = (grouped["第1~n個_職稱在前"] / grouped["第1~n個_總次數"] * 100).round(2)
    grouped["職稱在後_佔比(%)"] = (grouped["第1~n個_職稱在後"] / grouped["第1~n個_總次數"] * 100).round(2)
    grouped["僅用姓名_佔比(%)"] = (grouped["第1~n個_僅用姓名"] / grouped["第1~n個_總次數"] * 100).round(2)

    grouped["第1~n個_職稱比例(%)"] = grouped["第1~n個_職稱比例(%)"].round(2)
    grouped["第2~n個_職稱比例(%)"] = grouped["第2~n個_職稱比例(%)"].round(2)

    return grouped


def generate_media_chart(csv_path, media_label=None, target_name="賴清德", auto_open=False):
    """
    讀取單一報紙（或合併總表）的 CSV，產生該報紙專屬的日/週互動趨勢圖 HTML
    """
    if not os.path.exists(csv_path):
        print(f"[跳過] 找不到檔案：{csv_path}")
        return

    df = pd.read_csv(csv_path, encoding="utf-8-sig")
    if df.empty:
        print(f"[跳過] 檔案內容為空：{csv_path}")
        return

    # 自動從 CSV 的「媒體」欄位抓取報紙名稱（若未手動指定）
    if media_label is None:
        unique_media = df["媒體"].dropna().unique()
        media_label = unique_media[0] if len(unique_media) == 1 else "多報合併總表"

    df["日期"] = pd.to_datetime(df["發布日期"])

    df_daily = aggregate_by_freq(df, "D")
    df_weekly = aggregate_by_freq(df, "W-MON")

    fig = make_subplots(
        rows=2, cols=1,
        shared_xaxes=True,
        vertical_spacing=0.12,
        subplot_titles=(
            f"指標一：【{media_label}】職稱提及比例趨勢（全篇 vs. 第2~n次後續提及）",
            f"指標二：【{media_label}】三種稱謂排列方式佔比分布（%）"
        )
    )

    # --- 加入【每天 (Daily)】圖層 (預設顯示) ---
    fig.add_trace(go.Scatter(
        x=df_daily["日期"], y=df_daily["第1~n個_職稱比例(%)"],
        mode="lines+markers", name="全篇平均職稱比例 (日)",
        line=dict(color="#1f77b4", width=2),
        hovertemplate="日期: %{x|%Y-%m-%d}<br>全篇職稱比例: %{y}%<extra></extra>",
        visible=True
    ), row=1, col=1)

    fig.add_trace(go.Scatter(
        x=df_daily["日期"], y=df_daily["第2~n個_職稱比例(%)"],
        mode="lines+markers", name="第2~n次職稱比例 (日)",
        line=dict(color="#ff7f0e", width=2, dash="dash"),
        hovertemplate="日期: %{x|%Y-%m-%d}<br>後續職稱比例: %{y}%<extra></extra>",
        visible=True
    ), row=1, col=1)

    fig.add_trace(go.Bar(
        x=df_daily["日期"], y=df_daily["職稱在前_佔比(%)"],
        name="1_職稱在前 (日)", marker_color="#2ca02c",
        visible=True
    ), row=2, col=1)

    fig.add_trace(go.Bar(
        x=df_daily["日期"], y=df_daily["職稱在後_佔比(%)"],
        name="2_職稱在後 (日)", marker_color="#17becf",
        visible=True
    ), row=2, col=1)

    fig.add_trace(go.Bar(
        x=df_daily["日期"], y=df_daily["僅用姓名_佔比(%)"],
        name="3_僅用姓名 (日)", marker_color="#d62728",
        visible=True
    ), row=2, col=1)

    # --- 加入【每週 (Weekly)】圖層 (預設隱藏，按按鈕切換) ---
    fig.add_trace(go.Scatter(
        x=df_weekly["日期"], y=df_weekly["第1~n個_職稱比例(%)"],
        mode="lines+markers", name="全篇平均職稱比例 (週)",
        line=dict(color="#1f77b4", width=3), marker=dict(size=8),
        hovertemplate="週起始日: %{x|%Y-%m-%d}<br>全篇職稱比例: %{y}%<extra></extra>",
        visible=False
    ), row=1, col=1)

    fig.add_trace(go.Scatter(
        x=df_weekly["日期"], y=df_weekly["第2~n個_職稱比例(%)"],
        mode="lines+markers", name="第2~n次職稱比例 (週)",
        line=dict(color="#ff7f0e", width=3, dash="dash"), marker=dict(size=8),
        hovertemplate="週起始日: %{x|%Y-%m-%d}<br>後續職稱比例: %{y}%<extra></extra>",
        visible=False
    ), row=1, col=1)

    fig.add_trace(go.Bar(
        x=df_weekly["日期"], y=df_weekly["職稱在前_佔比(%)"],
        name="1_職稱在前 (週)", marker_color="#2ca02c",
        visible=False
    ), row=2, col=1)

    fig.add_trace(go.Bar(
        x=df_weekly["日期"], y=df_weekly["職稱在後_佔比(%)"],
        name="2_職稱在後 (週)", marker_color="#17becf",
        visible=False
    ), row=2, col=1)

    fig.add_trace(go.Bar(
        x=df_weekly["日期"], y=df_weekly["僅用姓名_佔比(%)"],
        name="3_僅用姓名 (週)", marker_color="#d62728",
        visible=False
    ), row=2, col=1)

    # --- 設定互動按鈕與縮放拉桿 ---
    fig.update_layout(
        title=f"【{media_label}】「{target_name}」職稱使用時間趨勢圖（共 {len(df)} 篇樣本）",
        barmode="stack",
        hovermode="x unified",
        height=750,
        template="plotly_white",
        updatemenus=[
            dict(
                type="buttons",
                direction="right",
                x=0.0,
                y=1.12,
                showactive=True,
                buttons=[
                    dict(
                        label="📅 每日數據 (Daily)",
                        method="update",
                        args=[
                            {"visible": [True, True, True, True, True, False, False, False, False, False]},
                            {"title": f"【{media_label}】「{target_name}」職稱使用趨勢 — 【每日 (Daily)】"}
                        ]
                    ),
                    dict(
                        label="📊 每週彙整 (Weekly)",
                        method="update",
                        args=[
                            {"visible": [False, False, False, False, False, True, True, True, True, True]},
                            {"title": f"【{media_label}】「{target_name}」職稱使用趨勢 — 【每週 (Weekly)】"}
                        ]
                    ),
                ],
            )
        ]
    )

    fig.update_xaxes(rangeslider_visible=True, rangeslider_thickness=0.06, row=2, col=1)
    fig.update_yaxes(title_text="職稱提及比例 (%)", range=[0, 105], row=1, col=1)
    fig.update_yaxes(title_text="排列方式佔比 (%)", range=[0, 105], row=2, col=1)

    output_html = f"{media_label}_{target_name}_日週互動趨勢圖.html"
    fig.write_html(output_html)
    print(f"[成功] 已產生圖表：{output_html} (樣本數: {len(df)} 篇)")

    if auto_open:
        fig.show()


# ==========================================
# 主程式執行區：支援「指定清單」或「自動掃描資料夾內所有 CSV」
# ==========================================
if __name__ == "__main__":
    # 方式 A：明確指定要畫的各家報紙檔案（找不到會自動跳過，不會報錯）
    target_files = [
        "自由時報_賴清德_每日隨機抽3篇.csv",
        "聯合報_賴清德_每日隨機抽3篇.csv",
        "中央社_賴清德_每日隨機抽3篇.csv",
        "台灣媒體合併總表_賴清德_每日隨機抽3篇.csv"
    ]

    for csv_file in target_files:
        generate_media_chart(csv_file, target_name="賴清德", auto_open=False)

    # 方式 B（備用）：如果你想自動把資料夾裡所有 *_每日隨機抽3篇.csv 全部畫出來，可改用這兩行：
    # for csv_file in glob.glob("*_每日隨機抽*.csv"):
    #     generate_media_chart(csv_file, target_name="賴清德", auto_open=False)