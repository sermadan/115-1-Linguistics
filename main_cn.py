import pandas as pd
from xinhua_scraper import XinhuaScraper
from people_scraper import PeopleDailyScraper
from scmp_scraper import SCMPScraper

if __name__ == "__main__":
    START_DATE = "20260501"
    END_DATE = "20261130"
    TARGET_GROUP = "習近平"   # 可改為 "習近平" 或 "賴清德"
    SAMPLES_PER_DAY = 10

    # ==========================================
    # 🎛️ 單獨測試開關：想測哪家就把哪家設為 True，其他設 False
    # ==========================================
    RUN_SWITCH = {
        "xinhua": True,   # 新華社（新華網）
        "people": True,   # 人民日報（人民網）
        "scmp": True      # 南華早報（中文報導）
    }

    # 對應各家爬蟲類別與其語系關鍵字（簡體官媒用簡體檢索，港媒繁體版用繁體檢索）
    SCRAPER_CONFIG = {
        "xinhua": {
            "name": "新華社",
            "cls": XinhuaScraper,
            "keywords": ["习近平"] if TARGET_GROUP == "習近平" else ["赖清德"]
        },
        "people": {
            "name": "人民日報",
            "cls": PeopleDailyScraper,
            "keywords": ["习近平"] if TARGET_GROUP == "習近平" else ["赖清德"]
        },
        "scmp": {
            "name": "南華早報",
            "cls": SCMPScraper,
            "keywords": ["習近平", "習主席"] if TARGET_GROUP == "習近平" else ["賴清德", "賴總統"]
        }
    }

    results = []

    for key, is_enabled in RUN_SWITCH.items():
        if not is_enabled:
            continue

        cfg = SCRAPER_CONFIG[key]
        media_name = cfg["name"]
        scraper_cls = cfg["cls"]
        keywords = cfg["keywords"]

        print(f"\n>>> 啟動執行模式：【{media_name} ({key.upper()})】 | 檢索詞：{keywords} <<<")

        scraper = scraper_cls(
            start_date=START_DATE,
            end_date=END_DATE,
            samples_per_day=SAMPLES_PER_DAY,
            seed=42
        )
        df = scraper.run(
            keywords=keywords,
            target_group=TARGET_GROUP,
            output_csv=f"{media_name}_{TARGET_GROUP}_每日隨機抽{SAMPLES_PER_DAY}篇.csv"
        )
        if not df.empty:
            results.append(df)