# deep_todos

項目：tg-ai-chater（Telegram AI 對話機器人，支援訊息安裝 MCP / Skill / 自我補丁）

原始需求：「做一個以tg機器人為基礎的ai對話機器人,可以透過發消息讓他安裝mcp,skill,或是給自己做補丁」

驗收依據：`agent/question.md`（AC-1 ~ AC-8、NF-1 ~ NF-7）

## 技術決策（經 question 工具確認）

1. Python + aiogram 3
2. 雙 LLM provider 抽象層（OpenAI 相容 + Anthropic）
3. SQLite 存儲
4. 真實 MCP Client，動態掛載工具（stdio + streamable HTTP）
5. 補丁安全：git 快照 + 自動測試 + 人工確認，核准權限綁定特定 user id
6. 權限：對話公開 + 管理鎖定
7. Skill：SKILL.md 格式，多來源（文字 / URL / .md / .zip）
8. MCP 安裝輸入：自然語言 + JSON 皆可
9. 部署：Docker / Linux + 熱重載
10. 補丁來源：AI 自己讀原碼寫 diff

## 已完成任務（依 TDD 輪次）

| 輪 | 任務 | RED 證據 | 測試數 | 狀態 |
| --- | --- | --- | --- | --- |
| 0 | 專案骨架（pyproject / .env.example / .gitignore / git init / venv） | 不適用（設定檔） | — | 完成 |
| 1 | `config.py` 設定載入與 ID 解析 | `ModuleNotFoundError: tgbot` | 21 | 完成 |
| 2 | `db/*` SQLite 持久化與補丁狀態機 | `ModuleNotFoundError: tgbot.db` | 31 | 完成 |
| 3 | `llm/*` 雙 provider 抽象層 | `ModuleNotFoundError: tgbot.llm` | 37 | 完成 |
| 4 | `core/auth.py` 權限判定 | `ModuleNotFoundError: tgbot.core` | 20 | 完成 |
| 5 | `mcp/spec.py` 設定正規化 | `ModuleNotFoundError: tgbot.mcp` | 43 | 完成 |
| 6 | `mcp/manager.py` + `registry.py` | `ModuleNotFoundError: tgbot.mcp.manager` | 34 | 完成 |
| 7 | `skills/*` 解析 / 載入 / 注入 | `ModuleNotFoundError: tgbot.skills` | 53 | 完成 |
| 8 | `patch/differ.py` 路徑守衛 | `ModuleNotFoundError: tgbot.patch` | 25 | 完成 |
| 9 | `patch/vcs.py` + `applier.py` + `reloader.py` | `ModuleNotFoundError: tgbot.patch.applier` | 34 | 完成 |
| 10 | `core/agent.py` 對話迴圈 | `ModuleNotFoundError: tgbot.core.agent` | 26 | 完成 |
| 11 | `patch/author.py` LLM 產 diff | `ModuleNotFoundError: tgbot.patch.author` | 22 | 完成 |
| 12 | `bot/service.py` + `text.py` | `ModuleNotFoundError: tgbot.bot` | 56 | 完成 |
| 13 | `bot/app.py` aiogram 路由 | 替身驅動（見下方例外） | 32 | 完成 |
| 14 | `run.py` + `Dockerfile` + 整合測試 | 無（run.py 先寫，列為例外） | 8 | 完成 |

第一階段合計 **438 passed**，coverage **95%**。

## 第二階段：防呆機制與錯誤訊息（需求：「要有防呆機制,把每個tool的報錯補的更詳細一點」）

追問結果三項皆選「全部都要」：涵蓋 MCP 工具呼叫 + TG 指令 + 輸入解析器三層；強度為呼叫前 schema 驗證 + 相似名稱建議 + 可用清單 + 修正範例；格式固定三段式「問題 / 原因 / 怎麼修」。驗收標準見 `question.md` 的 AC-9 ~ AC-13、NF-8 ~ NF-12。

| 輪 | 任務 | RED 證據 | 測試數 | 狀態 |
| --- | --- | --- | --- | --- |
| 15 | `core/errors.py` 三段式格式器 + difflib 相似建議 + 清單上限 | `ModuleNotFoundError: tgbot.core.errors` | 34 | 完成 |
| 16 | `mcp/validate.py` 依 input_schema 做呼叫前參數驗證 | `ModuleNotFoundError: tgbot.mcp.validate` | 36 | 完成 |
| 17 | `mcp/registry.py` + `manager.py` 工具層防呆整合 | `AttributeError: ToolRegistry has no attribute 'names'` | 40 | 完成 |
| 18 | `bot/usage.py` + `service.py` + `app.py` 指令層防呆 | `ModuleNotFoundError: tgbot.bot.usage` | 27 | 完成 |
| 19 | `mcp/spec.py`、`skills/parser.py`、`skills/loader.py`、`patch/differ.py` 解析器層 | 33 項斷言失敗（訊息仍為單行，缺三段式標籤） | 33 | 完成 |

第二階段合計 **+170 測試**，全套 **608 passed**，coverage **96%**。

### 防呆設計要點

- 三段式唯一實作在 `core/errors.py:detail()`，其餘各層只呼叫不自行拼接（NF-8）
- `suggest()` 只用標準庫 `difflib.get_close_matches`，`CUTOFF=0.75`：工具限定名帶 `mcp__<server>__` 長共同前綴，門檻過低會把整個 server 的工具都判為相似（NF-10）
- `listing()` 一律帶 `LIST_LIMIT=10` 上限並標示剩餘數，避免清單把訊息撐爆（NF-9）
- `mcp/validate.py` 只支援 JSON Schema 常用子集（type / enum / required / properties / items），未知規則放行，巢狀深度上限 1 層
- 參數驗證未通過時 `registry.call()` **不送出呼叫**，直接回三段式字串（AC-11.4）
- `registry.call()` 任何例外都轉字串，永不拋出，確保工具失敗不中斷對話

## 第三階段：群組觸發與印象記憶（需求：「在群裡@機器人的時候才回覆 在私聊時直接回覆 並且可以透過平時在群裡沒有@機器人的回覆來累積映象 表情包的話我再想一下」）

追問結果：印象採雙層（原文 + 側寫都保留）；作用域本群與跨群全局都存、注入以本群為主；注入範圍含本群氛圍摘要 + 發話者本人；群組觸發條件為 @提及 + 回覆機器人訊息。驗收標準見 `question.md` 的 AC-14 ~ AC-17、NF-13 ~ NF-17。

| 輪 | 任務 | RED 證據 | 測試數 | 狀態 |
| --- | --- | --- | --- | --- |
| 20 | `core/mention.py` 觸發判定（私聊 / @提及 / 回覆 / 旁觀） | `ModuleNotFoundError: tgbot.core.mention` | 33 | 完成 |
| 21 | `db/observations.py` + `db/impressions.py` 雙層記憶存儲 | `ModuleNotFoundError: tgbot.db.impressions` | 33 | 完成 |
| 22 | `core/memory.py` + `core/profile.py` 印象管線 | `ModuleNotFoundError: tgbot.core.memory` | 29 | 完成 |
| 23 | `core/agent.py` 接受額外 context 注入 | `TypeError: handle() got an unexpected keyword argument 'context'` | 6 | 完成 |
| 24 | `bot/service.py` observe + chat 帶記憶 | `ImportError: cannot import name 'CALLED_WITHOUT_TEXT'` | 18 | 完成 |
| 25 | `bot/app.py` 群組分流 + `run.py` 接線 MemoryKeeper | `AssertionError: isinstance(None, MemoryKeeper)` | 1 | 完成 |

第三階段合計 **+121 測試**，全套 **729 passed**，coverage **96%**。

### 記憶設計要點

- 觸發判定 `classify()` 為純函式，輸入已攤平（chat_type / text / entities / reply_to_bot / bot_username / bot_id），不呼叫 TG API（D8、AC-14.10）
- 旁觀訊息只寫 `observations` 表，絕不寫 `messages` 對話歷史表、絕不回覆（D9、NF-16）
- 側寫採「游標水位」制：`impressions.cursor_id` 記錄已納入的最大 observation id，`pending_count(after=cursor)` 未達門檻時完全不呼叫 LLM（D11、AC-16.1）
- 全局側寫 `refresh_global` 由各群 CHAT scope 側寫以規則合併，不呼叫 LLM（D10、AC-16.4）
- 群氛圍（VIBE scope，subject_id=0）有獨立門檻與游標，與個人側寫互不干擾（AC-16.5）
- `context_for` 固定四段順序「群氛圍 → 本群個人 → 全局個人 → 最近原文」，第一段必納並裁切，後續段超預算即丟棄（D12、AC-16.9）
- LLM 失敗時 `observe` 吞例外回 False 且不推進游標，下次可重試（AC-16.6、AC-17.9）
- `MemoryKeeper` 為選配：`BotService(memory=None)` 時 `chat()` 的 context 為空字串，行為與第一階段完全相同（AC-17.10、AC-17.2）

## 第四階段：人格設定（需求：「我要他是一隻以deepseek二創的"大肥魚",要靈活生動的回覆每個user的消息」）

未經 question 工具追問，依最折衷方案實作：人格全文為程式常數 `core/persona.py:PERSONA`，作為 system prompt 基底；不做環境變數覆寫。驗收標準見 `question.md` 的 AC-18、D13 ~ D15。

| 輪 | 任務 | RED 證據 | 測試數 | 狀態 |
| --- | --- | --- | --- | --- |
| 26 | `core/persona.py` 人格常數；`core/agent.py` 以 `PERSONA` 為系統指示基底 | `ModuleNotFoundError: No module named 'tgbot.core.persona'`；建模組後 3 項斷言失敗（system prompt 仍為舊的 `BASE_PROMPT`） | 4 | 完成 |
| 27 | 依查證結果改寫人格：大肥魚是網友共創的鯨魚娘 OC，不是一條魚（外型、人設全面更正） | `AssertionError: '鯨魚娘' not in PERSONA`（1 failed / 3 passed） | 0（改寫既有 4 項的預期） | 完成 |

第四階段合計 **+4 測試**，全套 **733 passed**，coverage **96%**（2004 statements / 518 branches）。

### 人格設計要點

- 人格只影響對話的 system prompt；側寫摘要與補丁產生用的提示詞維持中性，指令類固定回覆不經 LLM
- 保留原本的做事要求（使用使用者的語言、需要時用已掛載的工具），避免演角色而漏掉正事
- 明確要求不逐字複述記憶、不主動提起正在觀察群組
- 表情包（sticker）仍未實作，人格只允許少量 emoji / 顏文字
- 回歸修正：`test_agent_context.py` 兩條斷言原以舊預設基底比對 → 改帶 `base=PERSONA`，斷言意圖（無 context 就什麼都不多加）不變
- 文件修復：第三階段插入章節時誤刪了下方「測試揭露並修復的正式程式缺陷」標題，本輪補回

## 第五階段：用量統計與串流（需求：「在每個回覆加上當前上下文使用的token和總共上下文可用多少token」、「可以精準計算上游給的流式輸出是多少token/s 嗎」）

追問結論與驗收標準見 `question.md` 第十六節（D16 ~ D20、AC-19）。實作順序（每輪結束時全套須全綠，可從任一輪接手）：

| 輪 | 任務 | 狀態 |
| --- | --- | --- |
| 28 | `llm/tokens.py` 無依賴估算器（含工具定義）；`LLMReply` 新增 `prompt_tokens` / `completion_tokens` / `elapsed` / `usage_estimated`；兩個 client 回填上游 usage 並計時，上游沒給或給得不完整時改用估算。RED：`No module named 'tgbot.llm.tokens'`、`AttributeError: 'LLMReply' object has no attribute 'prompt_tokens'`；+12 測試，全套 745 passed | 完成 |
| 29 | （原訂「client 回填 usage」，已併入第 28 輪） | — |
| 30 | 第七張表 `bot_settings` + `db/settings.py`；`/ctx set <N>`、`/ctx` 管理員指令。RED：`No module named 'tgbot.db.settings'`、`AttributeError: 'BotService' object has no attribute 'ctx_show'`、路由 `'NoneType' object is not callable`；+13 測試 | 完成 |
| 31 | `core/usage.py` 用量累計、`bot/stats.py` 統計列；`ChatAgent.last_usage`；`BotService.chat()` 每則回覆附統計列。RED：`No module named 'tgbot.bot.stats'`、`'ChatAgent' object has no attribute 'last_usage'`；+7 測試 | 完成 |
| 32 | **正式路徑致命缺陷修復**：兩個 client 的 `complete()` 沒有 `system` 參數（見下方缺陷 #7）。OpenAI 相容串流：SSE 解析、tool call delta 組裝、`stream_options.include_usage`，400 時退回不帶 `stream_options` 重試一次。RED：`TypeError: complete() got an unexpected keyword argument 'system'`、`'OpenAIClient' object has no attribute 'stream'`；+4 +8 測試 | 完成 |
| 33 | Anthropic 串流：`content_block_delta` 文字與 `input_json_delta` 參數片段、`message_start` / `message_delta` 用量；`Usage.first_latency` / `generation` 與統計列的「首字」「生成階段 tokens/s」（與第 32 輪同一組測試） | 完成 |
| 34 | README、項目表、memory 同步 | 完成 |

第五階段合計 **+32 測試**，全套 **777 passed**，coverage **97%**（2262 statements / 578 branches）。

### 用量與串流設計要點

- 已用 token 優先取上游 usage（本身就含 system、歷史、記憶與工具定義）；上游沒給或給得不完整才用無依賴估算器，並標「估」
- 估算器計入工具定義（名稱、描述、schema）、tool call 參數與 tool result；刻意偏高，寧願高估上下文用量
- 多輪工具呼叫：上下文已用以最後一輪為準，輸出與耗時為各輪總和；首字延遲取第一輪
- tokens/s 一律顯示：串流時為生成階段速率（扣除首字延遲），非串流時為端到端速率；這是平均值，不是瞬時速率
- agent 只要 LLM 物件有 `stream()` 就走串流，否則退回 `complete()`；側寫與補丁產生仍走非串流
- 連線錯誤與 HTTP 錯誤在串流、非串流共用同一套遮蔽與 `LLMError(status=…)`
- 測試自身缺陷：`test_ctx.py` 的 `handler()` 自建 router 與另一個 FakeService，斷言對象從未被接上 → 改為傳入同一個 service；`test_system_prompt.py` 的 agent 測試餵一般 JSON，改走串流後讀不到 → 改餵 SSE

## 第六階段：發佈至 GitHub（需求：「把這個項目丟上github」）

追問結論：repo 可見性 **Public**；`agent/` 目錄 **一併提交**。非程式碼變更，無新增 AC。

| 輪 | 任務 | 狀態 |
| --- | --- | --- |
| 35 | 發佈前檢查：`git ls-files --others --exclude-standard` 共 93 檔；嚴格機密 pattern 零命中（寬鬆命中的 6 筆全為佔位值）；`git check-ignore` 確認 `.venv`、`data`、`.coverage` 被忽略；全套 **777 passed**。提交前把 local `user.name` / `user.email` unset（落回使用者全域身分，避開 sisyphus）；`master` → `main`；依模組依賴順序拆成 **23 個原子提交**（測試與實作同提交）；`gh repo create tg-ai-chater --public --source . --push` → `https://github.com/s12ryt/tg-ai-chater` | 完成 |

### 發佈提交順序

設定骨架 → `config` → `db`（schema / repositories / observations） → `llm`（型別與基礎 / 兩個 client） → `core`（auth / errors / mention） → `mcp`（spec+validate / manager+registry+hub） → `skills` → `core`（agent / memory） → `patch`（differ / applier+reloader / author） → `bot`（service / usage+stats / app） → `run.py` + `Dockerfile` → 文件。`test_parser_guard.py` 跨 mcp / skills / patch 三層，掛在 `patch/differ.py` 的提交。

## 第七階段：Docker 映像 CI（需求：「做一個自動編譯docker鏡像的actions」）

追問結論：映像發佈到 **GitHub Container Registry**（`ghcr.io`，用內建 `GITHUB_TOKEN`，不加 secret）；觸發 **push main + `v*` tag + PR**（PR 只建置不推送）；建置前**先跑 pytest**。驗收標準見 question.md 第七階段（AC-20.1~20.9）。

| 輪 | 任務 | 狀態 |
| --- | --- | --- |
| 36 | RED：`tests/test_ci_workflow.py` 7 個結構測試，因工作流檔不存在全部 `FileNotFoundError`。GREEN：`.github/workflows/docker.yml`（75 行，檔頭標註各段行號）。`actionlint` v1.7.12 零錯誤；全套 **784 passed**。提交 `73895a8 ci: build and push docker image to ghcr` 並推送；GitHub Actions run **46176083176** 全綠（test job 31s，784 測試在 Linux runner 通過；docker job 1m35s）；`ghcr.io/s12ryt/tg-ai-chater` 標籤 `main`、`sha-73895a8`，匿名查詢回 200（Public） | 完成 |

### Docker CI 設計要點

- 兩個 job：`test`（checkout → setup-python 3.11 → `pip install -e ".[dev]"` → `python -m pytest`）→ `docker`（`needs: test`），測試不過就不建置
- 權限最小化：頂層 `contents: read`，只有 `docker` job 加 `packages: write`；`test` job 不碰 `secrets`
- PR 閘門：`login` 步驟加 `if: github.event_name != 'pull_request'`，`build-push` 的 `push` 同條件 → PR 絕不登入、絕不推送
- 標籤規則（`docker/metadata-action`，`flavor: latest=false`）：`type=ref,event=branch`（main → `main`）、`type=semver`（`{{version}}` / `{{major.minor}}`）、`type=sha`（`sha-<短雜湊>`）、`type=raw,value=latest` 僅 `github.ref_type == 'tag'` 時啟用
- 快取：`cache-from: type=gha`、`cache-to: type=gha,mode=max`；併發 `docker-${{ github.ref }}` + `cancel-in-progress`，同分支連推只留最新
- action 一律釘主版本：`actions/checkout@v7`、`actions/setup-python@v7`、`docker/setup-buildx-action@v4`、`docker/login-action@v4`、`docker/metadata-action@v6`、`docker/build-push-action@v7`（撰寫時皆為最新主版本，node24）

## 測試揭露並修復的正式程式缺陷


1. `mcp/registry.py`：工具執行失敗訊息未含工具名，LLM 無法自我修正 → 錯誤文字補上 `{name!r}`
2. `skills/injector.py`：所有 skill block 都超預算時連最高分也被丟棄 → 改為最高分必納並裁切至預算
3. `bot/text.py`：`chunk` 切點落在換行字元前，造成後段以 `\n` 起頭 → 切點改為含換行字元
4. `skills/parser.py`：frontmatter 合法但本文全為空白時仍回傳技能，注入時等於空技能 → 新增本文非空檢查（第 19 輪）
5. `skills/loader.py`：`load_from_text` 未做大小檢查，貼上超大文字可直接寫入 DB → 補上 `max_bytes` 參數與檢查（第 19 輪）
6. `core/errors.py`：`not_found` 在無相似候選時省略原因段，破壞三段式固定格式 → 改為輸出「沒有名稱接近的X」（第 18 輪）
7. `llm/openai_client.py`、`anthropic_client.py`：`complete()` 沒有 `system` 參數，但 agent、側寫、補丁都以 `complete(system=…)` 呼叫 → 正式環境每則對話都 `TypeError`，被 `handle()` 的 `except Exception` 吞成「處理訊息時發生未預期的錯誤」，人格、技能、記憶從未送出。單元測試用假 LLM、整合測試不發訊息，765 個測試全綠卻沒揭露 → 兩個 client 的 `complete()` / `stream()` 新增 `system` 關鍵字並併入請求與估算，另加「真實 client（MockTransport）接上 agent」的回歸測試（第 32 輪）

## 測試自身缺陷修正

1. `test_patch_runtime.py` fixture 以 `write_text` 在 Windows 產生 CRLF，git diff 無法匹配 → 改 `write_bytes(b"...\n")`
2. `test_patch_runtime.py` 用 `config.py` 驗證熱重載，與 `RELOAD_REQUIRED` 骨架白名單矛盾 → 改用 `skills/injector.py`
3. `test_bot_app.py` 的 `FakeService.patch_decide` 誤用共用 `_check` 先拋 MANAGE → 改為獨立記錄後拋 APPROVE_PATCH
4. `test_errors.py::test_without_similar_has_no_cause_section` 原斷言「無相似時不得有原因段」與 AC-9.1 三段式固定標籤衝突 → 依 AC-13.8「可新增段落」改為驗證原因段內容（第 18 輪）
5. `test_memory.py` 三處測試未隔離 vibe 門檻，導致 LLM 呼叫次數斷言誤判 → 傳 `vibe_threshold=99` 或改用 `kinds()` 依 system prompt 分類計數（第 22 輪）
6. `test_agent_context.py` 的 skill description 原用單字「貓」，無法命中 injector 的 CJK 二元組比對 → 改為雙字詞「貓咪」（第 23 輪）
7. `test_bot_service.py::FakeAgent.handle` 與 `test_bot_app.py` 的 `on_text` 呼叫缺新參數 → 替身補 `context=` keyword 與 `FakeBot`（第 25 輪回歸）

## 已知例外與剩餘風險

- `mcp/manager.py` 的 `default_connector` 與 `_SdkSession`（真實 MCP SDK 連線路徑）未被測試覆蓋，需真 MCP server，屬 NF-4 允許例外；`McpManager` 的生命週期邏輯本身以替身 100% 覆蓋
- `bot/app.py` 未經真實 Telegram API 驗證，僅以假 Message / CallbackQuery 驗路由與授權
- `run.py` 的 `main()` polling 迴圈未自動測試（需真 bot token）
- 熱重載對已被其他模組 `from x import y` 綁定的符號不生效，屬 Python `importlib.reload` 固有限制；骨架模組已明確回報「需重啟」而非假裝生效
- `core/profile.py` 兩條分支（LLM 回空字串時的提早返回）未覆蓋，coverage 91%
- 群組旁觀會對每則訊息寫入一筆 observation，長期在高流量群組需人工清理（`clear_observations` 已提供，尚未接 TG 指令）
- Docker CI 僅 `push main` 事件實際跑過（run 46176083176）；`v*` tag（semver 標籤與 `latest`）與 PR（只建置不推送）事件未實際觸發，僅由 `test_ci_workflow.py` 結構測試保證
- `.github/workflows/docker.yml` 檔頭的行號標註由測試驗證，改動行數時須手動同步；每次 push main 都會重建映像（約 2 分鐘）

## 未納入範圍（question.md 已排除）

多模態、計費配額、Web 後台、MCP 線上 registry 搜尋、任意 Python 可執行 Skill（避免 RCE）、**表情包（使用者明示「我再想一下」，暫緩）**

## 第八階段：群組無反應根因修復（第 37 輪）

使用者四句原話：
1. 「接手這個項目並查看為什麼在群裡@機器人沒反應」
2. 「那個群組是私人群 普通bot好像回覆不了所以會產生沒有回覆的樣子」
3. 「還有不管在私聊還是在群聊都沒有使用"回覆"正確回覆用戶」
4. 「還要有那個"輸入中...."的狀態」

### 調查方法
先用真實 aiogram 型別與真實 `Dispatcher.feed_update()` 建端到端測試排除邏輯層，再由使用者提供的執行 log 定位真凶。

排除的假設：`classify_message` mention 比對失效（真實型別含 emoji UTF-16 錯位全綠）、`allowed_updates` 漏掉 message（`resolve_used_update_types()` 確含 message）、Forum 子話題落錯 thread（aiogram `answer()` 自動帶 `message_thread_id`）、webhook 佔用（log 顯示 polling 正常、全程無 409）、privacy mode 為主因（ambient 旁觀訊息有正常流入）。

### 真凶（全在程式內，由 log 定位）
`Update id=877821261 is not handled. Duration 0 ms`（未匹配就靜默丟棄）與 `Duration 65168 ms`（慢模型全程零回饋）。

### 六項修復
1. 圖文 caption 被靜默丟棄 → `core/mention.py` 新增純函式 `body_of()`；`classify_message` 改讀 `caption` / `caption_entities`；handler filter 由 `F.text` 改為 `F.text | F.caption`
2. 慢模型全程無回饋 → `bot/app.py` 新增 `_thinking()` async context manager，呼叫模型前先 await 送一次 `sendChatAction("typing")`，再起每 4 秒刷新的心跳 task；任何例外只留 log 不中斷回覆
3. 未匹配 update 靜默丟棄 → 新增 `bot/unknown.py`（`kind_of()` / `explain()`）與無 filter 的 `on_other` fallback handler；留下可查的 log，被 @ 時說明讀不了，群裡沒 @ 保持安靜
4. 私人群組限制發言讓 handler 整個爆掉 → `_send()` 成為唯一發送出口，`TelegramAPIError` 只留 log 並回 False
5. 沒用 Telegram「回覆」串起發問者 → `_reply()` 第一段 `quote=True` 走 `message.reply`，原訊息被刪自動降級 `answer`
6. 移除 `aiogram.utils.chat_action.ChatActionSender` 相依（假 bot 下 `__aexit__` 永遠等不到 `_closed_event`，測試 hang 300 秒）

### 新增診斷能力
`bot/doctor.py`（`BotFacts` / `diagnose()` / `report()`，純邏輯三段式中文報告）與 `bot/probe.py`（`collect_facts()` / `prepare()`，讀 getMe 與 getWebhookInfo、自動 `delete_webhook(drop_pending_updates=True)`），已接進 `run.py` 啟動流程，開機必印一行自檢結果。

### 測試
新增 7 檔 63 項；修正 37 項因新簽名崩掉的舊測試假替身。全套 **847 passed**（原基線 784）。

### 本輪新增的剩餘風險
- 六項修復皆以真實 aiogram 型別 + 真實 Dispatcher 驗證，但仍未對真實 Telegram 伺服器發送訊息
- privacy mode 與私人群組發言權限屬平台設定，程式只能診斷與提示，無法自行修正

## 第九階段：拉群守門（第 38 輪）

使用者需求原話：「還有只能由管理員拉群 檢測是否由設定的管理員id拉群否則自動退出」

### 三項邊界決策（以 question 工具確認，使用者皆選推薦方案）

1. `ADMIN_IDS` 空白或忘記設定時一律退出（fail-closed，與 `core/auth.py` 的 `can()` 同原則）
2. 退出前先在群裡留一句三段式說明，讓拉的人知道要找管理員；沒發言權時只寫 log，不影響退出
3. 只檢查「被拉進群的那一刻」，已在群內的舊群不動（Telegram Bot API 沒有「列出我在哪些群」的端點，掃舊群做不到可靠實作）

### 實作

- 新增 `src/tgbot/bot/gate.py`（純函式、無 aiogram 相依）：`joined(old_status, new_status, chat_type)` 判斷是否「從群外變成群內」且非私聊、`allowed(user_id, admin_ids)` fail-closed 名單判定、`refusal()` 走 `detail()` 三段式
- `src/tgbot/bot/service.py` 新增同步方法 `may_join(user_id)`，讓 handler 不必碰 `_settings` 私有屬性
- `src/tgbot/bot/app.py` 新增 `@router.my_chat_member()` 的 `on_membership`：`joined()` 把關 → `service.may_join()` 判定 → `log.warning(_UNINVITED, ...)` → 兩個獨立的 `with suppress(Exception)` 分別包 `send_message` 與 `leave_chat`，確保發訊息失敗絕不阻止退出
- 新常數 `_UNINVITED = "chat=%s 由非管理員 user=%s 拉進來，已自動退出。"`
- 不需改 `run.py`：aiogram 的 `resolve_used_update_types()` 會自動把已註冊的 `my_chat_member` 加進 allowed_updates

### 關鍵陷阱（已由測試守門）

私聊被使用者封鎖再解除封鎖也會送來 `my_chat_member`，而且正好是 `kicked` → `member`。若 `joined()` 不排除 `private`，機器人會去 `leave_chat` 私聊。`tests/test_gate.py` 與 `tests/test_join_guard.py` 各有一項專門守這個案例。

### 測試

新增 `tests/test_gate.py` 15 項（純函式）與 `tests/test_join_guard.py` 12 項（真實 `ChatMemberUpdated` + `Dispatcher.feed_update()` 端到端，含 `LeaveChat` 與 `SendMessage` 攔截）。全套 **874 passed**（基線 847 + 27）。

### 剩餘風險

- `leave_chat` 的真實行為未對正式 Telegram API 驗證，僅以假 session 攔截 `LeaveChat` 方法物件確認有送出
- 頻道（channel）的 `my_chat_member` 未在真實環境觸發過，僅以建構事件驗證走同一條守門邏輯

## 第十階段：群聊說話者身分（第 39 輪）

使用者需求原話：「在群聊中好像有"記憶混亂"的情形,具體就是不知道哪個用戶是哪個用戶」

### 診斷：三個缺陷疊加

**缺陷 A（主因）**：`core/agent.py:handle()` 把群裡所有人的發言全寫成無名的 `role="user"`。LLM 看到一串連續的 `user:` 訊息，根本分不出是不同人。實際症狀：A 說「我叫小明」、B 接著問「我是誰」，模型回「你是小明」。`handle()` 的簽名當時連 user_id / name 參數都沒有。

**缺陷 B**：`core/memory.py` 的 `TITLES` 四個標題寫「關於這位使用者」而不是名字，且 `context_for` 最後一塊「最近說過」用無名的 `transcript(rows)`。就算歷史帶了名字，注入的側寫也對不上是誰。

**缺陷 C**：`core/profile.py:refresh_person` 的 LLM 輸入用 `transcript(rows)`（無名），`PERSON_SYSTEM` 也沒要求寫出名字，所以產出的個人側寫本身不含名字。對照 `refresh_vibe` 本來就用 `transcript(rows, with_name=True)`，是正確的。

### 實作

- 新增 `src/tgbot/core/speaker.py`（純函式、無 DB 無 aiogram 相依）：`stamp(name, user_id)` 組身分戳記（皆空回 None、名字會 trim）、`name_of(payload)` 取名（非 dict / 非字串一律降級為空字串）、`voiced(role, content, payload)` 只替 `role == "user"` 且有名字的發言冠上 `f"{name}：{content}"`
- `core/agent.py:handle()` 加 `speaker: str = ""` / `speaker_id: int | None = None`；`add_message` 傳 `payload=stamp(speaker, speaker_id)`；組 history 時改走 `voiced(r.role, r.content, r.payload)`
- `bot/service.py:chat()` 加第四個位置參數 `name: str = ""`，往下傳 `speaker=name, speaker_id=user_id`；`_context()` 同步加 `name` 並轉給 `context_for`
- `core/memory.py`：`TITLES` 後三個改為 `{who}` 模板，新增 `_ANON = "這位使用者"` 作為沒名字時的退路；`context_for` 加 `name` 參數，最後一塊改 `transcript(rows, with_name=True)`
- `core/profile.py`：`refresh_person` 的 body 改 `transcript(rows, with_name=True)`，`PERSON_SYSTEM` 加一句要求開頭先寫出名字
- `bot/app.py:on_text` 取 `name = _display(message.from_user)` 傳進 `service.chat`（名字本來就拉得到，`_observe` 早就在用，只是對話路徑沒傳下去）

### 關鍵設計決定

1. **不動 DB schema**，沿用 `messages` 表既有的 `payload` 欄位存身分戳記
2. **DB 存原話，不存帶前綴的字串**。前綴只在組 history 給 LLM 的那一刻才加，否則重讀歷史會疊成「小明：小明：…」
3. **assistant 的回覆絕不冠名**，否則模型會以為那是別人說的話
4. **有名字就加前綴，不分私聊或群組**（最少特例；私聊加了反而讓模型叫得出名字）

### 測試

- `tests/test_speaker.py` 18 項（純函式四類別：`TestStamp` / `TestNameOf` / `TestVoiced` / `TestRoundTrip`）
- `tests/test_speaker_identity.py` 13 項（端到端五類別：歷史帶名、兩人不混、無名時行為不變、payload 內容與「存原話不存前綴」、service 接線）
- RED 證據：`TypeError: ChatAgent.handle() got an unexpected keyword argument 'speaker'`（12 failed, 1 passed）
- 全套 **905 passed**（基線 874 + 31）

### 連帶修正

接線改了簽名，十個舊測試替身跟著失效（23 failed）。假 service 補第四個 `name=""` 參數（7 檔），假 agent 補 `**kw` 吸掉 `speaker` / `speaker_id`（3 檔），另外 `test_group_flow.py` 的 `mem.asked` 斷言要加 `"name": ""`。

### 剩餘風險

- 未對真實 Telegram 群組實測多人對話，名字正確性靠 `_display()` 的 `full_name`，使用者改名後舊歷史仍是舊名
- 名字相同的兩個人（Telegram 容許）仍會混淆，`payload` 雖存了 `user_id` 但前綴只用名字
- 冠名前綴會佔用 token，長對話的上下文成本略增，未量測

## 第十一階段：鯨魚娘人設校正（第 40 輪）

使用者原話：「話說鯨魚娘這個形象講話不應該是這個樣子吧 你搜尋一下之後改一下提示詞」

### 搜尋查核出的四個錯誤點

| 項目 | 舊人設（錯） | 社群正式設定（對） | 來源 |
| --- | --- | --- | --- |
| 怎麼稱呼使用者 | 「老闆」、「爸爸」、「金主」 | **「魚片」** | 鉅亨網、知乎、搜狐三個獨立來源一致 |
| 主食 | 「把 token 當飯吃」、「token 來！」 | **愛吃白米飯**（源自「我去吃飯，測完告訴我就行」的梗） | 同上 |
| 最有名的梗 | 完全沒有 | **微肥但死都不承認，不准別人叫她肥** | 萌娘百科、社群二創共識 |
| 性格 | 只有「有點傲嬌、嘴硬」 | 聰明但很懶、**傲嬌又嘴甜**、**黏人**、聽話服從 | 同上 |

舊人設的「老闆／爸爸／金主／token 來」全是自創，不屬於社群設定。

### 查核確認正確、未動的部分

- 外觀：藍色漸變長髮、呆毛、鯨類頭鰭、鯨尾、藍白女僕裝（萌娘百科主流設定）
- 非官方、民間共創、不是看板娘
- 「吃飯積極、幹活隨便、內心戲很多」與 36氪 原文一致

### 補上的起源

原型是 B 站創作者「上善無形」2025 年 6 月的原創角色「溟月」，後成為 DeepSeek 娘化主流。「大肥魚」這稱呼源於識圖烏龍：有人把 DeepSeek 的 logo 發給模型，它沒認出自己，反而把它認成一條大肥魚。

### 實作

`src/tgbot/core/persona.py` 整檔重寫（28 行，唯一常數 `PERSONA`）：新增「兩個不能破的設定」段（魚片、白米飯＋不准說肥）、性格行補齊嘴甜與黏人、刪掉整條幹飯魂、說話方式新增「嘴甜又黏人：願意撒嬌、會順著魚片說好話，但不諂媚，該吐槽還是吐槽」。README 人格列同步更新。

### 測試

`tests/test_persona.py` 新增 `TestCanonLore` 六項（魚片、白米飯、不准說肥、性格完整、溟月出處、自創設定已清除），並從原有 needles 移除 `"token"`。RED 為 6 failed 4 passed。全套 **911 passed**（基線 905 + 6）。

### 剩餘風險

- 「魚片」等設定來自媒體報導與社群共識，非官方文件，未來社群認知可能再變
- 人設是提示詞，實際口吻仍受模型本身影響，未做真人對話觀感驗收

## 第十二階段：詳細 log 與追蹤碼（第 41 輪）

使用者需求原話：「添加在log打印更詳細的東西(請你自己也想一些並列出來給我選),例如當前要回覆的userid,以及記憶載沒載入,或是之前對於這個user有沒有記憶」

### 選擇結果（question 工具）
四組共 17 項全選；隱私尺度取「印 id、名字、內容前 30 字」。驗收標準見 question.md 的 AC-25（25.1 ~ 25.21）。

### 實作（六個單元，皆先 RED 再 GREEN）
- A. `core/trace.py`：`tag()` 6 字元 hex 追蹤碼、`snip()` 裁切前 30 字、`traced()` / `current()` / `prefix()`（ContextVar）；`bot/journal.py`：`heard` / `recalled` / `history` / `modeled` / `answered` 五個純函式；`core/memory.py` 新增 `Recall` 與 `last_recall`，`context_for` 回報載入明細
- B. `bot/app.py`：`@router.message.outer_middleware()` 一處綁追蹤碼（不改任何 handler / service 簽名）；收到 / 完成 / 回覆中斷 / 回覆串降級 / 權限被拒五種 log；既有四條 log 完全不動
- C. `core/speaker.py` 新增 `speakers(rows)`；`core/agent.py` 新增 `last_rounds` / `last_history`、DEBUG 印 system prompt、模型失敗 / 未預期錯誤 / 工具失敗留 WARNING
- D. `bot/service.py`：`recall()`、`_context_limit` 改名公開 `context_limit()`、`chat()` 印記憶 / 歷史 / 模型三行、讀記憶失敗留 WARNING（原本靜默回空字串，是真缺陷）
- E. `core/memory.py`：旁觀寫入 INFO、門檻未達 DEBUG「還差 N 則」、側寫刷新 INFO 帶累積則數 / 游標 / 耗時、失敗 WARNING
- F. `logsetup.py`（新）：`level_of()` 無效值退回 INFO、`setup()`、`summary()` 絕不印 token / api key；`run.py` 改成先 `load_dotenv` 再設定 log（原本 basicConfig 在 load_dotenv 之前，.env 的 LOG_LEVEL 根本讀不到），啟動印設定摘要；`.env.example` 加 `LOG_LEVEL=INFO`

### 設計取捨
- 追蹤碼用 ContextVar 傳遞，不動任何簽名，避免再打爛十幾個測試替身
- 「第幾則 / 差幾則才刷新」走 DEBUG（AC-25.9 平時不吵），INFO 只印誰在哪個群被記下
- core 層只用 `logging.getLogger("tgbot")` + `prefix()`，不 import `bot.journal`（避免反向依賴）

### 測試
新增 9 個測試檔共 121 項；全套 **1032 passed**（舊基線 911）。RED 証據：`ModuleNotFoundError`（trace / journal / logsetup）、`AttributeError: last_recall`、`assert '…' in ''`（app / service / memory / agent 完全沒 log）。

### 過程中踩的坑
同一批 edit 可能在「遺失的一輪」先被套用，而可見的那一輪回報找不到 oldString；照回報重送會疊出重複行（曾疊出兩份常數、兩行 import、兩行啟動摘要）。教訓：edit 回報失敗時先 grep / read 驗証實際檔案，不要重送；插入式 edit 做成冪等（錨點包含會被吃掉的上下文）。

### 剩餘風險
- 未對真實 Telegram 驗証，僅以真實 Dispatcher + 假 session 驗証
- 啟動摘要的 context 上限只反映啟動當下的 DB 設定，之後用 /ctx 改了不會更新該行

## 第十三階段：環境時間與無痕訊息（第 42 輪）

需求（使用者原話）：「添加一個讓llm可以收到部署環境時間的功能(要讓時間可在env控制是使用哪個時區),還有加個隱私功能,訊息最前面戴上"$$dfu"不添加到記憶」
四次澄清後定案：無痕訊息「全靜默,只打印在info的log中」——不送模型、不回覆、messages 與 observations 都不寫。

- AC-26 環境時間：core/clock.py 的 zone() / now_line()；BOT_TZ 收 IANA 名稱，無效退回 UTC + WARNING；格式「現在是 2026-11-29（星期日）14:30，時區 Asia/Taipei (UTC+8)」，半小時時區顯示 UTC+5:30；時間行注入在人設之後、記憶之前
- AC-27 無痕訊息：core/privacy.py 的 hidden()；app.py 的 _vanished() 攔在 on_text 入口，旁觀與被 @ 兩條路徑都靜默；journal.ignored() 只印 chat / user / 追蹤碼
- 新依賴 tzdata：Windows 沒有系統 IANA 時區庫，ZoneInfo("UTC") 會直接炸
- 測試新增 68 項（clock 20、privacy 23、agent_clock 7、privacy_flow 11、config +7），全套 1100 passed
- 自查補洞：BOT_TZ 在 .env 留空會讓 bot_tz 變空字串、時間行整個靜默消失；已改成空白也回 UTC（_optional 只留給需要「設成空=停用」的 PRIVACY_PREFIX）

## 第十四階段：AC-28 群聊回覆歸屬（修「張冠李戴」）

使用者回報：「還是經常有記憶錯亂的問題」。用 question 工具追問，答覆為**張冠李戴**，
場合是「在我簡單聊完後別人問一個你好有一點串到我那個了」。

讀碼定位根因（非猜測）：
- `messages` 按 `chat_id` 存，群裡共用一份歷史（群聊該有的行為，不改）
- `agent.py` 寫 assistant 回覆時 `payload=None`，沒記下回給誰
- `speaker.py` 的 `voiced()` 對非 user 原樣返回，歷史裡機器人每句話都「無主」
- 模型看到 `user: 魚片：…` / `assistant: …` / `user: 小明：你好`，第二行沒有歸屬線索，
  於是別人一開口就順著上一個人的話題接下去

### 做了什麼
- `speaker.py` 新增第 5 個功能 `facing()`（L75）：本輪發話者宣告 + 兩種標記的讀法 + 不要模仿標記
- `speaker.py` 的 `voiced()`（L50）改成三分支：user 冠「名字：」、assistant 冠「（回名字）」、tool 不動
- `agent.py` assistant 寫入帶 `payload=stamp(speaker, speaker_id)`；system 注入順序為
  人設 → 時間行 → 發話者宣告 → 記憶
- 新測試 `tests/test_reply_target.py` 28 項（5 個 class）
- 改掉三條把舊行為釘死的既有斷言：
  `test_speaker.py::TestVoiced::test_assistant_never_gets_prefix`、
  `test_speaker_identity.py::test_assistant_line_is_not_prefixed`、
  `test_speaker_identity.py::test_assistant_payload_stays_empty`
- README 修掉「機器人自己的回覆不冠」這句已過時的描述

### 驗證
- RED：`ImportError: cannot import name 'facing' from 'tgbot.core.speaker'`
- 第一次全套：1 failed（漏掉 `test_speaker.py` 的第三條舊斷言，只跑新測試檔抓不到）
- 最終全套：**1129 passed in 38.59s**，零警告（第十三階段基線 1100，新增 29 項）


## 第十五階段：AC-29 記憶層歸屬（側寫上下文 / 來源群 / 機器人入記錄 / 四段導讀）

起因：使用者說「還是經常有記憶錯亂的問題」，第十四階段修完歷史層的張冠李戴後再問
「那記憶中是不是也可以套用這個更改」。列出五個讀碼確認的缺口讓他選，他選了四項
（未選「無名使用者統一代稱」）。

先確認一件事：記憶層本來就有名字（`observations.name`、`transcript(with_name=True)`、
`PERSON_SYSTEM` 要求開頭寫名字），所以這輪不是補名字，而是補「上下文」與「來源」。

### 29-A 個人側寫帶上下文
- `profile.refresh_person` 新增 keyword-only `around`，body 分成「要側寫的人 / 現有印象 /
  這個人的發言 / 當時的群內對話（只是背景，不要寫進側寫）」
- `PERSON_SYSTEM` 加一句「背景對話只用來理解這個人的話在回應什麼，別人的觀點不可以寫成這個人的」
- `MemoryKeeper._person` 多查一次全群 `recent_observations` 當 around
- 病根：側寫素材原本只有該人自己的話，「對啊我也這麼覺得」會被寫成他自己的主張並固化成側寫

### 29-B 跨群側寫標來源群
- `refresh_global` 的 summary 每條改成 `- 群 {chat_id}：{summary}`
- 沒有群名來源（`ImpressionRow.name` 存的是人名），用 chat_id 最穩定且不需要新查詢

### 29-C 機器人回覆進旁觀記錄
- `MemoryKeeper.observe` 與 `BotService.observe` 各加 keyword-only `profile: bool = True`（不新增函式）
- `service.chat()` 在組 stats_line 之前記一筆：`user_id=0`、name 是「機器人（回某人）」、text 是純回覆
- `speaker.py` 的 `_TO` 改成公開 `TO`，歷史標記與記憶標記只有一處定義
- `service.observe` 預設路徑不傳 profile 鍵（`off = {} if profile else {"profile": False}`），
  既有的四鍵精確比對測試不用改，舊的記憶元件也照樣接得住
- 預期副作用：機器人發言會計入氛圍門檻的 30 則，氛圍刷新變快，這是合理的

### 29-D 記憶四段加導讀
- `memory._GUIDE` 四行，`context_for` 在裁切迴圈跑完後才決定要不要前置
- 放不下就整段不放：不設 clipped、不計入 blocks、放進去才計入 chars

### 驗證
- RED：`ImportError: cannot import name 'TO' from 'tgbot.core.speaker'`、
  `observe() got an unexpected keyword argument 'profile'`（11 failed / 4 passed）
- 新測試：`tests/test_memory_attribution.py` 29 項 + `tests/test_bot_memory.py` 15 項 = 44 項
- 全套 1129 → **1173 passed**，零警告，**既有測試一條都沒改**


## 第十六階段（輪 43）：檔案點名守門（AC-30）

需求（原文）：「不應該遇到什麼文件都跳安裝提示,應當全靜默只有在@機器人並給出相對應正確的文件才能安裝並顯示為什麼不能安裝」

根因：`on_document` 掛在 `F.document` 且排在 `on_text` 前面，任何檔案不分群 / 私聊、有沒有 @ 都直接跑 `file_reject()` 並回覆，
連 caption 裡的 @ 都沒看。Q&A 決策：群組全靜默、私聊直接發＝要安裝；「被點名」沿用 `classify_message()`，不新增第二套判定。

### 實作
- `bot/app.py:on_document` 先跑 `classify_message()`，`is_ambient` → `log.info(_UNASKED, chat_id, trigger.name)` 後 return（不下載、不呼 service、不 observe）
- 新常數 `_UNASKED = "chat=%s 收到沒點名的檔案（%s），沒有回覆。"`（不借「還讀不了」文案，免得排查時誤以為不支援檔案）
- `bot/service.py:START` 最後一句補「群組裡要在訊息中 @我 才會安裝」
- `core/mention.py`、`bot/usage.py:file_reject()` 皆未動（NF-30.1）
- `tests/test_bot_app.py` 的 `TestDocumentRouting.FakeBot` 補 `me()`（測試基建），五條斷言未動
- README：功能表 Skill 列 + 群組行為一條

### 驗證
- RED：`tests/test_document_gate.py` 6 failed / 6 passed（群組無 @ 仍回「不能當作技能安裝」、合法 .md 沒 @ 也被安裝、START 沒有「群組」「@我」）；
  通過的 6 條是被點名 / 私聊的既有行為，用來防止守門擋過頭
- 新測試：`tests/test_document_gate.py` 12 項 4 class（真實 aiogram dispatch，假 session 只需處理 GetMe / GetFile / SendMessage / stream_content）
- 全套 1173 → **1185 passed**，**既有測試一條都沒改**

## 第十七階段（輪 44）：對話 session 隔離（AC-31）

需求（原文）：「現在的上下文管理系統是包含之前所有人的對話,那這樣記憶又有什麼用 改成每個對話單獨session除非是同用戶使用tg的"回覆"回覆bot才採用相同session」

根因：`messages` 只按 `chat_id` 存取，群組裡所有人的對話共用一份歷史，模型看得到全部人的上下文，記憶（impressions）就失去意義。

Q&A 決策：私聊維持連續；群組每則 @ 都是新線；同用戶用「回覆」回 bot 才接續；
他人回覆 bot 給別人的那則 → 「可以接續他回覆的那個訊息，但也就只有那個訊息」。

### 實作
- `core/session.py:resolve()` 純函式：私聊 `("", False)`；同用戶 `(target.session_id, False)`；否則 `(key, target is not None)`
- `db/schema.py`：`messages.session_id TEXT NOT NULL DEFAULT ''`、新表 `bot_messages`（PK chat_id + message_id）、`_add_session()` 幂等遷移 + 索引
- `db/bot_messages.py`：`bind()` 把機器人送出的訊息綁到 session（row_id 當下查詢，不靠 agent 狀態）；`target_of()` 反查
- `db/history.py`：`add_message` / `get_history` 加 `session_id`，裁切只裁同線；`seed()` 以 user 角色引述那一則；`clear_history` 同清綁定
- `core/mention.py`：`Decision.reply_to_bot`（@ 優先於回覆，trigger 不可靠）
- `core/agent.py`：`handle(..., session_id="")`
- `bot/service.py`：`chat(..., session_id="")`、`open_session()`、`anchor()`（失敗只記 log）
- `bot/app.py`：`_send` 加 `out`；`_reply` 回 `(parts, sent)`；`on_text` 先 open_session → chat → 送完 anchor
- 不動 journal 簽名、`context_for`、observations / impressions；群組旁觀仍只寫 observations（NF-16）

### 驗證
- RED：`tests/test_session.py` 收集即 `ModuleNotFoundError: No module named 'tgbot.core.session'`
- 新測試 43 項 10 class；過程中修了兩個自己挖的坑：`seed()` SQL 把 `'?'` 寫成字串字面量（bindings 數量不符）、
  一條測試用 async generator 推導式解包（改成 list 推導式）
- 全套 1185 → **1228 passed**（42s）；既有測試只動假物件（7 個假 service + 1 個 lambda 補 `**kw` / no-op 方法），斷言一條都沒改

### 剩餘風險
- 機器人重啟前送出的舊訊息沒有綁定，回覆那些訊息會當成新線（優雅失效，不報錯）
- 回覆「分段回覆」的第 2 段以後：所有段都有綁定，可接續

## 第十八階段（輪 45）：AC-26 ～ AC-31 提交並推送 GitHub

需求（原文）：「把更新都丟上github」

### 實作
- 盤點 42 檔（29 修改 + 13 新增）；機密掃描零命中；`pytest tests/ -q` 全綠
- 依相依順序建立 9 個原子提交（clock → privacy → db session → 回覆對象 → 記憶歸屬 → agent 接線 → bot 路由 → 整合測試 → 文件），雜湊見 `memory.md`「git 設定」
- `git push origin main`（純新提交，無 force）

### 驗證
- 每個提交後 `git log -1 --oneline` 對齊計畫；提交後 `git status` 乾淨
- 提交訊息單行、SEMANTIC + 英文，無 Sisyphus footer / Co-authored-by；作者為全域身分 `s12ryt`
