import urllib.parse
import requests
from bs4 import BeautifulSoup
from base_scraper import BaseNewsScraper


class UDNScraper(BaseNewsScraper):
    """聯合報 (UDN 聯合新聞網) 爬蟲模組"""

    def __init__(self, start_date, end_date, samples_per_day=3, seed=42):
        super().__init__("聯合報", start_date, end_date, samples_per_day, seed)
        self.headers["Referer"] = "https://udn.com/search/word/2/"

    def fetch_search_page(self, keyword, page):
        encoded_kw = urllib.parse.quote(keyword)
        # UDN 搜尋結果 API (回傳 JSON，按時間由新到舊排序)
        api_url = (
            f"https://udn.com/api/more?page={page}"
            f"&id=search:{encoded_kw}&channelId=2&type=searchword"
        )
        print(f"[UDN] 掃描搜尋 API [{keyword}] 第 {page} 頁...")
        try:
            res = requests.get(api_url, headers=self.headers, timeout=15)
            data = res.json()
        except Exception as e:
            print(f"[UDN 錯誤] 搜尋 API 失敗: {e}")
            return [], True

        lists = data.get("lists", [])
        if not lists:
            return [], True

        items = []
        reached_older_than_start = False

        for entry in lists:
            href = entry.get("titleLink", "").strip()
            list_title = entry.get("title", "").strip()
            # UDN 時間格式通常為 "2026-11-30 14:20" 或 "2026-11-30"
            raw_time = entry.get("time", {}).get("date", "") if isinstance(entry.get("time"), dict) else str(entry.get("time", ""))
            pub_date = raw_time.split(" ")[0].strip() if raw_time else ""
            cate_title = entry.get("cateTitle", "未知").strip()

            # 若文章日期已經早於 start_date，標記停止翻頁
            if pub_date and self._is_date_before_start(pub_date):
                reached_older_than_start = True
                continue

            # 只保留 udn.com/news/story/ 主站新聞，排除評論、專訪、噓星聞/遊戲等無關頻道
            if (
                "udn.com/news/story/" in href
                and cate_title not in ["評論", "民意論壇", "社論", "聯合筆記"]
                and "專訪" not in list_title
            ):
                items.append({
                    "url": href,
                    "channel": cate_title,
                    "list_date": pub_date,
                    "search_kw": keyword
                })

        return items, reached_older_than_start

    def parse_article(self, url):
        try:
            res = requests.get(url, headers=self.headers, timeout=15)
            res.encoding = "utf-8"
            soup = BeautifulSoup(res.text, "html.parser")

            # 1. 抓取標題
            title_tag = soup.select_one("h1.article-content__title") or soup.find("h1")
            title = title_tag.text.strip() if title_tag else ""

            # 2. 抓取內文 (兼容 UDN 現行與舊版文章結構)
            content_area = (
                soup.select_one("section.article-content__editor")
                or soup.select_one("div.article-content__editor")
                or soup.select_one("div#story_body_content")
            )

            paragraphs = []
            if content_area:
                for p in content_area.find_all("p"):
                    # 排除圖片說明 (figcaption) 或文末延伸閱讀/版權宣告
                    if p.find_parent("figure") or p.find_parent("blockquote"):
                        continue
                    text = p.text.strip()
                    if (
                        text
                        and not text.startswith("延伸閱讀")
                        and not text.startswith("※ 歡迎用「轉貼」")
                        and not text.startswith("【文")
                    ):
                        paragraphs.append(text)

            return title, "\n".join(paragraphs)
        except Exception as e:
            print(f"   [UDN 錯誤] 解析失敗 {url}: {e}")
            return "", ""