import urllib.parse
import requests
from bs4 import BeautifulSoup
from base_scraper import BaseNewsScraper


class LTNScraper(BaseNewsScraper):
    """自由時報爬蟲模組"""

    def __init__(self, start_date, end_date, samples_per_day=3, seed=42):
        super().__init__("自由時報", start_date, end_date, samples_per_day, seed)
        self.headers["Referer"] = "https://search.ltn.com.tw/"

    def fetch_search_page(self, keyword, page):
        encoded_kw = urllib.parse.quote(keyword)
        search_url = (
            f"https://search.ltn.com.tw/list?keyword={encoded_kw}"
            f"&start_time={self.start_date}&end_time={self.end_date}"
            f"&sort=date&page={page}"
        )
        print(f"[LTN] 掃描列表 [{keyword}] 第 {page} 頁...")
        res = requests.get(search_url, headers=self.headers, timeout=15)
        res.encoding = "utf-8"
        soup = BeautifulSoup(res.text, "html.parser")

        li_list = soup.select("ul.list li")
        if not li_list:
            return [], True  # 已無更多頁數，通知父類別停止

        items = []
        excluded_subdomains = ("ent.ltn.com.tw", "istyle.ltn.com.tw", "playing.ltn.com.tw", "auto.ltn.com.tw")

        for li in li_list:
            a_tag = li.select_one("a.tit")
            chan_tag = li.select_one("i.chan")
            time_tag = li.select_one("span.time")

            if a_tag and a_tag.get("href"):
                href = a_tag.get("href").strip()
                list_title = a_tag.text.strip()
                chan = chan_tag.text.strip() if chan_tag else "未知"
                pub_date = time_tag.text.strip() if time_tag else ""

                if (
                    "ltn.com.tw/news/" in href
                    and chan not in ["評論", "自由廣場", "社論"]
                    and "專訪" not in list_title
                    and not any(sub in href for sub in excluded_subdomains)
                ):
                    items.append({
                        "url": href,
                        "channel": chan,
                        "list_date": pub_date,
                        "search_kw": keyword
                    })
        return items, False

    def parse_article(self, url):
        try:
            res = requests.get(url, headers=self.headers, timeout=15)
            res.encoding = "utf-8"
            soup = BeautifulSoup(res.text, "html.parser")

            title_tag = soup.find("h1")
            title = title_tag.text.strip() if title_tag else ""

            content_div = soup.select_one("div.text") or soup.select_one("div.article_body")
            paragraphs = []
            if content_div:
                for p in content_div.find_all("p"):
                    if not p.get("class") and not p.find_parent("div", class_="appE1121"):
                        text = p.text.strip()
                        if (
                            text
                            and not text.startswith("〔記者")
                            and not text.startswith("不用抽")
                            and not text.startswith("相關新聞")
                        ):
                            paragraphs.append(text)

            return title, "\n".join(paragraphs)
        except Exception as e:
            print(f"   [LTN 錯誤] 解析失敗 {url}: {e}")
            return "", ""