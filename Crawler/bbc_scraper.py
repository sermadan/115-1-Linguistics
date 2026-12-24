import re
import time
import urllib.parse
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from bs4 import BeautifulSoup
from googlenewsdecoder import gnewsdecoder
from base_scraper import BaseNewsScraper


class BBCScraper(BaseNewsScraper):
    """BBC 中文網 (bbc.com/zhongwen) 專項檢索爬蟲"""

    EXCLUDE_KEYWORDS = ["圖輯", "視頻", "直播", "專訪"]

    def __init__(self, start_date, end_date, samples_per_day=10, seed=42, chunk_days=5, max_workers=6):
        super().__init__("BBC中文", start_date, end_date, samples_per_day, seed)
        self.headers["Referer"] = "https://www.bbc.com/zhongwen/trad"
        self.chunk_days = chunk_days
        self.max_workers = max_workers
        self._article_cache = {}

    def _generate_date_chunks(self):
        start = datetime.strptime(self.start_date, "%Y%m%d")
        end = datetime.strptime(self.end_date, "%Y%m%d")
        chunks = []
        curr = start
        while curr <= end:
            chunk_end = min(curr + timedelta(days=self.chunk_days - 1), end)
            after_str = curr.strftime("%Y-%m-%d")
            before_str = (chunk_end + timedelta(days=1)).strftime("%Y-%m-%d")
            chunks.append((after_str, before_str))
            curr = chunk_end + timedelta(days=1)
        return chunks

    def _is_valid_bbc_url(self, url):
        if not url or "bbc.com/zhongwen/" not in url:
            return False
        # 排除影音與非新聞文章頁
        if any(sub in url for sub in ("/media/", "/live/", "/podcasts/", "/topics/")):
            return False
        # BBC 中文網新版為 /articles/<id>，舊版為 /trad/<section>-<digits>
        is_new_article = "/articles/" in url
        is_old_article = bool(re.search(r"/(?:trad|simp)/[a-z-]+-\d+", url))
        return is_new_article or is_old_article

    def _decode_single_url(self, item_dict):
        gnews_url = item_dict["gnews_url"]
        if self._is_valid_bbc_url(gnews_url):
            item_dict["real_url"] = gnews_url
            return item_dict
        try:
            decoded = gnewsdecoder(gnews_url, interval=0.2)
            if isinstance(decoded, dict) and (decoded.get("status") or decoded.get("success")):
                item_dict["real_url"] = decoded["decoded_url"]
                return item_dict
        except Exception:
            pass
        item_dict["real_url"] = ""
        return item_dict

    def _extract_title_and_text(self, soup):
        # 1. 標題：優先取 h1，保底從 <title> 去掉「 - BBC News 中文」
        title = ""
        h1_tag = soup.find("h1")
        if h1_tag and h1_tag.get_text(strip=True):
            title = h1_tag.get_text(strip=True)
        elif soup.title:
            raw_t = soup.title.get_text(strip=True)
            title = re.split(r"\s*[-_－—]\s*BBC", raw_t)[0].strip()

        # 2. 內文：BBC 新版使用 main 內的 data-component="text-block" 或 <p>
        main_body = soup.find("main") or soup.find("article") or soup
        paragraphs = []

        text_blocks = main_body.select('div[data-component="text-block"] p')
        p_elements = text_blocks if text_blocks else main_body.find_all("p")

        for p in p_elements:
            if p.find_parent(attrs={"data-component": re.compile(r"image|caption|links|related|promo", re.I)}):
                continue
            text = p.get_text(strip=True)
            if (
                len(text) >= 10
                and "圖像來源，" not in text
                and "圖像加註文字，" not in text
                and "BBC對外部網站的內容不負責任" not in text
            ):
                paragraphs.append(text)

        return title, "\n".join(paragraphs)

    def _fetch_and_validate_article(self, real_url):
        if real_url in self._article_cache:
            title, full_text = self._article_cache[real_url]
            return bool(title and full_text)

        try:
            res = requests.get(real_url, headers=self.headers, timeout=(4, 6))
            if res.status_code != 200:
                return False
            res.encoding = "utf-8"
            soup = BeautifulSoup(res.text, "html.parser")

            title, full_text = self._extract_title_and_text(soup)
            if not title or any(ex in title for ex in self.EXCLUDE_KEYWORDS):
                return False

            if len(full_text) >= 60:
                self._article_cache[real_url] = (title, full_text)
                return True
        except Exception:
            pass
        return False

    def _fetch_rss_with_retry(self, rss_url, after_str, max_retries=3):
        for attempt in range(1, max_retries + 1):
            try:
                res = requests.get(rss_url, headers=self.headers, timeout=(5, 8))
                text = res.text.strip()
                if res.status_code == 200 and "<rss" in text[:300]:
                    return text
            except Exception:
                pass
            time.sleep(3.0 * attempt)
        return ""

    def fetch_search_page(self, keyword, page):
        if page > 1:
            return [], True

        chunks = self._generate_date_chunks()
        raw_candidates = []
        clean_kw = keyword.strip('"')
        exact_kw = f'"{clean_kw}"'

        print(f"[BBC中文 步驟 1/3] 分段檢索 {exact_kw}，共 {len(chunks)} 個時間區間...", flush=True)

        for idx, (after_str, before_str) in enumerate(chunks, 1):
            query = f'site:bbc.com/zhongwen {exact_kw} after:{after_str} before:{before_str}'
            encoded_q = urllib.parse.quote(query)
            rss_url = f"https://news.google.com/rss/search?q={encoded_q}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"

            xml_text = self._fetch_rss_with_retry(rss_url, after_str)
            if not xml_text:
                continue

            soup = BeautifulSoup(xml_text, "html.parser")
            for item in soup.find_all("item"):
                title_el = item.find("title")
                pubdate_el = item.find("pubdate")
                link_text = str(item.find("link").next_sibling).strip() if item.find("link") and item.find("link").next_sibling else ""
                if not title_el or not link_text or not pubdate_el:
                    continue

                raw_title = title_el.get_text(strip=True)
                if any(ex in raw_title for ex in self.EXCLUDE_KEYWORDS):
                    continue

                try:
                    dt = parsedate_to_datetime(pubdate_el.get_text(strip=True))
                    pub_date = dt.strftime("%Y/%m/%d")
                except Exception:
                    continue

                if self._is_date_in_range(pub_date):
                    raw_candidates.append({
                        "gnews_url": link_text,
                        "list_date": pub_date,
                        "search_kw": clean_kw
                    })

            print(f"   -> 區間 ({idx}/{len(chunks)}) {after_str}~{before_str}：累計候選 {len(raw_candidates)} 筆", flush=True)
            time.sleep(1.5)

        if not raw_candidates:
            return [], True

        print(f"[BBC中文 步驟 2/3] 啟動 {self.max_workers} 執行緒並發還原 {len(raw_candidates)} 筆真實網址...", flush=True)
        decoded_list = []
        seen_urls = set()

        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = [executor.submit(self._decode_single_url, item) for item in raw_candidates]
            for i, future in enumerate(as_completed(futures), 1):
                res_item = future.result()
                r_url = res_item.get("real_url", "")
                if self._is_valid_bbc_url(r_url) and (r_url not in seen_urls):
                    seen_urls.add(r_url)
                    decoded_list.append(res_item)
                if i % 30 == 0 or i == len(raw_candidates):
                    print(f"   -> 解碼進度：{i}/{len(raw_candidates)} (有效不重複網址：{len(decoded_list)} 筆)", flush=True)

        print(f"[BBC中文 步驟 3/3] 並發驗證內文完整性，共 {len(decoded_list)} 篇...", flush=True)
        valid_items = []

        def _validate_worker(item):
            r_url = item["real_url"]
            if self._fetch_and_validate_article(r_url):
                return {
                    "url": r_url,
                    "channel": "BBC中文",
                    "list_date": item["list_date"],
                    "search_kw": clean_kw
                }
            return None

        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = [executor.submit(_validate_worker, item) for item in decoded_list]
            for i, future in enumerate(as_completed(futures), 1):
                res_valid = future.result()
                if res_valid:
                    valid_items.append(res_valid)
                if i % 5 == 0 or i == len(decoded_list):
                    print(f"   -> 驗證進度：{i}/{len(decoded_list)} (確認有效可抽樣文章：{len(valid_items)} 篇)", flush=True)

        print(f"[BBC中文] 關鍵字 {exact_kw} 有效候選池建立完畢，共 {len(valid_items)} 篇！", flush=True)
        return valid_items, True

    def parse_article(self, url):
        if url in self._article_cache:
            return self._article_cache[url]
        try:
            res = requests.get(url, headers=self.headers, timeout=(4, 6))
            res.encoding = "utf-8"
            soup = BeautifulSoup(res.text, "html.parser")
            return self._extract_title_and_text(soup)
        except Exception:
            return "", ""