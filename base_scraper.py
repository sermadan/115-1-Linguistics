import re
import time
import random
from abc import ABC, abstractmethod
from collections import defaultdict
import pandas as pd


class BaseNewsScraper(ABC):
    """新聞爬蟲抽象基礎類別：統一管理 URL 池建立、每日隨機抽樣與研究指標編碼"""

    def __init__(self, media_name, start_date, end_date, samples_per_day=3, seed=42):
        self.media_name = media_name
        self.start_date = start_date  # 格式: "YYYYMMDD"
        self.end_date = end_date      # 格式: "YYYYMMDD"
        self.samples_per_day = samples_per_day
        self.seed = seed

        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7"
        }

    @abstractmethod
    def fetch_search_page(self, keyword, page):
        """
        子類別必須實作：抓取搜尋列表第 page 頁。
        回傳 list of dict，每個 dict 必須包含:
        {"url": str, "channel": str, "list_date": "YYYY/MM/DD", "search_kw": str}
        若已無資料或超出日期範圍，回傳空 list [] 或停止旗標。
        """
        pass

    @abstractmethod
    def parse_article(self, url):
        """
        子類別必須實作：Visit 單篇新聞網址，回傳 (title, full_text)
        """
        pass

    def _is_date_in_range(self, date_str):
        """檢查 YYYY/MM/DD 是否落在 [start_date, end_date] 區間內"""
        clean_date = date_str.replace("-", "/").strip()
        parts = clean_date.split("/")
        if len(parts) != 3:
            return False
        ymd = f"{parts[0]}{parts[1].zfill(2)}{parts[2].zfill(2)}"
        return self.start_date <= ymd <= self.end_date

    def _is_date_before_start(self, date_str):
        """檢查日期是否已經早於 start_date（用於按時間排序的搜尋 API 提前終止翻頁）"""
        clean_date = date_str.replace("-", "/").strip()
        parts = clean_date.split("/")
        if len(parts) != 3:
            return False
        ymd = f"{parts[0]}{parts[1].zfill(2)}{parts[2].zfill(2)}"
        return ymd < self.start_date

    def analyze_titles_detailed(self, text, target_group="賴清德"):
        """計算第 1 個、第 2~n 個、第 1~n 個三種編碼數據"""
        if target_group == "賴清德":
            pattern = re.compile(r'(總統賴清德)|(賴清德總統|賴總統)|(賴清德)')
        elif target_group == "習近平":
            titles = r'(?:中共中央總書記|總書記|國家主席|主席)'
            pattern = re.compile(rf'({titles}習近平)|(習近平{titles}|習{titles})|(習近平)')
        else:
            return None

        mentions = []
        for match in pattern.finditer(text):
            if match.group(1):
                mentions.append((1, match.group(1)))
            elif match.group(2):
                mentions.append((2, match.group(2)))
            elif match.group(3):
                mentions.append((3, match.group(3)))

        total_n = len(mentions)
        if total_n == 0:
            return None

        # 1. 第 1 個 (首稱)
        first_code, first_word = mentions[0]
        first_label_map = {1: "1_職稱在前", 2: "2_職稱在後", 3: "3_僅用姓名"}
        f_c1 = 1 if first_code == 1 else 0
        f_c2 = 1 if first_code == 2 else 0
        f_c3 = 1 if first_code == 3 else 0

        # 2. 第 2~n 個 (後續提及)
        rest_mentions = mentions[1:]
        r_c1 = sum(1 for code, _ in rest_mentions if code == 1)
        r_c2 = sum(1 for code, _ in rest_mentions if code == 2)
        r_c3 = sum(1 for code, _ in rest_mentions if code == 3)
        r_total = len(rest_mentions)
        r_ratio = round(((r_c1 + r_c2) / r_total * 100), 2) if r_total > 0 else 0.0

        # 3. 第 1~n 個 (全篇總計)
        all_c1 = f_c1 + r_c1
        all_c2 = f_c2 + r_c2
        all_c3 = f_c3 + r_c3
        all_ratio = round(((all_c1 + all_c2) / total_n * 100), 2)

        return {
            "第1個_類別": first_label_map[first_code],
            "第1個_實際用詞": first_word,
            "第1個_職稱在前": f_c1,
            "第1個_職稱在後": f_c2,
            "第1個_僅用姓名": f_c3,
            "第2~n個_職稱在前": r_c1,
            "第2~n個_職稱在後": r_c2,
            "第2~n個_僅用姓名": r_c3,
            "第2~n個_總次數": r_total,
            "第2~n個_職稱比例(%)": r_ratio,
            "第1~n個_職稱在前": all_c1,
            "第1~n個_職稱在後": all_c2,
            "第1~n個_僅用姓名": all_c3,
            "第1~n個_總次數": total_n,
            "第1~n個_職稱比例(%)": all_ratio,
            "出現順序紀錄": " -> ".join([w for _, w in mentions])
        }

    def run(self, keywords, target_group="賴清德", output_csv=None):
        """執行完整兩階段爬蟲：1.建立每日URL池 -> 2.每日隨機抽樣並Visit"""
        if self.seed is not None:
            random.seed(self.seed)

        daily_url_pool = defaultdict(list)
        seen_urls = set()

        print(f"\n================ [{self.media_name}] 階段一：建立每日 URL 清單 ================")
        for kw in keywords:
            page = 1
            while True:
                items, should_stop = self.fetch_search_page(kw, page)
                if not items and should_stop:
                    break

                for item in items:
                    url = item["url"]
                    pub_date = item["list_date"]
                    if url not in seen_urls and self._is_date_in_range(pub_date):
                        seen_urls.add(url)
                        # 統一日期格式為 YYYY/MM/DD
                        norm_date = pub_date.replace("-", "/")
                        item["list_date"] = norm_date
                        daily_url_pool[norm_date].append(item)

                if should_stop:
                    break
                page += 1
                time.sleep(1.0)

        total_urls = sum(len(v) for v in daily_url_pool.values())
        print(f"[{self.media_name}] URL 池建立完成：共 {len(daily_url_pool)} 天，合計 {total_urls} 個不重複網址。")

        # 階段二：每日隨機抽取 samples_per_day 個 URL
        selected_items = []
        for pub_date in sorted(daily_url_pool.keys()):
            day_list = daily_url_pool[pub_date]
            k = min(len(day_list), self.samples_per_day)
            selected_items.extend(random.sample(day_list, k))

        print(f"\n================ [{self.media_name}] 階段二：隨機抽中 {len(selected_items)} 篇進行 Visit ================")
        collected_data = []
        for idx, item in enumerate(selected_items, 1):
            print(f"[{idx}/{len(selected_items)}] {item['list_date']} ({item['channel']}) -> Visit: {item['url']}")
            title, full_text = self.parse_article(item["url"])

            if full_text and ("專訪" not in title):
                stats = self.analyze_titles_detailed(full_text, target_group=target_group)
                if stats:
                    row = {
                        "媒體": self.media_name,
                        "來源關鍵字": item["search_kw"],
                        "版面": item["channel"],
                        "發布日期": item["list_date"],
                        "標題": title,
                        **stats,
                        "網址": item["url"],
                        "內文": full_text
                    }
                    collected_data.append(row)
                    print(f"   -> 成功編碼！首稱:{stats['第1個_實際用詞']} | 全篇比例:{stats['第1~n個_職稱比例(%)']}%")
                else:
                    print("   -> [略過] 內文未出現目標稱謂")
            time.sleep(1.2)

        df = pd.DataFrame(collected_data)
        if not df.empty:
            filename = output_csv or f"{self.media_name}_{target_group}_每日隨機抽{self.samples_per_day}篇.csv"
            df.to_csv(filename, index=False, encoding="utf-8-sig")
            print(f"\n[{self.media_name}] 全部完成！共儲存 {len(df)} 筆資料至 {filename}")
        else:
            print(f"\n[{self.media_name}] 未收集到有效資料。")
        return df