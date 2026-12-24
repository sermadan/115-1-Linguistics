import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from bs4 import BeautifulSoup
from googlenewsdecoder import gnewsdecoder
from base_scraper import BaseNewsScraper


class CNAScraper(BaseNewsScraper):
    """中央社 (CNA) 分段時間檢索 + 驗證後抽樣模組（修正首段電頭剝離問題）"""

    EXCLUDE_KEYWORDS = ["專訪", "早安世界"]

    # 只移除開頭括號內的電頭（不刪後面的正文第一段）
    CNA_DATELINE_PATTERN = re.compile(r"^（中央社[^）]{1,45}?(?:電|報導)）\s*")

    def __init__(self, start_date, end_date, samples_per_day=3, seed=42, chunk_days=5, max_workers=6):
        super().__init__("中央社", start_date, end_date, samples_per_day, seed)
        self.headers["Referer"] = "https://www.cna.com.tw/"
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

    def _decode_single_url(self, item_dict):
        gnews_url = item_dict["gnews_url"]
        if "cna.com.tw/news/" in gnews_url:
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

    def _get_target_aliases(self, keyword):
        """根據搜尋關鍵字回傳目標人物在新聞內文中的所有可能稱呼"""
        if "賴" in keyword:
            return ["賴清德", "賴總統", "主席賴清德"]
        return [keyword]

    def _extract_title_and_text(self, soup):
        """統一解析中央社標題與內文，只剝離首段電頭括號，完整保留第一段正文"""
        title_tag = soup.select_one("div.centralContent h1") or soup.find("h1")
        title = title_tag.get_text(strip=True) if title_tag else ""

        content_div = soup.select_one("div.paragraph")
        paragraphs = []
        if content_div:
            for p in content_div.find_all("p"):
                if p.find_parent("div", class_="picBox"):
                    continue
                text = p.get_text(strip=True)
                if not text:
                    continue

                # 排除文末編輯／譯者／純圖片說明段落
                if (
                    text.startswith("（編輯：")
                    or text.startswith("（譯者：")
                    or text.startswith("（中央社檔案照片）")
                ):
                    continue

                # 核心修正：只移除開頭的「（中央社...電）」或「（中央社...報導）」，保留後面的第一段正文
                if text.startswith("（中央社"):
                    text = self.CNA_DATELINE_PATTERN.sub("", text).strip()
                    # 若整段只有電頭沒有正文（如純圖說），才跳過
                    if not text:
                        continue

                paragraphs.append(text)

        return title, "\n".join(paragraphs)

    def _fetch_and_validate_article(self, session, real_url, keyword):
        """下載並解析內文，確認非專訪/早安世界、內文非空且包含目標人物"""
        if real_url in self._article_cache:
            title, full_text = self._article_cache[real_url]
            return bool(title and full_text)

        try:
            res = session.get(real_url, headers=self.headers, timeout=12)
            if res.status_code != 200:
                return False
            res.encoding = "utf-8"
            soup = BeautifulSoup(res.text, "html.parser")

            title, full_text = self._extract_title_and_text(soup)
            if not title or any(ex in title for ex in self.EXCLUDE_KEYWORDS):
                return False

            aliases = self._get_target_aliases(keyword)
            if full_text and any(alias in full_text or alias in title for alias in aliases):
                self._article_cache[real_url] = (title, full_text)
                return True
        except Exception:
            pass
        return False

    def fetch_search_page(self, keyword, page):
        if page > 1:
            return [], True

        chunks = self._generate_date_chunks()
        raw_candidates = []

        clean_kw = keyword.strip('"')
        exact_kw = f'"{clean_kw}"'

        print(f"[CNA 步驟 1/3] 分段精確檢索 {exact_kw}，共 {len(chunks)} 個時間區間...", flush=True)

        for idx, (after_str, before_str) in enumerate(chunks, 1):
            query = f'site:cna.com.tw/news {exact_kw} after:{after_str} before:{before_str}'
            encoded_q = urllib.parse.quote(query)
            rss_url = f"https://news.google.com/rss/search?q={encoded_q}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"

            try:
                res = requests.get(rss_url, headers=self.headers, timeout=15)
                root = ET.fromstring(res.text)
            except Exception as e:
                print(f"   [警告] 區間 {after_str} RSS 失敗: {e}", flush=True)
                time.sleep(1.5)
                continue

            rss_items = root.findall(".//item")
            for item in rss_items:
                title_el = item.find("title")
                link_el = item.find("link")
                pubdate_el = item.find("pubDate")
                if title_el is None or link_el is None or pubdate_el is None:
                    continue

                raw_title = title_el.text.strip()
                if any(ex in raw_title for ex in self.EXCLUDE_KEYWORDS):
                    continue

                try:
                    dt = parsedate_to_datetime(pubdate_el.text.strip())
                    pub_date = dt.strftime("%Y/%m/%d")
                except Exception:
                    continue

                if self._is_date_in_range(pub_date):
                    raw_candidates.append({
                        "gnews_url": link_el.text.strip(),
                        "list_date": pub_date,
                        "search_kw": clean_kw
                    })

            print(f"   -> 區間 ({idx}/{len(chunks)}) {after_str}~{before_str}：累計候選 {len(raw_candidates)} 筆", flush=True)
            time.sleep(0.9)

        if not raw_candidates:
            return [], True

        print(f"[CNA 步驟 2/3] 啟動 {self.max_workers} 執行緒並發還原 {len(raw_candidates)} 筆真實網址...", flush=True)
        decoded_list = []
        seen_urls = set()

        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = [executor.submit(self._decode_single_url, item) for item in raw_candidates]
            for i, future in enumerate(as_completed(futures), 1):
                res_item = future.result()
                r_url = res_item.get("real_url", "")
                if r_url and ("cna.com.tw/news/" in r_url) and (r_url not in seen_urls):
                    seen_urls.add(r_url)
                    decoded_list.append(res_item)
                if i % 30 == 0 or i == len(raw_candidates):
                    print(f"   -> 解碼進度：{i}/{len(raw_candidates)} (成功還原不重複網址：{len(decoded_list)} 筆)", flush=True)

        print(f"[CNA 步驟 3/3] 正在驗證內文完整性，共 {len(decoded_list)} 篇...", flush=True)
        valid_items = []
        session = requests.Session()

        for i, item in enumerate(decoded_list, 1):
            r_url = item["real_url"]
            if self._fetch_and_validate_article(session, r_url, clean_kw):
                channel = "其他"
                if "/aipl/" in r_url:
                    channel = "政治"
                elif "/acn/" in r_url:
                    channel = "兩岸"
                elif "/aopl/" in r_url:
                    channel = "國際"
                elif "/aie/" in r_url:
                    channel = "產經"

                valid_items.append({
                    "url": r_url,
                    "channel": channel,
                    "list_date": item["list_date"],
                    "search_kw": clean_kw
                })

            if i % 20 == 0 or i == len(decoded_list):
                print(f"   -> 驗證進度：{i}/{len(decoded_list)} (確認有效可抽樣文章：{len(valid_items)} 篇)", flush=True)
            time.sleep(0.35)

        print(f"[CNA] 關鍵字 {exact_kw} 有效候選池建立完畢，共 {len(valid_items)} 篇將進入每日隨機抽樣！", flush=True)
        return valid_items, True

    def parse_article(self, url):
        if url in self._article_cache:
            return self._article_cache[url]

        try:
            res = requests.get(url, headers=self.headers, timeout=15)
            res.encoding = "utf-8"
            soup = BeautifulSoup(res.text, "html.parser")
            return self._extract_title_and_text(soup)
        except Exception:
            return "", ""