import random
import re
from abc import ABC, abstractmethod
import pandas as pd


class BaseNewsScraper(ABC):
    """
    新聞爬蟲與習近平稱謂編碼基礎類別（定案版）：
    1. 遮罩內文中的書名號《》、政治思想專有名詞、理論學習口號
    2. 納入標準：標題包含實質人物指稱 OR 內文過濾後實質提及 >= 2 次
    3. 統計首稱（第 1 個）、全篇（第 1~n 個）、後續（第 2~n 個）的稱謂結構
    """

    '''
    SCMP其實是NANDU
    '''

    BOOK_TITLE_PATTERN = re.compile(r"《[^》\n]{1,60}》")

    QUOTED_CONCEPT_PATTERN = re.compile(
        r"[“「][^”」\n]{0,15}(?:习近平|習近平)[^”」\n]{0,25}?(?:思想|理论|理論|精神|路线|路線|著作|文选|文選|论述|論述|讲话|講話)[”」]"
    )

    XI_IDEOLOGY_PATTERN = re.compile(
        r"(?:深入)?(?:学习|學習|领会|領會|贯彻|貫徹|落实|落實|践行|踐行|宣传|宣傳){1,4}"
        r"[^，。；：\n]{0,15}(?:习近平|習近平)[^，。；：\n]{0,35}?(?:精神|思想|论述|論述|指示|批示|部署|要求)"
        r"|"
        r"(?:习近平|習近平)[^\s，。；：「」『』（）\(\)]{0,18}思想"
        r"(?:研究中心|研究院|学习纲要|學習綱要|教程|读本|讀本)?"
        r"|"
        r"(?:中共中央)?(?:总书记|總書記|主席)?(?:习近平|習近平)(?:总书记|總書記|主席)?"
        r"(?:关于|在)[^，。；：\n]{1,35}的(?:重要)?(?:论述|論述|指示|批示|讲话|講話|回信|贺信|賀信)(?:精神)?"
    )

    XI_MENTION_CODER = re.compile(
        r"(?P<prefix>(?:[^\s，。；：「」『』（）\(\)、]*?(?:書記|书记|主席)[、，\s]*)+)(?:習近平|习近平)"
        r"|(?P<suffix>(?:習近平|习近平)(?:總書記|总书记|書記|书记|主席)|(?<![\u4e00-\u9fff])[習习]主席)"
        r"|(?P<bare>(?:習近平|习近平))"
    )

    def __init__(self, media_name, start_date, end_date, samples_per_day=10, seed=42):
        self.media_name = media_name
        self.start_date = start_date
        self.end_date = end_date
        self.samples_per_day = samples_per_day
        self.seed = seed
        self.headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            )
        }

    def _is_date_in_range(self, date_str):
        clean_d = date_str.replace("/", "").replace("-", "")
        return self.start_date <= clean_d <= self.end_date

    @classmethod
    def mask_non_person_mentions(cls, text: str) -> str:
        if not text:
            return ""
        cleaned = cls.BOOK_TITLE_PATTERN.sub("[書名遮罩]", text)
        cleaned = cls.QUOTED_CONCEPT_PATTERN.sub("[專有名詞遮罩]", cleaned)
        cleaned = cls.XI_IDEOLOGY_PATTERN.sub("[思想術語遮罩]", cleaned)
        return cleaned

    @classmethod
    def is_valid_leader_headline(cls, title: str) -> bool:
        if not title:
            return False
        masked_title = cls.mask_non_person_mentions(title)
        return bool(cls.XI_MENTION_CODER.search(masked_title))

    @classmethod
    def is_substantive_article(cls, title: str, full_text: str) -> bool:
        """判斷是否為實質領導人報導：標題有實質提及 OR 內文過濾後實質提及 >= 2 次"""
        if not title or not full_text or len(full_text) < 60:
            return False
        has_headline = cls.is_valid_leader_headline(title)
        masked_text = cls.mask_non_person_mentions(full_text)
        matches = list(cls.XI_MENTION_CODER.finditer(masked_text))
        if not matches:
            return False
        return has_headline or len(matches) >= 2

    @classmethod
    def analyze_xi_mentions(cls, title: str, full_text: str):
        if not cls.is_substantive_article(title, full_text):
            return None

        # 修正：若內文第一行與標題相同（或高度重複），先剝離第一行，避免標題誤佔「第1個_排列方式」
        lines = [line.strip() for line in full_text.splitlines() if line.strip()]
        if lines and title:
            clean_title = title.split("-")[0].strip()  # 去除南方+等網站標題後綴
            if lines[0] == title or lines[0] == clean_title or (len(lines[0]) >= 6 and lines[0] in title):
                lines = lines[1:]
        body_text = "\n".join(lines)

        masked_text = cls.mask_non_person_mentions(body_text)
        matches = list(cls.XI_MENTION_CODER.finditer(masked_text))
        if not matches:
            return None

        seq_labels = []
        for m in matches:
            if m.group("prefix"):
                seq_labels.append("1_職稱在前")
            elif m.group("suffix"):
                seq_labels.append("2_職稱在後")
            else:
                seq_labels.append("3_僅用姓名")

        first_label = seq_labels[0]
        sub_labels = seq_labels[1:]

        c1_all = seq_labels.count("1_職稱在前")
        c2_all = seq_labels.count("2_職稱在後")
        c3_all = seq_labels.count("3_僅用姓名")
        tot_all = len(seq_labels)
        ratio_all = round((c1_all + c2_all) / tot_all * 100, 2) if tot_all > 0 else 0.0

        c1_sub = sub_labels.count("1_職稱在前")
        c2_sub = sub_labels.count("2_職稱在後")
        c3_sub = sub_labels.count("3_僅用姓名")
        tot_sub = len(sub_labels)
        ratio_sub = round((c1_sub + c2_sub) / tot_sub * 100, 2) if tot_sub > 0 else 0.0

        return {
            "第1個_排列方式": first_label,
            "第1~n個_職稱在前": c1_all,
            "第1~n個_職稱在後": c2_all,
            "第1~n個_僅用姓名": c3_all,
            "第1~n個_總次數": tot_all,
            "第1~n個_職稱比例(%)": ratio_all,
            "第2~n個_職稱在前": c1_sub,
            "第2~n個_職稱在後": c2_sub,
            "第2~n個_僅用姓名": c3_sub,
            "第2~n個_總次數": tot_sub,
            "第2~n個_職稱比例(%)": ratio_sub,
        }

    @abstractmethod
    def fetch_search_page(self, keyword, page):
        pass

    @abstractmethod
    def parse_article(self, url):
        pass

    def run(self, keywords, target_group="習近平", output_csv="output.csv"):
        print(f"\n================ [{self.media_name}] 階段一：建立每日 URL 清單 ================", flush=True)
        pool_by_date = {}
        seen_urls = set()

        for kw in keywords:
            page = 1
            while True:
                items, is_done = self.fetch_search_page(kw, page)
                for it in items:
                    u = it["url"]
                    d = it["list_date"]
                    if u not in seen_urls:
                        seen_urls.add(u)
                        pool_by_date.setdefault(d, []).append(it)
                if is_done or not items:
                    break
                page += 1

        total_urls = sum(len(v) for v in pool_by_date.values())
        print(f"[{self.media_name}] URL 池建立完成：共 {len(pool_by_date)} 天，合計 {total_urls} 個不重複網址。", flush=True)

        if total_urls == 0:
            return pd.DataFrame()

        rng = random.Random(self.seed)
        sampled_items = []
        for d in sorted(pool_by_date.keys()):
            day_list = pool_by_date[d]
            k = min(len(day_list), self.samples_per_day)
            sampled_items.extend(rng.sample(day_list, k))

        print(f"\n================ [{self.media_name}] 階段二：隨機抽中 {len(sampled_items)} 篇進行 Visit ================", flush=True)
        rows = []

        for idx, item in enumerate(sampled_items, 1):
            url = item["url"]
            pub_date = item["list_date"]
            channel = item.get("channel", "綜合")
            print(f"[{idx}/{len(sampled_items)}] {pub_date} ({channel}) -> Visit: {url}", flush=True)

            title, full_text = self.parse_article(url)
            if not title or not full_text:
                print("   -> [略過] 內文為空", flush=True)
                continue

            stats = self.analyze_xi_mentions(title, full_text)
            if not stats:
                print("   -> [略過] 非實質報導（戴帽子或思想口號文）", flush=True)
                continue

            print(
                f"   -> 成功編碼！首稱:{stats['第1個_排列方式']} | 全篇比例:{stats['第1~n個_職稱比例(%)']}%",
                flush=True
            )

            row_data = {
                "媒體": self.media_name,
                "目標人物": target_group,
                "發布日期": pub_date,
                "頻道": channel,
                "標題": title,
                "網址": url,
                **stats,
                "內文": full_text,
            }
            rows.append(row_data)

        df = pd.DataFrame(rows)
        if not df.empty:
            df.to_csv(output_csv, index=False, encoding="utf-8-sig")
            print(f"\n[{self.media_name}] 全部完成！共成功編碼 {len(df)} 篇，已儲存至：{output_csv}", flush=True)
        else:
            print(f"\n[{self.media_name}] 無有效編碼資料可儲存。", flush=True)
        return df