# 雙北親子新活動 RSS 🎈

自動彙整雙北最新親子活動、展覽與期間限定，產出一支 RSS 給 Inoreader 訂閱。
每天 06:00 / 12:00 / 18:00（台北時間）由 GitHub Actions 自動更新。

## 訂閱網址（部署後）

```
https://limzijiang.github.io/ntpc-kids-events/feed.xml
```

網頁版預覽：`https://limzijiang.github.io/ntpc-kids-events/`

## 資料來源

| 來源 | 內容 | 抓法 |
|---|---|---|
| **WeKenGo 台北「親子」本週末活動** | 每週更新的親子活動、工作坊、展覽、電影 | `?tag=親子&partial=1` 片段端點 |
| **新北市觀光旅遊網 活動行事曆** | 新北官方登錄的展覽／活動 | `/calendar/list` HTML |
| **國立臺灣科學教育館** | 特展（自動濾掉已結束）＋ 最新消息（只留活動類） | `list.aspx?a=25 / a=15` 的 `message-group` |

## 本機測試

```bash
pip install -r requirements.txt
python scraper.py          # 產生 docs/feed.xml 與 docs/index.html
```

## 部署（一次性設定）

1. 建 repo 並推上 GitHub。
2. GitHub → **Settings → Pages → Source** 選 **GitHub Actions**。
3. Actions 會依排程執行；也可到 Actions 頁按 **Run workflow** 手動觸發。
4. 部署好後把上面的 `feed.xml` 網址加進 Inoreader。

## 調整

- **改抓頻率**：編輯 `.github/workflows/build.yml` 的 `cron`。
- **加來源／改過濾**：編輯 `scraper.py`（各來源一個 `scrape_*` 函式）。
