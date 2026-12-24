import re
import urllib.parse
import requests
from bs4 import BeautifulSoup
from base_scraper import BaseNewsScraper


class UDNScraper(BaseNewsScraper):
    """聯合報 (UDN 聯合新聞網) 爬蟲模組（含首段電頭剝離與防雜訊處理）"""

    # 移除聯合報常見的文首記者／電頭（不影響後面的正文）
    UDN_DATELINE_PATTERN = re.compile(
        r"^(?:記者[^／\s]{1,12}／[^。\n]{1,15}(?:報導|即時報導|電)|"
        r"【[^】]{1,20}／[^】]{1,15}(?:報導|電)】)\s*"
    )

    def __init__(self, start_date, end_date, samples_per_day=3, seed=42):
        super().__init__("聯合報", start_date, end_date, samples_per_day, seed)
        self.headers["Referer"] = "https://udn.com/search/word/2/"

    def fetch_search_page(self, keyword, page):
        encoded_kw = urllib.parse.quote(keyword)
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
            raw_time = (
                entry.get("time", {}).get("date", "")
                if isinstance(entry.get("time"), dict)
                else str(entry.get("time", ""))
            )
            pub_date = raw_time.split(" ")[0].strip() if raw_time else ""
            cate_title = entry.get("cateTitle", "未知").strip()

            if pub_date and self._is_date_before_start(pub_date):
                reached_older_than_start = True
                continue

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
            title = title_tag.get_text(strip=True) if title_tag else ""

            # 2. 抓取內文 (兼容 UDN 現行與舊版文章結構)
            content_area = (
                soup.select_one("section.article-content__editor")
                or soup.select_one("div.article-content__editor")
                or soup.select_one("div#story_body_content")
            )

            paragraphs = []
            if content_area:
                for p in content_area.find_all("p"):
                    # 排除圖片說明、引言區塊
                    if p.find_parent("figure") or p.find_parent("blockquote"):
                        continue
                    text = p.get_text(strip=True)
                    if (
                        not text
                        or text.startswith("延伸閱讀")
                        or text.startswith("※ 歡迎用「轉貼」")
                        or text.startswith("【文")
                    ):
                        continue

                    # 只剝離首段電頭／記者署名，完整保留第一段正文
                    text = self.UDN_DATELINE_PATTERN.sub("", text).strip()
                    if not text:
                        continue

                    paragraphs.append(text)

            return title, "\n".join(paragraphs)
        except Exception as e:
            print(f"   [UDN 錯誤] 解析失敗 {url}: {e}")
            return "", ""