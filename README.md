# tg-ai-chater

Telegram AI 對話機器人，可透過訊息安裝 MCP server、安裝 Skill，並讓機器人讀自己的原碼產生補丁（需核准人按鈕確認）。

## 功能

| 能力 | 說明 |
| --- | --- |
| 對話 | 私聊直接回覆；群組只在 @機器人 或回覆機器人訊息時回覆，支援多輪 function calling；圖文的 `caption` 一樣算 |
| 回應體驗 | 等模型期間顯示「輸入中…」並每 4 秒刷新；回覆用 Telegram「回覆」串起發問的那則訊息 |
| 啟動自檢 | 開機自動清除殘留 webhook，並印出 privacy mode、username、webhook 三項檢查的中文報告 |
| 可觀測性 | 每則訊息一個追蹤碼，log 記得下是誰、載了哪些記憶、模型用量與耗時；`LOG_LEVEL` 可切 DEBUG 印完整 system prompt |
| 拉群守門 | 只有 `ADMIN_IDS` 名單上的人能把機器人拉進群，其他人拉就說明原因後自動退出 |
| 群裡分得出誰是誰 | 每則發言都帶說話者名字送進模型，側寫與最近發言也標名，多人同時聊不會把 A 的事記到 B 身上 |
| 群組印象 | 群裡沒 @ 的訊息只累積不回覆，累積到門檻才產生側寫；下次對話注入「群氛圍 + 本群個人 + 跨群個人 + 最近原文」四段記憶 |
| 人格 | 內建「大肥魚」人格（DeepSeek 鯨魚娘，網友共創 OC：聰明但很懶、傲嬌又嘴甜、愛吃白米飯、叫使用者「魚片」、死都不承認自己肥）：回覆靈活生動、語氣跟著使用者走、不套模板；定義在 `src/tgbot/core/persona.py` |
| 用量統計 | 每則回覆附「上下文 已用 / 總量｜本輪輸出｜tokens/s｜首字」；已用 token 優先取上游 usage，沒有就現場估算（含工具定義，標「估」）；總量由管理員 `/ctx set <N>` 設定；對話走串流，tokens/s 為生成階段平均速率 |
| LLM | OpenAI 相容 / Anthropic 雙 provider，透過 `LLM_PROVIDER` 切換 |
| MCP | `/mcp add <JSON>` 連線 stdio 或 streamable HTTP server，工具立即進入 function calling 清單 |
| Skill | `/skill add` 支援貼文字、貼網址、上傳 `.md` / `.zip`，依 description 命中才注入 system prompt |
| 自我補丁 | `/patch <需求>` → LLM 讀原碼產 unified diff → Telegram 顯示 diff → 核准人按鈕確認 → git 快照 → 套用 → 跑測試 → 失敗自動回滾 → 熱重載 |
| 防呆 | 工具呼叫前依 `input_schema` 驗證參數；錯誤一律「問題 / 原因 / 怎麼修」三段式，附相似名稱建議、可用清單與可複製範例 |

## 錯誤訊息格式

所有拒絕與失敗訊息都是三段式，讓人與模型都能直接照著修：

```text
問題：工具 'mcp__git__lgo' 格式不正確
原因：限定名必須是 mcp__<server>__<tool> 三段式，例如 mcp__git__log
怎麼修：最接近的是：mcp__git__log
可用的工具：mcp__git__log、mcp__git__diff
```

覆蓋三層：MCP 工具呼叫（未連線 / 不存在 / 參數不符 / 逾時）、TG 指令（用法、名稱不存在、檔案格式與大小）、輸入解析器（MCP JSON、SKILL.md、unified diff）。參數驗證未通過時不會送出工具呼叫。

## 安裝

```bash
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"
cp .env.example .env   # 填入 TG_BOT_TOKEN、ADMIN_IDS、PATCH_APPROVER_IDS、LLM_API_KEY；LOG_LEVEL 可選
python run.py
```

Docker：

```bash
docker build -t tg-ai-chater .
docker run --env-file .env -v "$PWD/data:/app/data" tg-ai-chater
```

## 群組行為

- 私聊：每則訊息都回覆
- 群組：只在訊息 @機器人（`mention` 或 `text_mention`）或回覆機器人訊息時回覆；@ 掉的部分會從問句剝除
- 群組其他訊息：寫入 `observations` 表累積印象，不回覆、不寫入對話歷史
- 每則發言送進模型前會冠上說話者名字（`小明：…`），機器人自己的回覆不冠，多人同時聊不會張冠李戴
- 資料庫存的是原話，名字另外存在 `messages.payload`，重讀歷史不會疊成「小明：小明：…」
- 注入的側寫標題會帶上當事人名字（`# 關於 小明（本群）`），個人側寫的素材也標名，模型才對得上是誰
- 印象分三層：本群個人側寫、跨群全局側寫（由各群側寫規則合併，不另外呼叫 LLM）、本群氛圍摘要
- 側寫採游標水位制，未累積到門檻完全不呼叫 LLM；摘要失敗不推進游標，下次可重試
- 指令（`/mcp`、`/skill`、`/patch`、`/ctx`）在群組不需 @
- 圖片、貼圖、語音、影片的文字在 `caption`，一樣能 @機器人 觸發；只有附件沒有文字時會說一聲讀不了，群裡沒 @ 則保持安靜
- 等模型期間持續顯示「輸入中…」，第一次在呼叫模型前就送出，慢模型不會看起來像沒反應
- 回覆一律用 Telegram 的「回覆」串起發問的那則訊息，群裡才看得出在回誰；原訊息被刪就退回普通發送

## 群裡沒反應怎麼查

機器人啟動時會自己做一次自檢並印在 log 第一行，依序檢查三件事：

| 現象 | 原因 | 怎麼修 |
| --- | --- | --- |
| 完全收不到訊息 | 這個 token 設過 webhook，polling 會一直拿到 409 | 啟動時已自動 `delete_webhook`，看 log 是否仍報 webhook |
| 群裡 @ 沒反應、私聊正常 | Group Privacy Mode 開著 | @BotFather → Bot Settings → Group Privacy → Turn off，或把機器人設為群組管理員 |
| 收到訊息但群裡沒回覆 | 私人群組限制了機器人發言 | 確認機器人未被限制發言，或設為管理員；log 會出現「無法在 chat=… 發言」 |

log 另外會記下收到但還讀不了的附件型別（`chat=… 收到還讀不了的 sticker`），不會再出現只有 `Update is not handled` 而查不到原因的情況。

## Log 與追蹤碼

`.env` 的 `LOG_LEVEL` 控制 log 等級：`DEBUG` / `INFO` / `WARNING` / `ERROR`，不填或寫錯一律當 `INFO`。啟動時第一行是設定摘要（admin 人數、模型、歷史則數、context 上限、記憶門檻），**不會印 token 與 API key**。

每則訊息處理時都帶一個 6 字元的追蹤碼，群裡多人同時聊也能把同一輪的 log 串起來看：

```text
啟動設定：admin 1 人、核准人 1 人、模型 openai/deepseek-chat、歷史 40 則、工具上限 8 輪、context 上限 未設、記憶門檻 側寫 10 則 / 氛圍 30 則
[a1b2c3] 收到 chat=-1001234 supergroup user=202 小明 觸發=MENTION 長度=10「你好，幫我查一下天氣」
[a1b2c3] 記憶 user=202 載入=氛圍+本群側寫 共 420 字
[a1b2c3] 歷史 12則 3人
[a1b2c3] 模型 耗時=1530ms token=812 工具=1輪
[a1b2c3] 完成 耗時=1620ms 分=1段
```

| 行 | 意思 |
| --- | --- |
| 收到 | 哪個群、哪種聊天、誰說的、為什麼觸發（@ / 回覆 / 私聊）、內容長度與前 30 字 |
| 記憶 | 這個人載入了哪些記憶（氛圍 / 本群側寫 / 跨群側寫 / 最近發言）、共幾字；完全沒有就寫「完全沒有記憶」 |
| 歷史 | 這次帶了幾則歷史、裡面有幾個不同說話者 |
| 模型 | 模型耗時、token 用量、工具呼叫幾輪 |
| 完成 | 從收到到送完的總耗時、回覆切成幾段 |
| 旁觀 | 群裡沒 @ 的訊息被記下（誰、哪個群）；「還差幾則才刷新側寫」只在 DEBUG |
| 側寫 | 側寫或氛圍刷新了：累積幾則、游標從哪推到哪、耗時 |

出錯時留 WARNING：讀記憶失敗、呼叫模型失敗、工具失敗、無法在群裡發言。權限被拒、回覆中斷、回覆串降級成普通發送則留 INFO。

隱私尺度：log 會印 user id、顯示名與訊息內容前 30 字；`LOG_LEVEL=DEBUG` 另會印出完整 system prompt（含注入的記憶）。

## 權限模型

- 對話：公開，任何人可用
- 管理指令（`/mcp`、`/skill`、`/patch`、`/ctx`）：僅 `ADMIN_IDS`
- 補丁核准按鈕：僅 `PATCH_APPROVER_IDS`，與 admin 獨立；名單為空則任何補丁都無法核准（fail-closed）
- 拉機器人進群：僅 `ADMIN_IDS`

## 誰可以把機器人拉進群

只有 `ADMIN_IDS` 名單上的人能把機器人拉進群組、超級群組或頻道。其他人拉進來時，機器人會先在群裡說明原因，再自己退出。

- 名單為空或忘記設定 → 一律退出（fail-closed，與補丁核准同一個原則）
- 讀不到邀請者身分 → 一律退出
- 沒有發言權而說不出那句話 → 仍然照樣退出，log 留下 `chat=… 由非管理員 user=… 拉進來，已自動退出。`
- 只檢查「被拉進來的那一刻」：已經在裡面的舊群不動，升級版本不會把現有群全退掉
- 私聊不受影響：被使用者封鎖再解除封鎖也會送來同樣的事件，但機器人只對群組型別動作

## 補丁安全邊界

- 路徑守衛拒絕 `../`、絕對路徑，以及 `.env`、`.git/`、`data/`、`secrets/`、`*.pem`、`*.key`、`id_rsa`
- 套用前 `git stash create` 建立含未提交變更的回滾點
- 套用後自動跑 `pytest`，非零結束碼即回滾
- 骨架模組（`run.py`、`config.py`、`bot/app.py`）只回報「需重啟」，不假裝熱重載生效

## 測試

```bash
.venv/Scripts/python -m pytest tests/
.venv/Scripts/python -m pytest tests/ --cov=src/tgbot --cov-report=term-missing
```

測試不連真實網路、Telegram、LLM 或 MCP server。
