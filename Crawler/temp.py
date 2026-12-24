import re
import pandas as pd

# 讀取你剛剛跑出來的 CSV（檔名改成你實際的檔名）
csv_path = "南方都市報_習近平_每日隨機抽10篇.csv"
df = pd.read_csv(csv_path)

WIRE_PATTERN = re.compile(
    r"(?:来源|來源|稿源|轉自|转自)[：:\s]*(?:新华社|新華社|新华网|新華網|人民日报|人民日報|人民网|人民網|央视|央視)"
    r"|"
    r"(?:新华社|人民日报).{0,15}\d{1,2}日电"
)

# 排除「內文前 200 字或後 200 字」含有新華社／人民日報／央視來源的通稿
mask = df["內文"].fillna("").apply(
    lambda txt: bool(WIRE_PATTERN.search(txt[:200]) or WIRE_PATTERN.search(txt[-200:]))
)

print(f"原本筆數: {len(df)} | 排除通稿: {mask.sum()} | 剩餘筆數: {(~mask).sum()}")

clean_df = df[~mask].copy()
clean_df.to_csv(csv_path.replace(".csv", "_已排除通稿.csv"), index=False, encoding="utf-8-sig")