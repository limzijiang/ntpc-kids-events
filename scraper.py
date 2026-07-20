#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
雙北親子活動 RSS 爬蟲
抓三個來源合併成一支 feed.xml：
  1. WeKenGo 台北「親子」本週末活動  (?tag=親子&partial=1 片段端點)
  2. 新北市觀光旅遊網 活動行事曆
  3. 國立臺灣科學教育館 特展 + 最新消息
輸出：docs/feed.xml (RSS 2.0) 與 docs/index.html
"""

import re
import sys
import html as _html
import datetime as dt
from email.utils import format_datetime
from xml.sax.saxutils import escape

import requests
from bs4 import BeautifulSoup

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36")
HEADERS = {"User-Agent": UA, "Accept-Language": "zh-TW,zh;q=0.9"}
TIMEOUT = 25
TZ = dt.timezone(dt.timedelta(hours=8))  # Asia/Taipei


def get(url, **kw):
    r = requests.get(url, headers=HEADERS, timeout=TIMEOUT, **kw)
    r.raise_for_status()
    r.encoding = r.apparent_encoding or "utf-8"
    return r.text


def soup(url, **kw):
    return BeautifulSoup(get(url, **kw), "html.parser")


# ---------------------------------------------------------------- items
class Item:
    __slots__ = ("title", "link", "desc", "date", "source", "guid")

    def __init__(self, title, link, desc, date, source):
        self.title = title.strip()
        self.link = link
        self.desc = (desc or "").strip()
        self.date = date            # dt.datetime (aware) or None
        self.source = source
        self.guid = link

    def key(self):
        return self.link


# ---------------------------------------------------------------- 1) WeKenGo
def scrape_wekengo():
    """台北『親子』本週末/近期活動。片段端點含日期、場館、分類。"""
    out = []
    url = "https://wekengo.tw/city/taipei/weekend?tag=%E8%A6%AA%E5%AD%90&partial=1"
    try:
        s = BeautifulSoup(get(url), "html.parser")
    except Exception as e:
        print(f"[wekengo] FAIL {e}", file=sys.stderr)
        return out

    seen = set()
    for a in s.select('a[href*="/event/"]'):
        href = a.get("href", "")
        if not href or href in seen:
            continue
        seen.add(href)
        link = href if href.startswith("http") else "https://wekengo.tw" + href

        # 卡片文字用分隔符拆解，例如：
        # 台北 · 今天 拾光手作坊... 2026/7/20 (一) 三民書局 工作坊 文化 親子
        parts = [p.strip() for p in a.get_text("\n", strip=True).split("\n") if p.strip()]
        parts = [p for p in parts if p not in ("·",)]
        date = None
        title = None
        venue = None
        tags = []
        for p in parts:
            m = re.search(r"(\d{4})/(\d{1,2})/(\d{1,2})", p)
            if m and date is None:
                y, mo, d = map(int, m.groups())
                try:
                    date = dt.datetime(y, mo, d, tzinfo=TZ)
                except ValueError:
                    pass
        # 標題：日期出現前、且非城市/相對詞的最長段落
        skip = {"台北", "新北", "免費", "今天", "明天", "本週末", "熱門"}
        cand = []
        for p in parts:
            if re.search(r"\d{4}/\d{1,2}/\d{1,2}", p):
                break
            if p in skip or p.startswith("·"):
                continue
            cand.append(p)
        if cand:
            title = max(cand, key=len)
        if not title:
            # 後備：整段最長者
            title = max(parts, key=len) if parts else "(無標題)"

        # 場館 = 日期之後第一個非分類詞
        catset = {"親子", "文化", "電影", "工作坊", "音樂", "戲劇", "市集",
                  "展覽", "講座", "導覽", "免費", "運動", "舞蹈"}
        after = False
        for p in parts:
            if re.search(r"\d{4}/\d{1,2}/\d{1,2}", p):
                after = True
                continue
            if after and p not in catset and not venue:
                venue = p
            if after and p in catset:
                tags.append(p)

        desc = " ｜ ".join(x for x in [venue, "／".join(tags)] if x)
        out.append(Item(f"【親子活動】{title}", link, desc, date, "WeKenGo 台北親子"))
    print(f"[wekengo] {len(out)} items", file=sys.stderr)
    return out


# ---------------------------------------------------------------- 2) 新北行事曆
def scrape_ntpc_travel():
    out = []
    year = dt.datetime.now(TZ).year
    base = "https://newtaipei.travel"
    try:
        s = soup(f"{base}/zh-tw/calendar/list?year={year}")
    except Exception as e:
        print(f"[ntpc] FAIL {e}", file=sys.stderr)
        return out

    seen = set()
    for a in s.select('a[href*="/calendar/detail/"]'):
        href = a.get("href", "")
        title = a.get_text(strip=True)
        if not href or not title or title in ("活動行事曆",):
            continue
        link = href if href.startswith("http") else base + href
        if link in seen:
            continue
        seen.add(link)
        date, desc = None, ""
        try:
            ds = soup(link)
            txt = ds.get_text(" ", strip=True)
            m = re.search(r"(\d{4})[./-](\d{1,2})[./-](\d{1,2})", txt)
            if m:
                y, mo, d = map(int, m.groups())
                try:
                    date = dt.datetime(y, mo, d, tzinfo=TZ)
                except ValueError:
                    pass
            md = ds.select_one("meta[name=description]")
            if md and md.get("content"):
                desc = md["content"][:200]
        except Exception as e:
            print(f"[ntpc] detail fail {link}: {e}", file=sys.stderr)
        out.append(Item(f"【新北活動】{title}", link, desc, date, "新北市觀光旅遊網"))
    print(f"[ntpc] {len(out)} items", file=sys.stderr)
    return out


# ---------------------------------------------------------------- 3) 科教館
def _roc_or_ce(y):
    """民國年轉西元；>1911 視為已是西元。"""
    return y + 1911 if y < 1911 else y


def _all_dates(text):
    """抓文中所有日期（支援 115年7月11日 / 2026.07.11 / 2026/7/11）。回傳 date list。"""
    ds = []
    for y, mo, d in re.findall(r"(\d{3,4})[年./\-](\d{1,2})[月./\-](\d{1,2})", text):
        try:
            ds.append(dt.date(_roc_or_ce(int(y)), int(mo), int(d)))
        except ValueError:
            pass
    return ds


def _clean_ntsec_title(t):
    # 去掉重複（標題常出現兩次）
    half = len(t) // 2
    if t[:half].strip() and t[:half].strip() == t[half:].strip():
        t = t[:half].strip()
    # 在場地/展期關鍵詞前截斷
    t = re.split(r"(?:\s+\d+F|展期|特展廳|特展區|展區|主展區|購票處|　| 3F| 4F| 7F)", t)[0]
    return t.strip(" ，,-。").strip()[:60]


def scrape_ntsec():
    out = []
    base = "https://www.ntsec.gov.tw"
    pages = [("25", "特展"), ("15", "最新消息")]
    today = dt.datetime.now(TZ).date()
    seen = set()
    for a_id, label in pages:
        try:
            s = soup(f"{base}/article/list.aspx?a={a_id}")
        except Exception as e:
            print(f"[ntsec] FAIL a={a_id} {e}", file=sys.stderr)
            continue
        for mg in s.select("div.message-group"):
            for a in mg.select('a[href*="detail.aspx"]'):
                href = a.get("href", "")
                if not href:
                    continue
                link = href if href.startswith("http") else base + "/article/" + href.lstrip("/")
                if link in seen:
                    continue
                seen.add(link)
                text = a.get_text(" ", strip=True)
                if not text:
                    continue
                date = None
                m = re.match(r"\s*(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})", text)
                if m:
                    y, mo, d = map(int, m.groups())
                    try:
                        date = dt.datetime(y, mo, d, tzinfo=TZ)
                    except ValueError:
                        pass
                    title = text[m.end():].strip(" -　") or text
                else:
                    title = text
                # 展期已結束 → 跳過（特展類才判斷）
                if label == "特展":
                    ends = _all_dates(text)
                    if ends and max(ends) < today:
                        continue
                # 最新消息只留活動/展覽類，濾掉志工名單、初審、人事等行政公告
                if label == "最新消息":
                    if not re.search(r"(活動|展覽|展|營|課程|DIY|影展|體驗|報名|親子|兒童|科學節|節目|開放)", title):
                        continue
                    if re.search(r"(名單|初審|面試|人員|徵才|遴選|得獎|決選|評審)", title):
                        continue
                title = _clean_ntsec_title(title)
                out.append(Item(f"【科教館·{label}】{title}", link, text[:200], date, "科教館"))
    print(f"[ntsec] {len(out)} items", file=sys.stderr)
    return out


# ---------------------------------------------------------------- RSS 輸出
def build_rss(items):
    now = dt.datetime.now(TZ)
    # 排序：有日期在前、日期新到舊；無日期殿後
    items.sort(key=lambda i: (i.date is None, -(i.date.timestamp() if i.date else 0)))
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0"><channel>',
        "<title>雙北親子新活動（WeKenGo親子·新北行事曆·科教館）</title>",
        "<link>https://limzijiang.github.io/ntpc-kids-events/</link>",
        "<description>自動彙整雙北最新親子活動、展覽與期間限定，每日更新。</description>",
        "<language>zh-TW</language>",
        f"<lastBuildDate>{format_datetime(now)}</lastBuildDate>",
    ]
    for it in items:
        pub = format_datetime(it.date) if it.date else format_datetime(now)
        desc = it.desc
        if it.source:
            desc = (desc + f"（來源：{it.source}）").strip()
        lines += [
            "<item>",
            f"<title>{escape(it.title)}</title>",
            f"<link>{escape(it.link)}</link>",
            f"<guid isPermaLink=\"true\">{escape(it.guid)}</guid>",
            f"<pubDate>{pub}</pubDate>",
            f"<description>{escape(desc)}</description>",
            f"<category>{escape(it.source)}</category>",
            "</item>",
        ]
    lines.append("</channel></rss>")
    return "\n".join(lines)


def build_index(items):
    rows = []
    for it in items:
        d = it.date.strftime("%Y-%m-%d") if it.date else "—"
        rows.append(
            f'<tr><td>{escape(d)}</td>'
            f'<td><a href="{escape(it.link)}" target="_blank" rel="noopener">{escape(it.title)}</a></td>'
            f'<td>{escape(it.source)}</td></tr>'
        )
    now = dt.datetime.now(TZ).strftime("%Y-%m-%d %H:%M")
    return f"""<!doctype html><html lang="zh-TW"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>雙北親子新活動</title>
<style>body{{font-family:system-ui,'PingFang TC',sans-serif;max-width:820px;margin:2rem auto;padding:0 1rem;line-height:1.6}}
h1{{font-size:1.4rem}} table{{border-collapse:collapse;width:100%}} td{{border-bottom:1px solid #eee;padding:.5rem;vertical-align:top;font-size:.95rem}}
td:first-child{{white-space:nowrap;color:#666}} a{{color:#0645ad;text-decoration:none}} .sub{{color:#888;font-size:.85rem}}</style>
</head><body>
<h1>雙北親子新活動 🎈</h1>
<p class="sub">自動彙整 WeKenGo 台北親子 · 新北市觀光旅遊網行事曆 · 科教館特展／最新消息。更新於 {now}（台北時間）。
訂閱：<a href="feed.xml">feed.xml</a></p>
<table><tbody>{''.join(rows)}</tbody></table>
</body></html>"""


def main():
    items = []
    for fn in (scrape_wekengo, scrape_ntpc_travel, scrape_ntsec):
        try:
            items += fn()
        except Exception as e:
            print(f"[main] {fn.__name__} crashed: {e}", file=sys.stderr)
    # 去重
    uniq = {}
    for it in items:
        uniq.setdefault(it.key(), it)
    items = list(uniq.values())

    import os
    os.makedirs("docs", exist_ok=True)
    with open("docs/feed.xml", "w", encoding="utf-8") as f:
        f.write(build_rss(items))
    with open("docs/index.html", "w", encoding="utf-8") as f:
        f.write(build_index(items))
    print(f"[main] wrote {len(items)} items to docs/feed.xml", file=sys.stderr)


if __name__ == "__main__":
    main()
