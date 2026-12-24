import pandas as pd
from scipy import stats

files = [
    '中央社_賴清德_每日隨機抽10篇.csv',
    '聯合報_賴清德_每日隨機抽10篇.csv',
    '自由時報_賴清德_每日隨機抽10篇.csv'
]
df = pd.concat([pd.read_csv(f, encoding='utf-8-sig') for f in files], ignore_index=True)
df['發布日期_dt'] = pd.to_datetime(df['發布日期'], errors='coerce')
df['週'] = df['發布日期_dt'].dt.to_period('W').astype(str)

# 以每週為單位，計算各報社「第1~n個_職稱比例(%)」的平均值
wk_mean = df.pivot_table(index='週', columns='媒體', values='第1~n個_職稱比例(%)', aggfunc='mean')

# 1. 三條折線高低差異檢定
f_stat, f_p = stats.f_oneway(wk_mean['中央社'], wk_mean['聯合報'], wk_mean['自由時報'])
fr_stat, fr_p = stats.friedmanchisquare(wk_mean['中央社'], wk_mean['聯合報'], wk_mean['自由時報'])

# 2. 三條折線兩兩相關係數
for a, b in [('中央社', '聯合報'), ('中央社', '自由時報'), ('聯合報', '自由時報')]:
    r, p = stats.pearsonr(wk_mean[a], wk_mean[b])
    print(f"{a} vs {b}: r = {r:.4f}, p = {p:.4f}")