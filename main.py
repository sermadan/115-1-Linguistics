import pandas as pd
from ltn_scraper import LTNScraper
from udn_scraper import UDNScraper
from cna_scraper import CNAScraper
from bbc_scraper import BBCScraper

if __name__ == "__main__":
    START_DATE = "20260501"
    END_DATE = "20261130"
    KEYWORDS = ["賴清德", "賴總統"]
    TARGET_GROUP = "賴清德"
    SAMPLES_PER_DAY = 10

    # ==========================================
    # 🎛️ 單獨測試開關：想測哪家就把哪家設為 True，其他設 False
    # ==========================================
    RUN_SWITCH = {
        "cna": False,    # 只想單獨測中央社，就把這裡設 True，其他設 False
        "udn": False,
        "ltn": False,
        "bbc": True
    }

    # 對應各家爬蟲類別
    SCRAPER_CLASSES = {
        "cna": ("中央社", CNAScraper),
        "udn": ("聯合報", UDNScraper),
        "ltn": ("自由時報", LTNScraper),
        "bbc": ("BBC中文", BBCScraper)
    }

    results = []

    for key, is_enabled in RUN_SWITCH.items():
        if not is_enabled:
            continue

        media_name, scraper_cls = SCRAPER_CLASSES[key]
        print(f"\n>>> 啟動單獨執行模式：【{media_name} ({key.upper()})】 <<<")

        scraper = scraper_cls(
            start_date=START_DATE,
            end_date=END_DATE,
            samples_per_day=SAMPLES_PER_DAY,
            seed=42
        )
        df = scraper.run(
            keywords=KEYWORDS,
            target_group=TARGET_GROUP,
            output_csv=f"{media_name}_{TARGET_GROUP}_每日隨機抽{SAMPLES_PER_DAY}篇.csv"
        )
        if not df.empty:
            results.append(df)