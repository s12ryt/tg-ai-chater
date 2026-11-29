# 需求確認與 TDD 驗收標準

> 本文件為本專案唯一驗收依據。所有實作必須可追溯到此處的驗收條件。
> 建立日期：2026-11-28

## 原始需求

> 「做一個以 tg 機器人為基礎的 ai 對話機器人，可以透過發消息讓他安裝 mcp、skill，或是給自己做補丁」

---

## 一、已確認決策（Q&A 結果）

| # | 問題 | 使用者選擇 |
|---|------|-----------|
| 1 | 核心技術棧 | **Python 3.11 + aiogram 3** |
| 2 | LLM 供應商 | **雙 provider 抽象層**（OpenAI 相容 + Anthropic） |
| 3 | 資料存儲 | **SQLite** |
| 4 | MCP 整合深度 | **真實 MCP Client，動態掛載工具**（stdio + SSE/HTTP） |
| 5 | 自我補丁安全模型 | **Git 快照 + 自動測試 + 人工確認**；且「人工確認只能由特定 id 的 user 確認」 |
| 6 | 權限控制 | **對話公開 + 管理鎖定** |
| 7 | Skill 格式與來源 | **SKILL.md 格式，多來源**（上傳 .md/.zip、貼 URL、貼文字） |
| 8 | MCP 安裝輸入方式 | **自然語言 + JSON 都支援** |
| 9 | 部署與重啟 | **Docker 或 Linux，採用熱重載** |
| 10 | 補丁程式碼來源 | **AI 自己讀原碼寫 diff** |

### 決策推論（最小、相容解讀）

- D1：熱重載為主要路徑；當被補丁的模組屬於無法安全熱重載的骨架模組（進入點、事件迴圈持有者）時，降級為「標記待重啟」並明確回報，不得假裝已生效。
- D2：雙 provider 以同一組資料型別（`ChatMessage` / `ToolSpec` / `ToolCall` / `LLMReply`）對外，呼叫端不得感知供應商差異。
- D3：補丁核准者 ID 集合（`PATCH_APPROVER_IDS`）與管理員集合（`ADMIN_IDS`）為獨立設定；核准按鈕必須驗證「按下按鈕者」本人 ID，而非訊息發送者。

---

## 二、功能驗收條件（AC）

### AC-1 設定與權限（config / auth）

| ID | 驗收條件 |
|----|---------|
| AC-1.1 | 從環境變數載入設定；缺少 `TG_BOT_TOKEN` 必須拋出明確錯誤 |
| AC-1.2 | `ADMIN_IDS` / `PATCH_APPROVER_IDS` 支援逗號分隔、含空白、空字串三種輸入，解析為 `frozenset[int]` |
| AC-1.3 | 非法 ID（非數字）必須被拒絕並指出該筆內容 |
| AC-1.4 | 對話權限：任何 user 皆可對話（公開） |
| AC-1.5 | 管理權限：僅 `ADMIN_IDS` 可執行 MCP/Skill 安裝、移除 |
| AC-1.6 | 補丁核准：僅 `PATCH_APPROVER_IDS` 可核准補丁；admin 若不在核准名單亦不得核准 |
| AC-1.7 | `PATCH_APPROVER_IDS` 為空時，任何補丁都不可核准（fail-closed） |

### AC-2 資料存儲（db）

| ID | 驗收條件 |
|----|---------|
| AC-2.1 | 首次啟動自動建立 schema，重複啟動為幂等（idempotent） |
| AC-2.2 | 對話訊息可依 `chat_id` 寫入與按時間序讀回，支援上限筆數裁切 |
| AC-2.3 | MCP server 設定可新增、查詢、依名稱移除；同名新增為 upsert |
| AC-2.4 | Skill 可新增、查詢、啟用/停用、依名稱移除 |
| AC-2.5 | 補丁記錄保存狀態機：`pending` → `approved`/`rejected` → `applied`/`rolled_back`/`failed` |
| AC-2.6 | 非法狀態轉移必須被拒絕 |
| AC-2.7 | 清除某 chat 歷史不得影響其他 chat |

### AC-3 LLM 抽象層（llm）

| ID | 驗收條件 |
|----|---------|
| AC-3.1 | `ToolSpec` 可序列化為 OpenAI `tools` 格式與 Anthropic `tools` 格式 |
| AC-3.2 | 兩個 provider 回傳統一的 `LLMReply`（含 `text` 與 `tool_calls`） |
| AC-3.3 | OpenAI provider 能解析 `tool_calls` 的 streaming-free 回覆並還原 JSON 參數 |
| AC-3.4 | Anthropic provider 能解析 `content` 陣列中的 `tool_use` block |
| AC-3.5 | `tool_result` 回填格式各自正確（OpenAI 用 role=tool；Anthropic 用 user + tool_result block） |
| AC-3.6 | factory 依 `LLM_PROVIDER` 建出對應 provider，未知值拋出明確錯誤 |
| AC-3.7 | API 錯誤（HTTP 4xx/5xx）轉為 `LLMError` 並保留原始訊息 |
| AC-3.8 | 壞 JSON 參數不得讓流程崩潰，須回報為可讀錯誤 |

### AC-4 MCP 整合（mcp）

| ID | 驗收條件 |
|----|---------|
| AC-4.1 | 接受標準 `mcpServers` JSON 區塊（含單一 server 或多 server） |
| AC-4.2 | 接受 `{"command": ..., "args": [...]}` 的裸 server 設定並補上名稱 |
| AC-4.3 | 區分 stdio（有 `command`）與 remote（有 `url`）兩種傳輸，缺一必須報錯 |
| AC-4.4 | 同時給 `command` 與 `url` 必須報錯 |
| AC-4.5 | 設定正規化後 `env` 永遠為 dict、`args` 永遠為 list[str] |
| AC-4.6 | 名稱必須符合 `^[a-zA-Z0-9_.-]{1,64}$`，否則報錯 |
| AC-4.7 | manager 連線成功後可列出該 server 的 tools；連線失敗回報錯誤且不污染既有 server |
| AC-4.8 | manager 可斷線並釋放資源，斷線後該 server 的 tools 從 registry 消失 |
| AC-4.9 | registry 以 `mcp__<server>__<tool>` 命名空間避免跨 server 工具撞名 |
| AC-4.10 | registry 可將所有已連線 MCP tools 匯出為 `list[ToolSpec]` 餵給 LLM |
| AC-4.11 | 呼叫不存在的工具回傳可讀錯誤而非拋例外中斷對話 |
| AC-4.12 | 工具呼叫逾時必須被中斷並回報逾時 |

### AC-5 Skill 系統（skills）

| ID | 驗收條件 |
|----|---------|
| AC-5.1 | 解析 YAML frontmatter 取出 `name`、`description`，其餘欄位保留 |
| AC-5.2 | 缺少 `name` 或 `description` 必須報錯（兩者皆為必填） |
| AC-5.3 | 無 frontmatter、frontmatter 格式錯誤皆報可讀錯誤 |
| AC-5.4 | 支援 CRLF 與 LF 換行 |
| AC-5.5 | 從純文字、URL、zip 三種來源載入；zip 需找出其中的 `SKILL.md` |
| AC-5.6 | zip 載入必須防止路徑穿越（`../`、絕對路徑）與超大檔案 |
| AC-5.7 | URL 載入必須有逾時與大小上限 |
| AC-5.8 | injector 依使用者訊息與 skill `description` 關鍵詞比對，命中者注入 system prompt |
| AC-5.9 | 未命中任何 skill 時 system prompt 不含 skill 區塊 |
| AC-5.10 | 停用（disabled）的 skill 永不注入 |
| AC-5.11 | 注入總長度超過上限時依命中分數截斷，不得無限膨脹 |

### AC-6 自我補丁（patch）

| ID | 驗收條件 |
|----|---------|
| AC-6.1 | 解析 unified diff，取出所有受影響檔案路徑 |
| AC-6.2 | 拒絕指向專案根目錄外的路徑（`../`、絕對路徑、符號連結逃逸） |
| AC-6.3 | 拒絕修改保護清單檔案（`.env`、`.git/`、金鑰檔） |
| AC-6.4 | 空 diff、格式錯誤 diff 必須報錯 |
| AC-6.5 | 套用前建立 git 快照（commit 或 stash ref），記錄可回滾點 |
| AC-6.6 | 套用後自動執行測試套件 |
| AC-6.7 | 測試失敗必須自動回滾到快照點，且回報失敗輸出 |
| AC-6.8 | 套用失敗（diff 不適用）不得留下半套狀態 |
| AC-6.9 | 未經核准的補丁永不套用 |
| AC-6.10 | 核准按鈕只接受 `PATCH_APPROVER_IDS` 內的使用者；他人按下回報無權限且補丁維持 pending |
| AC-6.11 | 同一補丁不可重複套用（幂等保護） |
| AC-6.12 | 熱重載成功回報已生效模組清單；無法熱重載的骨架模組回報「需重啟」 |
| AC-6.13 | 補丁全流程寫入 DB 記錄（含 diff、快照 ref、測試輸出、最終狀態） |

### AC-7 對話核心（core/agent）

| ID | 驗收條件 |
|----|---------|
| AC-7.1 | 載入歷史 → 注入 skill → 呼叫 LLM → 執行 tool → 回填 → 再呼叫，直到無 tool call |
| AC-7.2 | tool 呼叫輪數有上限，超過必須中止並回報 |
| AC-7.3 | 單一 tool 失敗不中斷整個對話，錯誤作為 tool_result 回填給 LLM |
| AC-7.4 | 對話歷史寫入 DB，且下一輪可讀回 |
| AC-7.5 | LLM 錯誤轉為使用者可讀訊息，不洩漏 API key |

### AC-8 Telegram 介面（bot）

| ID | 驗收條件 |
|----|---------|
| AC-8.1 | `/start`、`/help` 回覆可用指令 |
| AC-8.2 | 純文字訊息進入對話流程 |
| AC-8.3 | `/mcp add|list|remove`，非 admin 收到拒絕訊息 |
| AC-8.4 | `/skill add|list|on|off|remove`，非 admin 收到拒絕訊息 |
| AC-8.5 | `/patch <需求>` 讓 AI 產生 diff 並以 inline keyboard 請求核准 |
| AC-8.6 | callback 必須驗證按下者 ID 屬於 `PATCH_APPROVER_IDS` |
| AC-8.7 | 超過 Telegram 4096 字元的回覆自動分段，不得丟棄內容 |
| AC-8.8 | 上傳 .md / .zip 文件可作為 skill 安裝來源 |

---

## 三、非功能驗收條件

| ID | 驗收條件 |
|----|---------|
| NF-1 | 每個原始碼檔案僅實作 1~5 個功能；檔案開頭 1~35 行標註各功能實作位置 |
| NF-2 | 所有 I/O 為 async，無阻塞事件迴圈的同步呼叫（子程序、HTTP、DB 皆 async 或 thread offload） |
| NF-3 | 所有外部呼叫（LLM / MCP / HTTP / 測試執行）必須有逾時 |
| NF-4 | 測試不得依賴真實網路、真實 Telegram、真實 LLM |
| NF-5 | 任何路徑都不得把 API key、token 寫入日誌或 TG 訊息 |
| NF-6 | 極簡實作：無死碼、無未被測試驅動的抽象 |
| NF-7 | 全套測試可在單一 `pytest` 指令下完成，且為決定性（無順序依賴） |

---

## 四、明確排除範圍（本次不做）

- 語音 / 圖片 / 影片的多模態理解
- 多租戶計費與配額
- Web 管理後台
- MCP registry 線上搜尋（決策 8 選擇了自然語言 + JSON，不接外部 registry）
- 任意 Python 外掛式 Skill（決策 7 已排除可執行 Skill，避免 RCE）

---

## 五、驗收方式

1. `pytest` 全綠，且每條 AC 至少對應一個具名測試。
2. 每個 AC 的測試必須曾在 RED 階段因「功能未實作」而失敗。
3. 高風險項（AC-1.6/1.7、AC-4.4、AC-5.6、AC-6.2/6.3/6.7/6.9/6.10）必須有獨立的負向測試。
4. 無法在測試環境驗證者（真實 Telegram 長輪詢、真實 MCP 子程序）以契約測試 + 假替身覆蓋，並在完成報告列為剩餘風險。

---

# 第二階段需求：防呆機制與詳細錯誤回報

## 六、原始需求

> 「要有防呆機制,把每個tool的報錯補的更詳細一點」

### 追問結果（使用者實際選擇）

| 問題 | 選擇 |
|------|------|
| 「每個 tool」涵蓋範圍 | **全部都要**：MCP 工具呼叫 + TG 指令 + 輸入解析器（MCP JSON / SKILL.md / unified diff）三層 |
| 防呆強度 | **全部都要**：呼叫前 schema 驗證 + 相似名稱建議 + 可用清單 + 修正範例 |
| 訊息格式 | **三段式結構**：固定「問題 / 原因 / 怎麼修」三行 |

### 決策推論

- **D4**：三段式為單一共用格式器，所有層共用同一實作，不得各自手刻字串拼接。
- **D5**：呼叫前驗證只負責「阻止明顯不合法的呼叫」，不取代 MCP server 自身驗證；只支援 JSON Schema 常用子集，無法判定的欄位一律放行（fail-open 於未知規則，fail-closed 於已知違規）。
- **D6**：錯誤訊息同時給 LLM 與人看。LLM 讀到「怎麼修」後應能自行重試，因此修正提示必須可機器執行（含實際可用名稱與參數名），不得只寫「請檢查輸入」。
- **D7**：相似建議不得洩漏權限資訊；僅列出呼叫者本來就能看到的名稱（已安裝 server / 技能 / 已掛載工具）。

---

## 七、第二階段功能驗收條件

### AC-9 三段式錯誤格式（`core/errors.py`）

| ID | 驗收條件 |
|----|---------|
| 9.1 | `detail(problem, cause=, fix=)` 產生固定三段式文字，段落標籤穩定可被測試斷言 |
| 9.2 | 只給 problem 時只輸出問題段，不得出現空白的原因/修正段 |
| 9.3 | 任一段為空字串或純空白時該段省略 |
| 9.4 | 多行的 cause/fix 內容需保持原有換行，不得被壓成一行 |
| 9.5 | `suggest(name, candidates)` 以相似度回傳最接近的候選，完全不相似時回傳空 |
| 9.6 | `suggest` 須不分大小寫比對，且不回傳與輸入完全相同的名稱以外的噪音（命中自身時回傳自身） |
| 9.7 | `listing(items)` 列出可用清單；超過上限時截斷並標明剩餘數量 |
| 9.8 | `listing` 於空清單回傳可讀的「目前沒有可用項目」語意字串，而非空字串 |
| 9.9 | `not_found(kind, name, candidates)` 組合「找不到 X」+ 相似建議 + 可用清單為單一三段式訊息 |
| 9.10 | 所有格式器皆為純函式、無 I/O、不含任何 secret |

### AC-10 MCP 工具參數防呆（`mcp/validate.py`）

| ID | 驗收條件 |
|----|---------|
| 10.1 | 依 `input_schema` 的 `required` 檢查缺漏欄位，錯誤訊息須逐一列出缺漏的欄位名 |
| 10.2 | 依 `properties[*].type` 檢查型別，錯誤須指出欄位名、期望型別、實際型別 |
| 10.3 | `integer` 須拒絕 float 與 bool；`number` 接受 int/float 但拒絕 bool；`boolean` 只接受 bool |
| 10.4 | `enum` 不符時須列出允許值 |
| 10.5 | 未知欄位不視為錯誤，但須在修正提示中列出該工具實際可用的欄位名 |
| 10.6 | schema 為空 / 非 dict / 無 properties 時一律放行（不得誤擋） |
| 10.7 | 多個問題須一次全部回報，不得只回報第一個 |
| 10.8 | 巢狀 `object` / `array` 的 items 型別錯誤須回報，但不遞迴超過一層（避免過度複雜） |

### AC-11 工具呼叫層整合（`mcp/registry.py`）

| ID | 驗收條件 |
|----|---------|
| 11.1 | 工具名不存在時，回傳訊息須含相似工具建議與目前可用工具清單 |
| 11.2 | 工具名格式錯誤時須說明正確格式 `mcp__<server>__<tool>` 並附一個實際存在的範例 |
| 11.3 | 參數非物件時須指出實際收到的型別，並附該工具的必填欄位 |
| 11.4 | 參數未通過 schema 驗證時**不得送出呼叫**，並回傳三段式訊息列出所有問題 |
| 11.5 | server 未連線時須列出目前已連線的 server 名稱 |
| 11.6 | 逾時錯誤須指出逾時秒數與可採取的動作 |
| 11.7 | MCP server 自身回報的錯誤須原文保留於原因段，不得被吞掉 |
| 11.8 | 任何情況皆回傳字串，絕不拋例外（維持 AC-4.11） |

### AC-12 指令層防呆（`bot/service.py`、`bot/app.py`）

| ID | 驗收條件 |
|----|---------|
| 12.1 | `/mcp remove <名稱>` 找不到時須列出現有 server 與相似建議 |
| 12.2 | `/skill on|off|remove <名稱>` 找不到時須列出現有技能與相似建議 |
| 12.3 | `/mcp add` 解析失敗時須附完整可直接複製的 JSON 範例 |
| 12.4 | `/skill add` 解析失敗時須附最小 SKILL.md 範例（含 frontmatter） |
| 12.5 | 指令用法錯誤（缺參數 / 未知子指令）須以三段式回覆，並指出未知子指令本身 |
| 12.6 | `/patch` 缺需求時須給具體範例需求字串 |
| 12.7 | `/patch` 的補丁編號不存在時須列出目前 pending 的補丁編號 |
| 12.8 | 上傳不支援的檔案時須指出實際副檔名與允許的副檔名 |
| 12.9 | 檔案過大時須指出實際大小與上限 |
| 12.10 | 權限不足的訊息維持不洩漏 ID 名單（不得因為新增清單功能而破壞 AC-1 與 D7） |

### AC-13 解析器層錯誤強化

| ID | 驗收條件 |
|----|---------|
| 13.1 | `mcp/spec` 的每個錯誤皆為三段式，且「怎麼修」含該情境的正確 JSON 片段 |
| 13.2 | `mcp/spec` 名稱不合法時須指出不合法的字元位置或原因（過長 / 含非法字元） |
| 13.3 | `skills/parser` frontmatter 錯誤須指出缺哪個欄位並附最小範例 |
| 13.4 | `skills/loader` 大小超限須指出實際位元數與上限 |
| 13.5 | `skills/loader` 不支援的格式須指出實際副檔名 |
| 13.6 | `patch/differ` 路徑被拒時須指出命中的保護規則（哪一條） |
| 13.7 | `patch/differ` diff 格式錯誤須指出缺少的具體元素（檔案標頭 / hunk）並附最小合法 diff 範例 |
| 13.8 | 既有錯誤訊息的「問題段」語意須與第一階段測試保持兼容（允許新增段落，不得改寫既有關鍵詞） |

---

## 八、第二階段非功能條件

| ID | 驗收條件 |
|----|---------|
| NF-8 | 三段式格式器為唯一實作，各層不得重複手刻（重複拼接視為違規） |
| NF-9 | 錯誤訊息長度須可控：清單類一律有上限，不得把全部工具（可能數百個）塞進一條訊息 |
| NF-10 | 相似建議的計算不得引入新依賴（使用標準庫 `difflib`） |
| NF-11 | 任何新增錯誤訊息都不得包含 API key、token、檔案絕對路徑以外的環境資訊 |
| NF-12 | 第一階段 438 個測試必須全數維持通過（不得為了新訊息而弱化既有斷言） |

---

## 九、第二階段驗收方式

1. 每條 AC-9 ~ AC-13 至少對應一個具名測試，且曾於 RED 階段失敗。
2. 既有 438 測試全綠；若因訊息格式調整而需修改既有測試，必須是「擴充斷言」而非「放寬斷言」，並在完成報告逐條列出。
3. 高風險項（AC-11.4 不得送出呼叫、AC-12.10 不洩漏名單、NF-12 回歸）須有獨立負向測試。

---

# 第三階段需求：群組觸發與印象記憶

## 十、原始需求

> 「在群裡@機器人的時候才回覆 在私聊時直接回覆 並且可以透過平時在群裡沒有@機器人的回覆來累積映象 表情包的話我再想一下」

（「映象」依上下文解讀為「印象」；表情包功能使用者明確表示暫緩，列入排除範圍。）

### 追問結果（使用者實際選擇）

| 問題 | 選擇 |
|------|------|
| 印象累積方式 | **雙層：原文 + 側寫都保留**（短期記憶用原文，長期記憶用 LLM 側寫） |
| 印象作用域 | **兩者都存（本群 + 跨群全局），注入時以本群為主** |
| 印象注入範圍 | **本群整體氛圍摘要 + 發話者本人側寫** |
| 群組觸發條件 | **@提及 + 回覆機器人訊息** |

### 決策推論（最小、相容解讀）

- **D8**：觸發判定必須是純函式，輸入為已攤平的訊息欄位（chat 類型、文字、entities、是否 reply 機器人、bot id/username），不得在判定邏輯內呼叫 Telegram API，否則無法滿足 NF-4。
- **D9**：旁觀訊息（群組內未被叫到）**只累積、絕不回覆、絕不寫入對話歷史**。印象資料與 `messages` 表完全分離，避免污染 function calling 的對話脈絡。
- **D10**：全局側寫不額外呼叫 LLM，由各群側寫以決定性規則合併（取最近更新的前 K 個群側寫串接並截斷），以控制成本並維持測試決定性。
- **D11**：摘要觸發採「游標水位」制：側寫記錄已納入的最大 observation id，未納入筆數達門檻才呼叫 LLM，確保同一筆原文不被重複摘要。
- **D12**：注入順序固定為「群氛圍 → 本群個人側寫 → 全局個人側寫 → 最近原文」，且整段有總預算上限，超出時由後往前裁切（最近原文最先被捨棄）。

---

## 十一、第三階段功能驗收條件

### AC-14 觸發判定（`core/mention.py`）

| ID | 驗收條件 |
|----|---------|
| 14.1 | 私聊（`chat_type == "private"`）一律回覆，無需 @ |
| 14.2 | 群組（group/supergroup）文字含 `@<bot_username>` 的 mention entity → 回覆 |
| 14.3 | 群組訊息為 reply 機器人訊息 → 回覆（即使沒有 @） |
| 14.4 | 群組訊息既無 @ 也非 reply 機器人 → 不回覆，標記為旁觀 |
| 14.5 | 回覆時須剝除 `@<bot_username>` 字樣，剩餘文字去除多餘空白 |
| 14.6 | 剝除後為空字串（只 @ 不說話）仍視為被叫到，由上層給提示 |
| 14.7 | `@其他人` 的 mention 不得觸發；大小寫不敏感比對 bot username |
| 14.8 | `text_mention` entity（無 username 的使用者）比對 user id 等於 bot id 才觸發 |
| 14.9 | bot_username 與 bot_id 皆未提供時，群組訊息只能靠 reply 觸發 |
| 14.10 | 判定為純函式：相同輸入永遠相同輸出，無 I/O |

### AC-15 記憶存儲（`db/observations.py`、`db/impressions.py`）

| ID | 驗收條件 |
|----|---------|
| 15.1 | observations 表以 (chat_id, user_id) 分組，寫入後可依時序讀回 |
| 15.2 | 給定 window 時只保留該 (chat_id, user_id) 最近 N 筆，裁切不影響其他人與其他群 |
| 15.3 | 可取整個 chat 的最近觀察（跨使用者）供群氛圍摘要使用 |
| 15.4 | `pending_count` 以游標計算未摘要筆數，游標推進後歸零 |
| 15.5 | impressions 表以 (scope, chat_id, subject_id) 為主鍵，upsert 同鍵覆寫 |
| 15.6 | 三種 scope（本群個人 / 全局個人 / 群氛圍）互不覆寫 |
| 15.7 | 可列出某人全部本群側寫（供全局合併），依更新時間新到舊 |
| 15.8 | 查無資料回 None 而非拋例外；清除某 chat 的觀察不影響側寫 |

### AC-16 印象管線（`core/memory.py`）

| ID | 驗收條件 |
|----|---------|
| 16.1 | `observe()` 寫入原文並回傳是否觸發摘要；未達門檻不得呼叫 LLM |
| 16.2 | 達門檻時呼叫 LLM 產生該人本群側寫，並把游標推進到最新 observation id |
| 16.3 | 既有側寫須作為 LLM 輸入（增量更新，不是每次從零重寫） |
| 16.4 | 全局側寫由各群側寫合併產生，**不呼叫 LLM** |
| 16.5 | 群氛圍摘要有獨立門檻與獨立游標，達標才呼叫 LLM |
| 16.6 | LLM 失敗時 `observe()` 不得拋例外、不得推進游標（下次可重試） |
| 16.7 | `context_for()` 依固定順序組出注入文字，各區塊有標題 |
| 16.8 | 無任何記憶時 `context_for()` 回空字串，system prompt 不得出現空區塊 |
| 16.9 | 超過總預算時由後往前裁切，群氛圍與本群側寫優先保留 |
| 16.10 | 注入文字不得包含其他使用者的原文（僅群氛圍摘要可含群體描述） |

### AC-17 介面整合（`core/agent.py`、`bot/service.py`、`bot/app.py`）

| ID | 驗收條件 |
|----|---------|
| 17.1 | `ChatAgent.handle()` 接受額外 context，併入 system prompt 且不覆蓋 skill 區塊 |
| 17.2 | 未提供 context 時 system prompt 與第一階段完全相同（回歸保護） |
| 17.3 | `BotService.observe()` 只累積不回覆，回傳值不送給使用者 |
| 17.4 | `BotService.chat()` 在群組情境會先取記憶再進對話 |
| 17.5 | 私聊訊息走原本路徑，行為與第一階段一致 |
| 17.6 | 群組未被叫到的訊息：`chat()` 不得被呼叫，`observe()` 必須被呼叫 |
| 17.7 | 群組被叫到且剝除後為空字串時，回固定提示而非空訊息 |
| 17.8 | 指令（`/mcp`、`/skill`、`/patch`）在群組中不需 @ 即可使用，權限檢查不變 |
| 17.9 | 旁觀累積失敗（DB 或 LLM 異常）不得讓 handler 拋例外中斷 polling |
| 17.10 | 記憶元件未注入（`memory=None`）時所有既有行為維持不變 |

---

## 十二、第三階段非功能條件

| ID | 驗收條件 |
|----|---------|
| NF-13 | 旁觀訊息的處理不得阻塞其他訊息；摘要呼叫須有逾時（沿用 LLM client 逾時） |
| NF-14 | 新增資料表沿用 `init_schema` 幂等規則，舊 DB 升級不得失敗 |
| NF-15 | 印象注入文字一律有長度上限，不得讓 prompt 無限膨脹 |
| NF-16 | 不得把旁觀原文寫入 `messages` 表（避免污染對話歷史與 token 成本） |
| NF-17 | 第二階段 608 個測試必須全數維持通過 |

---

## 十三、第三階段明確排除範圍

- 表情包 / 貼圖生成與回應（使用者明確表示「再想一下」）
- 圖片、語音、影片等非文字訊息的印象累積
- 跨群印象的隱私開關與使用者自助刪除指令
- 印象的向量檢索（本階段只做時序 + LLM 摘要）

---

## 十四、第三階段驗收方式

1. 每條 AC-14 ~ AC-17 至少對應一個具名測試，且曾於 RED 階段失敗。
2. 第二階段 608 測試全綠（NF-17）。
3. 高風險項須有獨立負向測試：AC-14.4 不回覆、AC-16.1 未達門檻不呼叫 LLM、AC-16.6 失敗不推進游標、AC-17.6 旁觀不進對話、NF-16 不寫 messages 表。

---

## 十五、第四階段驗收標準：人格設定

需求原文：「我要他是一隻以deepseek二創的"大肥魚",要靈活生動的回覆每個user的消息」

未經 question 工具追問（方向明確），依最折衷方案認定：

- D13 人格以「大肥魚」為固定預設，寫成程式常數 `core/persona.py:PERSONA`；不做環境變數覆寫（多人格切換非本階段需求）。第 27 輪經查證更正設定：大肥魚是 DeepSeek 鯨魚 logo 的網友共創「鯨魚娘」OC（又稱 DeepSeek 娘，非官方看板娘）——圓臉、藍色漸變長髮、呆毛、鯨類頭鰭、藍白長裙女僕裝、鯨尾；人設「打工幹飯」：吃飯積極、幹活隨緣、內心戲多，把 token 當飯吃，帶點傲嬌（來源：百度百科「大肥鱼」、36Kr、知乎專欄）
- D14 人格只影響對話的 system prompt；側寫摘要（PERSON_SYSTEM / VIBE_SYSTEM）與補丁產生（`patch/author.py:SYSTEM`）維持中性
- D15 指令類固定回覆（`/start`、MCP 回報、補丁狀態）不經 LLM，維持原本精確格式

### AC-18 人格

1. `PERSONA` 明確寫出「大肥魚」與 DeepSeek 二創來源
2. `PERSONA` 要求靈活生動：不套模板、不重複固定開場白與結尾、語氣跟著使用者走
3. `PERSONA` 保留原本的做事要求：使用使用者用的語言、需要時主動使用已掛載的工具
4. `PERSONA` 要求不逐字複述記憶、不主動提起正在觀察群組
5. `ChatAgent.handle()` 送給 LLM 的 system prompt 以 `PERSONA` 開頭
6. 命中的技能接在人格之後（人格 → 技能 → 記憶），順序不變
7. 記憶 context 接在最後，行為與 AC-17.1 相同
8. `PERSONA` 把大肥魚寫成「鯨魚娘」（女僕裝、token 等設定），不得寫成一條魚；初版的「胖魚」「臭屁」字樣不得出現
9. 定位斷言以 `PERSONA` 本身為基準，不得依賴基底文字中的特定字詞（如「Telegram」）

### 驗收方式

1. AC-18.1 ~ 18.9 至少對應一個具名測試，且曾於 RED 階段失敗（AC-18.8 於第 27 輪 RED）。
2. 既有 729 測試維持全綠（因預設基底改變而需更新預期值者，僅限直接以舊基底比對的斷言）。

---

## 十六、第五階段驗收標準：用量統計與串流

需求原文：「在每個回覆加上當前上下文使用的token和總共上下文可用多少token」、「可以精準計算上游給的流式輸出是多少token/s 嗎」

question 工具追問結果（逐字）：

- tokens/s 量測 →「做，一律顯示」
- 上下文標示 →「做啊 正常的上游api應當返回當前使用的token,沒有返回就現場估算啊(估算要包含tool的) 上下文總token由管理員手動用指令設定」

推論：

- D16 統計列加在「機器人」的每一則對話回覆，一律顯示，不做開關
- D17 上下文已用 token 優先取上游回傳的 usage（prompt / input tokens，本身就涵蓋 system、歷史、記憶與工具定義）；上游沒回傳才現場估算，估算必須包含工具定義（schema）與 tool call / result 訊息，並標示為估算值
- D18 上下文總量由管理員以指令手動設定並持久化；未設定時統計列顯示「未設定」
- D19 估算器不可引入需要連網下載編碼檔的 tokenizer（tiktoken 首次使用會下載），改用無依賴的啟發式，測試才可能不碰網路
- D20 串流需完整支援 function calling（tool call 以 delta 分段送達需組裝），既有逾時與錯誤處理不得退化
- D21 agent 只要 LLM 物件提供 `stream()` 就走串流，否則退回 `complete()`；OpenAI 相容上游以 400 拒絕 `stream_options` 時，退回不帶 `stream_options` 重試一次（該次用量改為估算）

### AC-19 用量統計與串流

1. `LLMReply` 帶 `prompt_tokens`、`completion_tokens`、`elapsed`；上游有 usage 時為實值，沒有時為 None
2. `llm/tokens.py` 估算器：對 system、歷史、記憶、工具定義、tool call 參數、tool result 皆計入；內容越多估值越大；工具定義單獨計入
3. `bot_settings` 表 + `db/settings.py`：可設定與讀取上下文總量，冪等
4. `/ctx set <N>` 僅管理員可用，`N` 必須為正整數，錯誤走三段式；`/ctx` 顯示目前總量
5. 每則對話回覆最後附統計列：上下文 已用 / 總量、本輪輸出 token、tokens/s；估算值標「估」，總量未設定標「未設定」
6. 多輪工具呼叫時，上下文已用以「最後一輪」的 prompt tokens 為準，輸出 token 為各輪總和
7. 串流模式額外提供首字延遲與生成階段 tokens/s；分子優先用上游 usage，沒有才用估算
8. 統計列相容 4096 字分段（`bot/text.py:chunk`）
9. 既有 733 測試維持全綠

### 驗收方式

1. AC-19.1 ~ 19.9 至少對應一個具名測試，且曾於 RED 階段失敗。
2. 估算器與 client 測試全程不以真實網路取得 tokenizer 或 API 回應。

---

# 第七階段驗收標準：自動編譯 Docker 映像的 GitHub Actions

需求原文：「做一個自動編譯docker鏡像的actions」

question 工具追問結果（逐字）：

- 映像去向 →「GitHub Container Registry (Recommended)」
- 觸發時機 →「push main + tag + PR (Recommended)」
- 測試關卡 →「先跑 pytest (Recommended)」

推論：

- D22 映像發佈到 `ghcr.io/s12ryt/tg-ai-chater`，以 repo 內建 `GITHUB_TOKEN` 登入，不新增任何 secret
- D23 PR（含 fork PR）只建置、絕不登入、絕不推送；與其他事件一樣必須先通過 pytest
- D24 標籤規則：push main / 手動觸發 → `main`、`sha-<短雜湊>`；推送 `v*` tag → `<版本>`、`<主.次>`、`latest`、`sha-<短雜湊>`。`latest` 以明確規則產生，不依賴 metadata-action 的預設行為
- D25 權限最小化：工作流層級 `contents: read`，僅 docker job 額外取得 `packages: write`
- D26 另開 `workflow_dispatch` 手動入口（免提交即可重建），走同一套步驟
- D27 工作流檔案與其他程式碼同受 TDD 約束：以 PyYAML（既有執行期依賴）解析 `.github/workflows/docker.yml` 做結構測試
- D28 action 一律釘在查證當下的最新主版本（checkout v7、setup-python v7、buildx v4、login v4、metadata v6、build-push v7；已逐一下載 `action.yml` 核對輸入參數存在）

### AC-20 Docker 工作流（`.github/workflows/docker.yml`、`tests/test_ci_workflow.py`）

| ID | 驗收條件 |
|----|---------|
| 20.1 | 觸發：`push` 到 `main`、`push` `v*` tag、`pull_request` 到 `main`、`workflow_dispatch` 四者並存；同一 ref 的新執行取消進行中的舊執行 |
| 20.2 | `docker` job `needs: test`；`test` job 在 ubuntu 以 Python 3.11 安裝 `.[dev]` 後執行 `pytest`，失敗即不建置 |
| 20.3 | PR 事件：登入步驟以 `if` 排除，建置步驟 `push` 參數為 `${{ github.event_name != 'pull_request' }}` |
| 20.4 | 登入 GHCR：registry `ghcr.io`、username `${{ github.actor }}`、password `${{ secrets.GITHUB_TOKEN }}` |
| 20.5 | 權限：頂層 `contents: read`；`docker` job 為 `contents: read` + `packages: write` |
| 20.6 | 標籤規則：`type=ref,event=branch`、`type=semver,pattern={{version}}`、`type=semver,pattern={{major.minor}}`、`type=sha`，以及只在 tag 上啟用的 `latest`（`flavor: latest=false`）；映像名 `ghcr.io/${{ github.repository }}` |
| 20.7 | 建置步驟：`context: .`，`tags` / `labels` 分別接自 metadata 步驟輸出，`cache-from: type=gha`、`cache-to: type=gha,mode=max` |
| 20.8 | 兩個 job 的第一個步驟皆為 `actions/checkout@v<n>`；所有 action 皆為 `<owner>/<repo>@v<主版本>`，不得用 `@main` / `@master` |
| 20.9 | 檔頭 1~35 行標註各段功能位置 |

### 驗收方式

1. AC-20.1 ~ 20.9 至少對應一個具名測試，且曾於 RED 階段因「工作流檔案不存在」失敗。
2. `actionlint` 零錯誤；既有 777 測試維持全綠。
3. 推送後以 `gh run watch` 確認 main 事件的真實執行為綠燈，並以匿名 token 驗證 `ghcr.io/s12ryt/tg-ai-chater` 的 tag 清單可讀（Public 映像）。tag / PR 事件未實際觸發，列為剩餘風險。

## AC-21 群組無反應根因修復（第八階段）

使用者原話：「接手這個項目並查看為什麼在群裡@機器人沒反應」、「那個群組是私人群 普通bot好像回覆不了所以會產生沒有回覆的樣子」、「還有不管在私聊還是在群聊都沒有使用"回覆"正確回覆用戶」、「還要有那個"輸入中...."的狀態」。

| 編號 | 驗收標準 |
| --- | --- |
| 21.1 | 圖片／貼圖／語音／影片的 `caption` 能觸發：群組 @ 開頭、@ 夾句中、私聊圖文都進 `service.chat`，且 @ 的部分被剝除 |
| 21.2 | 群組圖文沒有 @ 時只走 `observe`，不回覆也不寫對話歷史 |
| 21.3 | 同時有 `text` 與 `caption` 時以 `text` 為準 |
| 21.4 | 回覆前必定送出一次 `sendChatAction("typing")`，且在 `await` 模型之前完成（不依賴背景排程） |
| 21.5 | forum 子話題的 typing 必須帶 `message_thread_id` |
| 21.6 | ambient 旁觀訊息不送 typing |
| 21.7 | typing 送不出去（含 `RuntimeError` 等非 Telegram 例外）仍須照常回覆 |
| 21.8 | 回覆第一段用 Telegram「回覆」串起發問的那則訊息；原訊息被刪時自動降級為普通發送 |
| 21.9 | 沒有發言權時（`TelegramAPIError`）只留 log，不得讓 handler 拋例外中斷 |
| 21.10 | 讀不了的附件必須留下含 chat id 與型別代號的 log，不再只有 `Update is not handled` |
| 21.11 | 私聊或被 @／被回覆時，讀不了的附件要給三段式說明；群組未 @ 時保持安靜 |
| 21.12 | 讀不了的附件不得進入 `service.chat` |
| 21.13 | 啟動時自動 `delete_webhook(drop_pending_updates=True)` 並印出 webhook／username／privacy mode 三項的中文自檢報告 |
| 21.14 | 自檢任一步驟失敗都不得阻止機器人啟動 |

### 驗收方式

1. AC-21.1 ~ 21.14 各至少對應一個具名測試，且均於 RED 階段實際失敗（caption 7 failed、typing 4 failed、unhandled 6 failed、probe ImportError）。
2. 新增測試一律使用真實 `aiogram.types` 與真實 `Dispatcher.feed_update()`，不接受只驗純函式的替身測試；entity offset 以 UTF-16 code unit 計算。
3. 全套 847 測試全綠，零警告；修復前的 784 項不得有回歸。
4. 剩餘風險：仍未對真實 Telegram 伺服器發送訊息；privacy mode 與私人群組發言權限屬平台設定，程式只能診斷與提示。

## AC-22 拉群守門（只有管理員能拉機器人進群）

使用者需求原話：「還有只能由管理員拉群 檢測是否由設定的管理員id拉群否則自動退出」

### 使用者已確認的三項邊界決策

| # | 問題 | 決定 |
| --- | --- | --- |
| 22.A | `ADMIN_IDS` 空白或忘記設定時怎麼辦 | 一律退出（fail-closed，與 `core/auth.py` 的 `can()` 一致），log 寫明原因 |
| 22.B | 退出前要不要說一句 | 要，三段式說明讓拉的人知道要找管理員；沒發言權時只寫 log，不影響退出 |
| 22.C | 要不要清理已經在裡面的舊群 | 不要，只檢查被拉進群的那一刻；Bot API 也沒有「列出我在哪些群」的端點 |

### 驗收標準

| # | 標準 |
| --- | --- |
| 22.1 | 管理員把機器人拉進群組：留在群裡，不退出、不發拒絕訊息 |
| 22.2 | 非管理員拉進群組：先發三段式說明，再呼叫 `leaveChat` |
| 22.3 | `ADMIN_IDS` 為空時任何人拉群都退出（fail-closed） |
| 22.4 | 拉群者身分讀不到（`from_user` 為 None，例如匿名管理員）一律退出 |
| 22.5 | 私聊的 `my_chat_member`（被 block 再 unblock，old=kicked→new=member）絕不可觸發 `leaveChat` |
| 22.6 | 群內狀態升級（member→administrator）不算新加入，不做任何事 |
| 22.7 | 被踢出或自己離開（new=left/kicked）不做任何事 |
| 22.8 | 拒絕訊息走 `core/errors.py:detail()` 三段式（NF-8），不得自行拼接 |
| 22.9 | 發拒絕訊息失敗（群組限制發言）仍必須完成 `leaveChat`，只留 log |
| 22.10 | `leaveChat` 失敗不得讓 handler 爆掉，只留 log |
| 22.11 | 判定邏輯是純函式（`bot/gate.py`），不呼叫 TG API、不讀 DB |
| 22.12 | 頻道（channel）與超級群組（supergroup）比照群組處理 |

### 驗收方式

1. AC-22.1 ~ 22.12 至少對應一個具名測試，且曾於 RED 階段因「`bot/gate.py` 不存在」失敗。
2. 端到端測試用真實 `aiogram.types.ChatMemberUpdated` 與真實 `Dispatcher.feed_update()`，不只驗純函式。
3. 既有 847 測試維持全綠。
4. `my_chat_member` 由 aiogram 的 `resolve_used_update_types()` 自動加進 allowed_updates，須有測試確認它在清單內。

### AC-22 驗收結果

全部 22.1 ~ 22.12 已通過：`tests/test_gate.py` 15 項（純函式層，含私聊永不算加入、升級不算加入）+ `tests/test_join_guard.py` 12 項（端到端，含管理員放行、陌生人退出、空名單全退、`from_user` 為 None 退出、私聊 unblock 不退、沒發言權仍退、`leave_chat` 失敗不爆 handler）。全套回歸 **874 passed**。

## AC-23：群聊說話者身分（不要再把 A 的事記到 B 身上）

使用者需求原話：「在群聊中好像有"記憶混亂"的情形,具體就是不知道哪個用戶是哪個用戶」

### 驗收標準

23.1 `stamp(name, user_id)` 名字與 id 都有時回兩個鍵的 dict；只有其中一個時只回那一個
23.2 `stamp` 名字與 id 皆空回 `None`（不在 payload 留垃圾）；名字只有空白不算名字；名字會 trim
23.3 `name_of(payload)` 在 payload 為 `None`、字串、列表或名字非字串時一律回空字串，絕不拋例外
23.4 `voiced("user", content, payload)` 有名字時回 `f"{name}：{content}"`（全形冒號）
23.5 `voiced` 對 `assistant` 與 `tool` 角色原樣回傳，不冠名
23.6 `voiced` 無 payload 或無名字時原樣回傳，不留裸冒號
23.7 送進 LLM 的 history 裡，使用者發言帶自己的名字前綴，assistant 回覆不帶
23.8 兩人輪流發言時各自歸各自；同樣的文字由不同人說，最終字串必須不同
23.9 沒給 `speaker` 時行為與改動前一致（空白 `speaker` 不得產生裸冒號）
23.10 `messages` 表存的是原話，名字另存 `payload`；重讀歷史不會疊成「小明：小明：…」
23.11 `service.chat(chat_id, user_id, text, name)` 把 `speaker` 傳給 agent、把 `name` 傳給 memory 的 `context_for`
23.12 注入的側寫標題帶當事人名字，沒名字時退回「這位使用者」

### 驗收結果

全部 23.1 ~ 23.12 通過：`tests/test_speaker.py` 18 項（純函式層）+ `tests/test_speaker_identity.py` 13 項（真實 sqlite + 假 LLM 端到端）。全套回歸 **905 passed**（基線 874 + 31）。

## AC-24：鯨魚娘人設符合社群正式設定

使用者原話：「話說鯨魚娘這個形象講話不應該是這個樣子吧 你搜尋一下之後改一下提示詞」

- 24.1 `PERSONA` 必須叫使用者「魚片」
- 24.2 `PERSONA` 必須寫愛吃白米飯
- 24.3 `PERSONA` 必須含「肥」且含「不准／不許／別叫」之一（死不承認自己肥）
- 24.4 性格必須同時有傲嬌、嘴甜、黏人
- 24.5 必須標出原型「溟月」的出處
- 24.6 「老闆」「爸爸」「token 來」「金主」四個自創設定必須全部不在 `PERSONA` 裡
- 24.7 外觀設定（鯨魚娘、女僕、DeepSeek、大肥魚）與既有行為條款（不套模板、使用者用的語言、已掛載的工具）不得破壞
- 24.8 `PERSONA` 仍是系統提示的基底（`llm.system == PERSONA`），技能與記憶注入都接在它後面

驗收方式：`tests/test_persona.py` 的 `TestCanonLore` 六項 + 原有四項，共 10 passed；全套 911 passed。

### 驗收結果

全數通過。

## AC-25：更詳細的 log（第 41 輪）

使用者原話：「添加在log打印更詳細的東西(請你自己也想一些並列出來給我選),例如當前要回覆的userid,以及記憶載沒載入,或是之前對於這個用戶有沒有記憶」

以 question 工具列出四組共 17 項候選，使用者**四組全選**，隱私尺度選最寬鬆的「印 id、名字、內容前 30 字」。

### 對話路徑
- 25.1 收到訊息時印出 chat_id、聊天類型、user_id、顯示名、觸發原因、文字長度
- 25.2 記憶載入後印出載到哪幾塊（氛圍／本群側寫／跨群側寫／最近發言）、總字數、有沒有被預算裁切
- 25.3 這個使用者完全沒有記憶時，要明確印出「還沒有任何記憶」而不是靜默
- 25.4 回覆完成後印出耗時毫秒、token 用量、工具呼叫輪數、回覆切成幾段
- 25.5 印出這次帶進模型的歷史則數與其中不同說話者的人數
- 25.6 分段送出失敗時印出第幾段失敗、以及降級成普通發送的原因

### 記憶累積與背景工作
- 25.7 旁觀寫入時印出誰在哪個群、這是第幾則、距離側寫門檻還差幾則
- 25.8 側寫刷新時印出種類（本群／跨群／氛圍）、耗時、成功或失敗、游標推進
- 25.9 門檻未達而跳過時只在 DEBUG 等級印「還差 N 則」，INFO 等級不吵

### 錯誤與降級
- 25.10 `service._context()` 記憶讀取失敗必須印出原因（現在 `except Exception` 回空字串完全沒 log）
- 25.11 `agent.handle()` 的 LLM 呼叫失敗必須印出錯誤原因（現在只回固定字串）
- 25.12 工具呼叫失敗要印出工具名、參數、錯誤
- 25.13 權限被拒時印出使用者、想用的指令、被哪個名單拒絕

### 基礎建設
- 25.14 加 `LOG_LEVEL` 環境變數（現在硬寫 INFO），無效值要安全退回 INFO
- 25.15 每則訊息配一個短追蹤碼，同一次處理的所有 log 都帶同一個碼
- 25.16 啟動時印設定摘要（admin 人數、模型名、記憶門檻、context 上限），**絕不印 token 與 API key**
- 25.17 DEBUG 等級印出完整 system prompt

### 隱私尺度
- 25.18 log 可印 user_id、顯示名、訊息內容前 30 字（使用者明確選擇最好查的那一檔）

### 不可破壞的既有行為
- 25.19 log 失敗絕不可影響回覆（任何 log 相關例外都要被吞掉）
- 25.20 既有 6 處 log（`_MUTED`／`_NO_TYPING`／`_UNREAD`／`_UNINVITED`／probe 兩處）行為不變
- 25.21 全套回歸不得低於基線 911 passed

### 驗收方式
`caplog.at_level(logging.INFO, logger="tgbot")` 與 `logging.DEBUG` 檢查訊息內容；純函式層（`trace.py`／`journal.py`）以字串斷言直接驗。

### AC-25 驗收結果

25.1 ~ 25.21 全數通過。對應測試：test_app_log.py（25.1 / 25.4 / 25.6 / 25.13 / 25.15）、test_service_log.py（25.2 / 25.3 / 25.4 / 25.5 / 25.10）、test_agent_log.py（25.5 / 25.11 / 25.12 / 25.17）、test_memory_log.py（25.7 / 25.8 / 25.9）、test_log_setup.py（25.14 / 25.16）；25.18 隱私尺度見 test_app_log.py 的「user=202 小明」與內容前 30 字；25.19 / 25.20 / 25.21 由全套回歸 1032 passed 保障（既有 6 處 log 行為未變）。全套 1032 passed（舊基線 911）。
