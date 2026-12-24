import random
import re
import time
import urllib.parse
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
import requests
from bs4 import BeautifulSoup
from googlenewsdecoder import gnewsdecoder
from cn_scraper import BaseNewsScraper


class NanduScraper(BaseNewsScraper):
    """南方都市報 / 南方報業自家網域專項檢索爬蟲（排除外部轉載與央媒通稿）"""

    EXCLUDE_KEYWORDS = ["图集", "视频", "直播", "专题", "快讯", "N视频"]

    WIRE_SOURCE_PATTERN = re.compile(
        r"(?:来源|來源|稿源|轉自|转自)[：:\s]*(?:新华社|新華社|新华网|新華網|人民日报|人民日報|人民网|人民網|央视|央視)"
        r"|"
        r"(?:新华社|人民日报).{0,15}\d{1,2}日电"
    )

    def __init__(self, start_date, end_date, samples_per_day=10, seed=42, chunk_days=5):
        super().__init__("南方都市報", start_date, end_date, samples_per_day, seed)
        self.headers.update({
            "Referer": "https://www.southcn.com/",
            "Accept-Language": "zh-CN,zh;q=0.9",
        })
        self.chunk_days = chunk_days
        self._article_cache = {}
        self.session = requests.Session()
        self.session.headers.update(self.headers)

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

    def _is_valid_url(self, url):
        if not url or "news.google.com" in url:
            return False
        # 只保留南方報業自家網域，徹底排除外部轉載
        if not any(domain in url for domain in ("oeeee.com", "nfnews.com", "southcn.com")):
            return False
        if any(sub in url for sub in ("/video/", "/v/", "/live/", "/pic/", "/zhuanti/")):
            return False
        return True

    def _is_wire_copy(self, raw_page_text: str, full_text: str) -> bool:
        """判斷是否為轉載自新華社／人民日報／央視的通稿"""
        if self.WIRE_SOURCE_PATTERN.search(raw_page_text[:1500]) or self.WIRE_SOURCE_PATTERN.search(raw_page_text[-1500:]):
            return True
        if self.WIRE_SOURCE_PATTERN.search(full_text[:200]) or self.WIRE_SOURCE_PATTERN.search(full_text[-200:]):
            return True
        return False

    def _decode_single_url(self, item_dict):
        gnews_url = item_dict["gnews_url"]
        if self._is_valid_url(gnews_url):
            item_dict["real_url"] = gnews_url
            return item_dict
        try:
            decoded = gnewsdecoder(gnews_url, interval=random.uniform(0.8, 1.5))
            if isinstance(decoded, dict) and (decoded.get("status") or decoded.get("success")):
                item_dict["real_url"] = decoded["decoded_url"]
                return item_dict
        except Exception:
            pass
        item_dict["real_url"] = ""
        return item_dict

    def _extract_title_and_text(self, soup):
        title = ""
        for sel in [
            "h1.article-title",
            "div.article-header h1",
            "div.news_title h1",
            "div.content-title h1",
            "h1",
        ]:
            tag = soup.select_one(sel)
            if tag and tag.get_text(strip=True):
                title = tag.get_text(strip=True)
                break

        if not title and soup.title:
            raw_t = soup.title.get_text(strip=True)
            title = re.split(r"[-_－—]\s*(?:南方都市报|南都|南方网|南方\+|奥一网)", raw_t)[0].strip()

        content_div = (
            soup.select_one("div.article-content")
            or soup.select_one("div.content-article")
            or soup.select_one("div#article-content")
            or soup.select_one("div.doc-content")
            or soup.select_one("div#content")
            or soup.select_one("div.content")
            or soup.select_one("article")
        )

        paragraphs = []
        if content_div:
            for bad in content_div.select(".editor, .author, .pic, .footer, .share, script, style"):
                bad.decompose()

            for p in content_div.find_all("p"):
                text = p.get_text(strip=True)
                if (
                    text
                    and not text.startswith("采写：")
                    and not text.startswith("编辑：")
                    and not text.startswith("责任编辑：")
                    and not text.startswith("来源：")
                ):
                    if re.match(r"^南都讯\s*记者", text):
                        text = re.sub(r"^南都讯\s*记者[^。\n]{0,20}\s*", "", text)
                    if text:
                        paragraphs.append(text)

        return title, "\n".join(paragraphs)

    def _fetch_and_validate_article(self, real_url, max_retries=2):
        if real_url in self._article_cache:
            title, full_text = self._article_cache[real_url]
            return bool(title and full_text)

        for attempt in range(1, max_retries + 1):
            try:
                res = self.session.get(real_url, timeout=(5, 10))
                if res.status_code in (429, 403):
                    wait = 5.0 * attempt
                    print(f"      [限流退避] HTTP {res.status_code}，休息 {wait} 秒後重試...", flush=True)
                    time.sleep(wait)
                    continue
                if res.status_code != 200:
                    return False

                res.encoding = res.apparent_encoding or "utf-8"
                soup = BeautifulSoup(res.text, "html.parser")
                raw_page_text = soup.get_text(" ", strip=True)
                title, full_text = self._extract_title_and_text(soup)

                if not title or any(ex in title for ex in self.EXCLUDE_KEYWORDS):
                    return False

                # 核心排除：擋掉轉發新華社／人民日報／央視的通稿
                if self._is_wire_copy(raw_page_text, full_text):
                    print(f"      [排除通稿] 來源為新華社/人民日報/央視 -> {title[:20]}...", flush=True)
                    return False

                if self.is_substantive_article(title, full_text):
                    self._article_cache[real_url] = (title, full_text)
                    return True
                return False
            except Exception:
                time.sleep(2.0 * attempt)
        return False

    def _fetch_rss_with_retry(self, rss_url, max_retries=3):
        for attempt in range(1, max_retries + 1):
            try:
                res = self.session.get(rss_url, timeout=(5, 10))
                text = res.text.strip()
                if res.status_code == 200 and "<rss" in text[:300]:
                    return text
            except Exception:
                pass
            time.sleep(4.0 * attempt)
        return ""

    def _parse_channel_from_url(self, url):
        if "oeeee.com" in url:
            return "南都網"
        if "nfnews.com" in url:
            return "南方+"
        if "southcn.com" in url:
            return "南方網"
        return "南方報業"

    def fetch_search_page(self, keyword, page):
        if page > 1:
            return [], True

        chunks = self._generate_date_chunks()
        raw_candidates = []
        clean_kw = keyword.strip('"')
        exact_kw = f'"{clean_kw}"'

        print(f"[南方都市報 步驟 1/3] 只檢索南方報業自家網域：{exact_kw}，共 {len(chunks)} 個時間區間...", flush=True)

        for idx, (after_str, before_str) in enumerate(chunks, 1):
            query = f'(site:nfnews.com OR site:southcn.com OR site:oeeee.com) {exact_kw} after:{after_str} before:{before_str}'
            encoded_q = urllib.parse.quote(query)
            rss_url = f"https://news.google.com/rss/search?q={encoded_q}&hl=zh-CN&gl=CN&ceid=CN:zh-Hans"

            xml_text = self._fetch_rss_with_retry(rss_url)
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
            time.sleep(random.uniform(2.5, 4.0))

        if not raw_candidates:
            return [], True

        print(f"[南方都市報 步驟 2/3] 循序低速還原 {len(raw_candidates)} 筆真實網址...", flush=True)
        decoded_list = []
        seen_urls = set()

        for i, item in enumerate(raw_candidates, 1):
            res_item = self._decode_single_url(item)
            r_url = res_item.get("real_url", "")
            if self._is_valid_url(r_url) and (r_url not in seen_urls):
                seen_urls.add(r_url)
                decoded_list.append(res_item)
            if i % 10 == 0 or i == len(raw_candidates):
                print(f"   -> 解碼進度：{i}/{len(raw_candidates)} (有效不重複網址：{len(decoded_list)} 筆)", flush=True)

        print(f"[南方都市報 步驟 3/3] 循序低速驗證內文（每篇間隔 1.2~2.2 秒），共 {len(decoded_list)} 篇...", flush=True)
        valid_items = []

        for i, item in enumerate(decoded_list, 1):
            r_url = item["real_url"]
            if self._fetch_and_validate_article(r_url):
                valid_items.append({
                    "url": r_url,
                    "channel": self._parse_channel_from_url(r_url),
                    "list_date": item["list_date"],
                    "search_kw": clean_kw
                })
            if i % 5 == 0 or i == len(decoded_list):
                print(f"   -> 驗證進度：{i}/{len(decoded_list)} (確認有效可抽樣文章：{len(valid_items)} 篇)", flush=True)
            time.sleep(random.uniform(1.2, 2.2))

        print(f"[南方都市報] 關鍵字 {exact_kw} 有效候選池建立完畢，共 {len(valid_items)} 篇！", flush=True)
        return valid_items, True

    def parse_article(self, url):
        if url in self._article_cache:
            return self._article_cache[url]
        try:
            time.sleep(random.uniform(1.0, 2.0))
            res = self.session.get(url, timeout=(5, 10))
            res.encoding = res.apparent_encoding or "utf-8"
            soup = BeautifulSoup(res.text, "html.parser")
            return self._extract_title_and_text(soup)
        except Exception:
            return "", ""