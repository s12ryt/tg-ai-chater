# memory

本檔記錄對專案的讀取 / 寫入 / 刪除操作與環境事實。

## 環境事實

- 工作目錄：`F:\Project\bot\tg-ai-chater`（初始為空目錄；已 `git init` 並發佈至 GitHub，見「git 設定」）
- Platform：win32 / PowerShell 7
- Python：3.11.9
- venv：`.\.venv\Scripts\python.exe`
- 實測版本：aiogram 3.34.0、pytest 9.2.0、mcp SDK 已安裝
- git：2.53.0.windows.1
- 固定測試指令：`[Console]::OutputEncoding = [Text.Encoding]::UTF8; .\.venv\Scripts\python.exe -m pytest tests/`

## 寫入紀錄

### 設定與文件
- `pyproject.toml`（含 `pythonpath=["src"]`、`asyncio_mode="auto"`、coverage 設定）
- `.env.example`、`.gitignore`、`Dockerfile`、`README.md`、`run.py`
- `.github/workflows/docker.yml`（第七階段：Docker 映像 CI，pytest 關卡 → 建置 → 推 GHCR）
- `agent/question.md`（驗收標準）、`agent/項目表.md`、`agent/deep_todos.md`、`agent/memory.md`

### 原碼（`src/tgbot/`）
`__init__.py`、`config.py`
`core/`：`__init__.py`、`auth.py`、`agent.py`、`errors.py`、`mention.py`、`memory.py`、`profile.py`、`persona.py`、`usage.py`
`db/`：`__init__.py`、`models.py`、`schema.py`、`conn.py`、`history.py`、`servers.py`、`skills.py`、`patches.py`、`observations.py`、`impressions.py`、`settings.py`
`llm/`：`__init__.py`、`types.py`、`base.py`、`openai_client.py`、`anthropic_client.py`、`factory.py`、`tokens.py`、`sse.py`
`mcp/`：`__init__.py`、`spec.py`、`validate.py`、`manager.py`、`registry.py`、`hub.py`
`skills/`：`__init__.py`、`parser.py`、`loader.py`、`injector.py`
`patch/`：`__init__.py`、`differ.py`、`vcs.py`、`applier.py`、`author.py`、`reloader.py`
`bot/`：`__init__.py`、`text.py`、`usage.py`、`service.py`、`app.py`、`stats.py`

### 測試（`tests/`）
第一階段：`test_config.py`、`test_db.py`、`test_llm.py`、`test_auth.py`、`test_mcp_spec.py`、`test_mcp_runtime.py`、`test_skills.py`、`test_patch_differ.py`、`test_patch_runtime.py`、`test_patch_author.py`、`test_agent.py`、`test_bot_service.py`、`test_bot_app.py`、`test_integration.py`
第二階段（防呆）：`test_errors.py`、`test_mcp_validate.py`、`test_mcp_guard.py`、`test_bot_guard.py`、`test_parser_guard.py`
第三階段（群組記憶）：`test_mention.py`、`test_memory_db.py`、`test_memory.py`、`test_agent_context.py`、`test_group_flow.py`
第四階段（人格）：`test_persona.py`
第五階段（用量與串流）：`test_tokens.py`、`test_llm_usage.py`、`test_ctx.py`、`test_stats.py`、`test_system_prompt.py`、`test_stream.py`
第七階段（Docker CI）：`test_ci_workflow.py`

## 修改紀錄（非新建）

| 檔案 | 修改 | 原因 |
| --- | --- | --- |
| `pyproject.toml` | 加入 `pythonpath=["src"]` | 解決 `ModuleNotFoundError: tgbot` |
| `src/tgbot/mcp/registry.py` | 錯誤文字補上工具名 | 測試揭露 LLM 無法自我修正 |
| `src/tgbot/skills/injector.py` | 預算截斷改為最高分必納 | 測試揭露全超預算時 skill 全丟 |
| `src/tgbot/bot/text.py` | `chunk` 切點改為含換行 | 測試揭露後段以 `\n` 起頭 |
| `tests/test_patch_runtime.py` | fixture 改 `write_bytes`；熱重載改用 `skills/injector.py` | Windows CRLF 與骨架白名單衝突 |
| `tests/test_bot_app.py` | `patch_decide` 替身改為獨立記錄 | 替身誤拋 MANAGE 而非 APPROVE_PATCH |
| `src/tgbot/mcp/manager.py` | `McpError` 加 `kind`；新增 `timeout` property | 第17輪：上層需按錯誤種類給修正建議 |
| `src/tgbot/mcp/registry.py` | 全檔改寫：`names`/`schema_of`、呼叫前驗證、三段式 | 第17輪 AC-11 |
| `src/tgbot/core/errors.py` | `not_found` 無相似候選時補原因段 | 第18輪：三段式標籤必須固定出現 |
| `tests/test_errors.py` | 改寫 `test_without_similar_*` 斷言 | 原斷言與 AC-9.1 固定三段式衝突 |
| `src/tgbot/bot/service.py` | 全部錯誤改走 `detail()`，加 `_skill_error`/`_skill_names` | 第18輪 AC-12 |
| `src/tgbot/bot/app.py` | 用法與檔案檢查改呼叫 `usage.py` | 第18輪 AC-12.5 / 12.8 / 12.9 |
| `src/tgbot/mcp/spec.py` | 所有 `SpecError` 改三段式，新增 `_check_name` | 第19輪 AC-13.1 / 13.2 |
| `src/tgbot/skills/parser.py` | 所有錯誤三段式 + `TEMPLATE`；新增本文非空檢查 | 第19輪 AC-13.3 + 缺陷修復 |
| `src/tgbot/skills/loader.py` | 所有錯誤三段式；`load_from_text` 補大小檢查 | 第19輪 AC-13.4 / 13.5 + 缺陷修復 |
| `src/tgbot/patch/differ.py` | 路徑拒絕標明命中規則、diff 錯誤附 `MINIMAL` 範例 | 第19輪 AC-13.6 / 13.7 |
| `src/tgbot/db/schema.py` | 新增 `observations`、`impressions` 兩表（共六表） | 第21輪 AC-15 |
| `src/tgbot/db/models.py` | 新增 `Scope` 列舉與 `ObservationRow`、`ImpressionRow` | 第21輪 AC-15 |
| `src/tgbot/core/agent.py` | `handle()` 新增 `context` keyword，注入於 system prompt 之後 | 第23輪 AC-17.1 |
| `src/tgbot/bot/usage.py` | 新增 `CALLED_WITHOUT_TEXT` 常數 | 第24輪 AC-17.7 |
| `src/tgbot/bot/service.py` | 新增 `memory` 參數、`_context()`、`observe()` | 第24輪 AC-17.3 / 17.4 |
| `src/tgbot/bot/app.py` | `on_text` 改吃 `bot` 參數、走 `classify_message` 分流；新增 `_display`/`_observe` | 第25輪 AC-17.6 |
| `run.py` | `build_stack` 接上 `MemoryKeeper`（budget 取 `skill_inject_budget // 4`） | 第25輪整合 |
| `tests/test_bot_service.py` | `FakeAgent.handle` 補 `context=` keyword 並加斷言 | 第25輪回歸：service 已改傳 context |
| `tests/test_bot_app.py` | `FakeMessage` 補 `chat.type`/`entities`/`reply_to_message`，新增 `FakeBot` | 第25輪回歸：`on_text` 新增 bot 參數 |
| `src/tgbot/core/agent.py` | `handle()` 改以 `PERSONA` 為 system prompt 基底 | 第26輪 AC-18.5 |
| `tests/test_agent_context.py` | 兩條斷言改帶 `base=PERSONA` | 第26輪回歸：預設基底改為人格 |
| `src/tgbot/core/persona.py` | 改寫為鯨魚娘設定（初版誤寫成一條胖魚） | 第27輪：查證大肥魚為 DeepSeek 鯨魚 logo 的網友共創 OC |
| `tests/test_agent_context.py` | 定位點由 `"Telegram"` 改為 `PERSONA` | 第27輪回歸：原字串與舊基底文字耦合，初版人格碰巧含此字才通過 |
| `src/tgbot/llm/tokens.py` | 新建：無依賴估算器、`usage_of`、`fill_usage` | 第28輪 AC-19.1 / 19.2、D17、D19 |
| `src/tgbot/llm/types.py` | `LLMReply` 新增 `prompt_tokens` / `completion_tokens` / `elapsed` / `usage_estimated` | 第28輪 AC-19.1 |
| `src/tgbot/llm/openai_client.py`、`anthropic_client.py` | `parse_reply` 解析上游 usage 與 `elapsed`；`complete` 計時，缺 usage 時改用估算 | 第28輪 AC-19.1、D17 |
| `tests/test_tokens.py`、`tests/test_llm_usage.py` | 新建 | 第28輪 AC-19.1 / 19.2 |
| `src/tgbot/db/schema.py`、`src/tgbot/db/settings.py` | 第七張表 `bot_settings`；新建 settings 模組 | 第30輪 AC-19.3 |
| `src/tgbot/bot/service.py`、`bot/app.py`、`bot/usage.py` | `ctx_show` / `ctx_set`、`on_ctx`、`ctx` 用法；`chat()` 附統計列 | 第30、31輪 AC-19.4 / 19.5 |
| `src/tgbot/core/usage.py`、`src/tgbot/bot/stats.py` | 新建：用量累計與統計列 | 第31輪 AC-19.5 / 19.6 |
| `src/tgbot/llm/openai_client.py`、`anthropic_client.py` | **修復**：`complete()` / `stream()` 新增 `system` 關鍵字（原先缺少，正式路徑每則對話都失敗）；新增串流 | 第32、33輪 AC-19.7 |
| `src/tgbot/llm/sse.py` | 新建：SSE 解析、tool call delta 組裝、串流請求 | 第32輪 D20 |
| `src/tgbot/llm/types.py`、`llm/base.py` | `LLMReply.first_latency`、`LLMError.status`；`BaseClient._check` 取代抽象 `complete` | 第32、33輪 |
| `src/tgbot/core/agent.py` | `_converse` 改為優先呼叫 `stream()`；`last_usage` | 第31、32輪 |
| `tests/test_ctx.py`、`test_stats.py`、`test_system_prompt.py`、`test_stream.py` | 新建 | 第30~33輪 AC-19 |
| `agent/memory.md`、`項目表.md`、`deep_todos.md` | 補上 GitHub 發佈紀錄 | 第35輪：發佈至 GitHub |
| `agent/question.md`、`agent/memory.md`、`項目表.md`、`deep_todos.md` | 補上 Docker 映像 CI 紀錄（question.md 第七階段 AC-20 / D22~D28） | 第36輪：Docker 映像 CI |

## 刪除紀錄

無。

## git 設定

- 已 `git init`；首次提交前以 `git symbolic-ref HEAD refs/heads/main` 把未誕生的 `master` 改名為 **`main`**
- local config：`core.autocrlf=false`（保留）；原先覆蓋身分的 `user.name` / `user.email` 已 **unset**，落回全域身分（GitHub 帳號 `s12ryt`），commit 歸屬使用者本人
- 刻意避開 `sisyphus-dev-ai` / `sisyphus@mengmota.com` 身分（使用者明確禁止），也不加 Sisyphus footer / Co-authored-by
- 首次提交拆成 **23 個原子提交**（SEMANTIC + 英文，`feat(scope): …`），測試與實作同提交、依依賴順序（設定 → db → llm → core → mcp → skills → patch → bot → 入口 → 文件）
- 遠端：`origin` → `https://github.com/s12ryt/tg-ai-chater`（**Public**，使用者確認）；`agent/` 目錄一併納入版控（使用者確認）
- `.env`、`data/`、`.venv/`、`skills_store/` 由 `.gitignore` 排除；發佈前機密掃描零命中（`.env.example` 與測試中的 token 皆為佔位值）
- 第 24 個提交 `73895a8 ci: build and push docker image to ghcr`（`.github/workflows/docker.yml` + `tests/test_ci_workflow.py` 同提交）；推送後 GitHub Actions run **46176083176** 全綠（test job 31s：784 個測試在 Linux runner 通過；docker job 1m35s）
- 文件提交觸發的第二次 run **46176501654** 同樣全綠（test 32s；快取命中後 docker job 僅 23s，首次為 1m35s）
- 映像：`ghcr.io/s12ryt/tg-ai-chater`；每次 push main 新增 `sha-<短雜湊>` 標籤並把 `main` 指向最新映像（首批為 `sha-73895a8`、`sha-99f0b72`）；匿名 token 查 `/v2/s12ryt/tg-ai-chater/tags/list` 回 200 → 套件繼承 repo 的 Public，可匿名 `docker pull`
- 工作流無 `paths-ignore`，`agent/` 的文件提交也會觸發重建並覆蓋 `main` 標籤（文件提交本身不改程式碼，重建結果相同）

## 注意事項

- `Settings` 為 frozen slots dataclass，測試若需注入非法 provider 須用 `object.__setattr__`
- `tests/test_patch_runtime.py::TestPytestRunner` 會在 tmp repo 實際跑 pytest，單檔約 33 秒，是全套耗時主因
- `patch/reloader.py` 的 `RELOAD_REQUIRED` 白名單包含 `run.py`、`src/tgbot/config.py`、`src/tgbot/bot/app.py`，修改這些檔案只會回報「需重啟」
- 新增防呆訊息時一律呼叫 `core/errors.py:detail()`，不得自行拼接「問題／原因／怎麼修」字串（NF-8）
- `core/errors.py:CUTOFF=0.75` 不可調低：工具限定名共用 `mcp__<server>__` 前綴，門檻過低會把整個 server 的工具都判為相似
- `mcp/spec.py` 與 `skills/*` 已 import `core/errors`，新增跨層 import 時注意不要造成循環（`core/errors` 不得 import 任何業務模組）
- 群組旁觀訊息只寫 `observations` 表，**絕不可寫入 `messages` 對話歷史表**（NF-16，`test_group_flow.py` 有守門測試）
- `core/mention.py:classify()` 必須維持純函式：不得呼叫 TG API、不得讀 DB，所有輸入由 `classify_message()` 攤平後傳入
- 寫 `test_memory.py` 新測試時務必隔離 vibe 門檻（傳 `vibe_threshold=99`）或改用 `kinds()` 分類計數，否則 LLM 呼叫次數斷言會被群氛圍摘要污染
- skill description 測試用詞需至少兩個中文字，`skills/injector.py` 以 CJK 二元組比對，單字無法命中
- `llm/*` 的對外介面（`complete(system=…)`、`stream(system=…)`）由 agent、側寫、補丁共用；改簽名時必須跑 `tests/test_system_prompt.py`（真實 client + MockTransport 接上 agent），假 LLM 抓不到簽名不一致
- 串流以 `stream_options.include_usage` 取精準用量；上游 400 時自動退回不帶 `stream_options` 重試，該次用量標「估」
- 上下文總量存在 `bot_settings.context_limit`，由管理員 `/ctx set <N>` 設定；未設定時統計列顯示「未設定」
- 本機沒有 `docker` 指令：工作流語法以 `actionlint`（repo 根目錄）驗證，真實建置結果看 GitHub Actions run
- `.github/workflows/docker.yml` 檔頭的行號標註由 `test_ci_workflow.py` 驗證（AC-20.9），改動行數時須同步更新檔頭
- `pyproject.toml` 的 addopts 已含 `-q`，指令列不要再加 `-q`（會變 `-qq` 而不印摘要行）
