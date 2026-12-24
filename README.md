# 善化今天吃什麼

台南善化市區的美食轉盤網頁，早餐、午餐、下午茶、晚餐、宵夜都能抽。網頁是 `index.html` 加上放字型的 `fonts/`，沒有建置步驟，直接開啟 `index.html` 就能用。搬動時兩個要放在一起。

## 店家資料

店家放在 `index.html` 最上方的 `STORES` 陣列，欄位說明寫在陣列前的註解。

| 店家 | 來源 | 日期 | 怎麼改 |
|---|---|---|---|
| 原有 28 間 | Google 地圖資料 | 2026/12/22 查詢 | 直接編輯 `STORES` |
| 新增店家（`BUILD` 標記之間） | 店家粉專、品牌官網、食記等公開資料 | 2026/12/23–24 查證 | 改 `data/` 後重新產生，不要手改 |

找店來源：財政部「全國營業(稅籍)登記資料集」、食藥署「食品業者登錄資料集」（政府資料開放授權條款）、[Overture Maps Foundation](https://overturemaps.org)（CDLA-Permissive-2.0）、[© OpenStreetMap contributors](https://www.openstreetmap.org/copyright)（ODbL）。

營業時間可能變動，臨時公休以 Google 地圖為準。有紅字提醒的店營業時間較舊，或不確定是否還在營業，出發前請先確認。

## 字型

`fonts/` 裡是只留目前店名與介面用字的子集，讓手機不必下載整套中文字型。

| 檔案 | 字型 | 用在 | 授權 |
|---|---|---|---|
| `round-700.woff2`、`round-900.woff2` | [昭源環方 Chiron GoRound TC](https://github.com/chiron-fonts/chiron-go-round-tc) | 標題、店名、按鈕 | SIL OFL 1.1（`OFL-ChironGoRoundTC.txt`） |
| `hand.woff2` | [芫荽 Iansui](https://github.com/ButTaiwan/iansui) | 紅筆手寫的日期、數字、提醒 | SIL OFL 1.1（`OFL-Iansui.txt`） |

新增的店名有子集沒收的字時，瀏覽器會自動改從 jsDelivr 下載那個字，不必馬上重做子集。

## 餐別規則

| 餐別 | 時段 | 條件 |
|---|---|---|
| 早餐 | 05:00–10:30 | 09:00（含）以前開門 |
| 午餐 | 11:00–14:00 | |
| 下午茶 | 14:00–17:00 | 店家的 `meals` 要有 `tea` |
| 晚餐 | 17:00–20:30 | |
| 宵夜 | 21:00–隔天 02:00 | 營業到 22:30（含）以後 |

每個餐別都要重疊 30 分鐘以上。店家有填 `meals` 時，只出現在列出的餐別。

網址加 `?t=2026-12-23T12:00` 可以模擬指定的台灣時間。回報表單網址填在 `index.html` 的 `REPORT_URL`，留空就不顯示按鈕。

## 更新店家（需要 Python 3 和 Node）

1. 找出新登記和已消失的餐飲店：

   ```
   python scripts/discover.py --refresh
   ```

   結果在 `reports/registry-diff.md`。登記資料只代表有沒有辦理登記，仍要查證是否營業。
2. 把確認過的店寫進 `data/manual.json`，格式寫在檔案開頭。
3. 重新產生並檢查：

   ```
   python scripts/build_stores.py
   python scripts/validate.py
   ```
