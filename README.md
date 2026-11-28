# tg-ai-chater

Telegram AI 對話機器人，可透過訊息安裝 MCP server、安裝 Skill，並讓機器人讀自己的原碼產生補丁（需核准人按鈕確認）。

## 功能

| 能力 | 說明 |
| --- | --- |
| 對話 | 私聊直接回覆；群組只在 @機器人 或回覆機器人訊息時回覆，支援多輪 function calling |
| 群組印象 | 群裡沒 @ 的訊息只累積不回覆，累積到門檻才產生側寫；下次對話注入「群氛圍 + 本群個人 + 跨群個人 + 最近原文」四段記憶 |
| 人格 | 內建「大肥魚」人格（DeepSeek 鯨魚娘，網友共創 OC：打工幹飯、把 token 當飯吃）：回覆靈活生動、語氣跟著使用者走、不套模板；定義在 `src/tgbot/core/persona.py` |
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
cp .env.example .env   # 填入 TG_BOT_TOKEN、ADMIN_IDS、PATCH_APPROVER_IDS、LLM_API_KEY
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
- 印象分三層：本群個人側寫、跨群全局側寫（由各群側寫規則合併，不另外呼叫 LLM）、本群氛圍摘要
- 側寫採游標水位制，未累積到門檻完全不呼叫 LLM；摘要失敗不推進游標，下次可重試
- 指令（`/mcp`、`/skill`、`/patch`、`/ctx`）在群組不需 @

## 權限模型

- 對話：公開，任何人可用
- 管理指令（`/mcp`、`/skill`、`/patch`、`/ctx`）：僅 `ADMIN_IDS`
- 補丁核准按鈕：僅 `PATCH_APPROVER_IDS`，與 admin 獨立；名單為空則任何補丁都無法核准（fail-closed）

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
