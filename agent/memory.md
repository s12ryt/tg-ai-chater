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
- AC-26 ～ AC-31（環境時間、無痕訊息、回覆歸屬、記憶歸屬、檔案守門、session 隔離）一次推送 **9 個原子提交**（純新提交、不改寫歷史）：
  `fdc78a7` clock、`9519de2` privacy prefix、`c684528` db session、`760589c` 回覆對象、`6d76f08` 記憶歸屬、
  `dd215e9` agent 接線、`e470f22` bot 路由、`abdc312` 三個整合測試，文件提交（本筆所在的 commit）收尾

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
- 不要用 `2>&1 | Select-Object -Last N` 跑 pytest：PowerShell 管線緩衝會等全部輸出完成才放行，看起來像卡死（實測 180 秒零輸出）
- `aiogram.utils.chat_action.ChatActionSender` 不可用於有假 Bot 替身的測試：`__aexit__` 的 `await self._closed_event.wait()` 等不到 worker 收尾，整個測試 hang（實測 300 秒超時）。typing 心跳已改為 `bot/app.py` 自寫（先 await 送一次再起每 4 秒的 task）
- 跑 pytest 建議加 `-p no:cacheprovider`；懷疑 hang 時先用小 timeout 取部分輸出判斷卡在第幾項
- `bot/app.py` 的 `_send()` 是唯一發送出口，新增回覆路徑不得直接呼叫 `message.answer()` / `message.reply()`，否則沒發言權時會讓 handler 整個爆掉
- 假 Message 替身必須具備 `reply()`、`is_topic_message`、`message_thread_id`、`chat.id`；假 Bot 替身必須具備 `send_chat_action()`，否則 `guarded()` 會在 `_thinking` 的 `__aenter__` 就炸掉
- 直接呼叫 handler 的舊測試注意簽名：`on_mcp` / `on_skill` / `on_ctx` / `on_patch` 都已多一個 `bot: Bot` 第三參數
- `feed_update()` 未被任何 handler 接走時回傳的是 `aiogram.dispatcher.event.bases.UNHANDLED` sentinel（truthy，不是 None）；驗證「有被接走」要寫 `is not UNHANDLED`
- aiogram 3.34 的 `Poll` 需要 `allows_revoting` / `members_only`，`PollOption` 需要 `persistent_id`，建構測試資料時不可省略
- `agent/` 四份記錄合計約 74KB，更新時用 `Add-Content` 追加，不要讀全文
- aiogram 3.34 建構 `ChatMember` 替身時：`kicked` 狀態（`ChatMemberBanned`）必填 `until_date`；`administrator`（`ChatMemberAdministrator`）必填 13 個欄位（`can_be_edited`、`is_anonymous`、`can_manage_chat`、`can_delete_messages`、`can_manage_video_chats`、`can_restrict_members`、`can_promote_members`、`can_change_info`、`can_invite_users`、`can_post_stories`、`can_edit_stories`、`can_delete_stories`、`can_send_welcome_messages`）。建議傳原始 dict 給 `ChatMemberUpdated.model_validate()` 讓 pydantic 自己挑子型別，並用 `dict.fromkeys(_RIGHTS, False)` 補齊
- 註冊 `@router.my_chat_member()` 後不需改 `run.py`：`Dispatcher.start_polling()` 會呼叫 `resolve_used_update_types()` 自動把 `my_chat_member` 加進 allowed_updates
- 私聊被使用者封鎖再解除封鎖也會送來 `my_chat_member`，而且正好是 `kicked` → `member`。任何「是否被拉進群」的判定都必須先排除 `chat_type == "private"`，否則機器人會去 `leave_chat` 私聊
- `ChatMemberUpdated` 的 `from_user` 欄位在原始 JSON 裡叫 `from`（Python 保留字），建構替身時要用 `"from"` 這個 key；要測 `from_user is None` 得先給假值再 `model_copy(update={"from_user": None})`
- 群組守門的退出動作用兩個獨立的 `with suppress(Exception)` 分別包 `send_message` 與 `leave_chat`，發訊息失敗絕不能阻止退出
- `gate.py` 刻意不依賴 aiogram，判定邏輯才能同時被 `service.py`（純邏輯層）與 `app.py`（aiogram 層）引用
- 群聊「記憶混亂」的真正原因不是記憶層壞掉，而是 `messages` 表的 `role="user"` 不帶身分。LLM 看到連續多則無名 `user:` 訊息會當成同一個人，所以 A 說的事會被答到 B 身上。修法是送進模型前冠上名字，不是加大 context
- `messages.payload`（JSON 欄位）早就存在但從未被 `agent.handle()` 使用，拿來存 `{"name": ..., "user_id": ...}` 不需動 schema。`get_history` 回的 `MessageRow.payload` 已自動 `json.loads`
- **DB 一律存原話，名字前綴只在組 history 的那一刻才加**。若把帶前綴的字串寫進 DB，下一輪重讀會疊成「小明：小明：…」。`tests/test_speaker_identity.py` 的 `TestPayloadStored` 有一項專門守這個
- assistant 的回覆絕不可冠名前綴，否則模型會把自己的話當成別人說的
- `bot/app.py` 的 `_display(user)` helper（`getattr(user, "full_name", "")`）早就存在且 `_observe` 一直在用，名字在 handler 層本來就拉得到。這類「資料其實有、只是沒往下傳」的缺陷，先 grep 既有 helper 再動手
- 改動 `service.chat()` 或 `agent.handle()` 的簽名會打爛大量假替身（本輪 23 failed）。假 service 補 `name=""` 預設參數、假 agent 補 `**kw` 吸掉新 kwargs，是最不動斷言的修法
- 用 `**kw` 收集呼叫參數的假替身（例如 `FakeMemory.context_for(**kw)` 把 kw 存進 `self.asked`），一旦真實呼叫多傳一個參數，斷言的 dict 就要同步加欄位，否則會失敗在「多了一個 key」
- `core/profile.py:transcript(rows, *, with_name=False)` 預設是**不帶名字**的。`refresh_vibe` 用 `with_name=True`、`refresh_person` 原本用預設值，兩者不一致正是個人側寫不含名字的原因
- `core/memory.py` 的 `TITLES` 改成 `{who}` 模板後，要留 `_ANON = "這位使用者"` 作為沒名字時的退路，並用 `raw.format(who=who)` 在迴圈內渲染。改前先 grep 確認無測試檔引用 `TITLES`
- 人設這種「看起來像常識」的內容最容易寫錯：舊 `PERSONA` 裡的「老闆／爸爸／金主／token 來」全是自創，社群正式設定是「魚片」與「白米飯」。涉及既有角色或品牌的文案，動手前先搜尋查核，別憑印象寫
- 查核要找多個獨立來源交叉比對：「魚片」這個稱呼在鉅亨網、知乎、搜狐三個來源都出現才採用
- 改人設前先 grep 測試檔有沒有硬碼舊字串。`tests/test_persona.py` 的 needles 含 `"token"`，整檔重寫後會變成假失敗（本輪有先處理，所以 911 全綠）
- 人設測試用「關鍵字在不在 PERSONA 裡」的方式驗，比驗全文相等好維護：既能守住不能破的設定，又允許行文自由調整
- `PERSONA` 是 `build_system_prompt(base=PERSONA)` 的基底，改它會影響所有對話，但不影響側寫與氛圍摘要（那兩個用 `profile.py` 自己的 system）
- 追蹤碼用 ContextVar（core/trace.py 的 traced / current / prefix）傳遞，不要為了傳追蹤碼去改 handler / service 簽名：改一次簽名就得跟著改十幾個測試假替身
- core 層（memory.py / agent.py）要寫 log 只用 logging.getLogger("tgbot") 加 core.trace.prefix，不可 import bot.journal，否則 core 反向依賴 bot
- core/usage.py 的 Usage.elapsed 單位是「秒」（perf_counter 差值，stats.py 用 completion_tokens / elapsed 算 tokens/s）；log 的毫秒要乘 1000
- aiogram 的 SendMessage 方法物件只有 chat_id，沒有 chat；假 session 回假 Message 時直接用已知的 Chat(id=…)
- write 工具不能覆蓋既有檔（會回 File already exists），既有檔一律用 edit
- 【工具可靠度】同一批 edit 可能在「遺失的一輪」先被套用，而看得到的那一輪回報 Could not find oldString。任何 edit 回報失敗時先 read / grep 驗証實際檔案，不要重送；純插入式 edit 會疊出重複行，追加式寫入（Add-Content）會重複追加。對策：插入式 edit 的 oldString 要包含會被吃掉的上下文（做成冪等），追加前先用 Select-String -Quiet 查標記
- run.py 的 load_dotenv 必須在 logging 設定之前，否則 .env 的 LOG_LEVEL 讀不到
- logging.getLevelName 對未知名稱回字串（"Level XXX"）、對 NOTSET 回 0，兩種都要退回 INFO
- bot/service.py 的 _context_limit 已改名公開為 context_limit()（無測試直接呼叫舊名，安全改名）
- 「還差幾則才刷新側寫」走 DEBUG：預設 INFO 下群裡每則旁觀訊息只印一行，不洗版

- 【第十三階段】Windows 與精簡 Linux 映像沒有系統 IANA 時區庫，ZoneInfo("UTC") 會拋 ZoneInfoNotFoundError（根因是 No module named tzdata）。要把 tzdata 列進 dependencies，模組層再 try/except 退回 datetime.timezone.utc，否則 bot 整個起不來
- ZoneInfo 的 .key 才是時區名稱；退回 timezone.utc 時沒有 .key，印名稱要用 getattr(tz, "key", "UTC")
- 改 system prompt 組裝前先 grep 有沒有測試做「精確相等」比對：tests/test_agent_context.py 與 test_persona.py 都用 llm.seen[0][0] == build_system_prompt(...)，所以 ChatAgent 的 tz 參數必須預設不注入，由 run.py 傳 settings.bot_tz 才生效
- frozen dataclass 加新欄位一定要給預設值，否則所有直接 Settings(...) 的測試全炸（本輪一次打掉 test_auth.py 起的一整串）
- env 的「未設」與「設成空字串」是兩種語義：PRIVACY_PREFIX 設成空要能停用功能，所以不能用 (env.get(k) or default)，要先判斷 is None
- app.py 讀 service 的新屬性用 getattr(service, "privacy_prefix", PREFIX)，既有測試的假服務沒有這個屬性也不會炸
- pyproject 的 asyncio_mode = auto 已處理 async 測試，再寫 pytestmark = pytest.mark.asyncio 會讓同檔的同步測試噴 PytestWarning
- 隱私功能的 log 行必須自己組（journal.ignored），不能借用 heard()：heard() 會印訊息前 30 字，等於把要藏的內容寫進 log

## 第十四階段教訓（AC-28 回覆歸屬）

- 使用者說「記憶錯亂」時先問清是哪一種：張冠李戴 / 無中生有 / 舊資訊卡住 / 跨群串味 /
  自言自語 / 前後矛盾 / 忘東忘西。六種的根因與修法完全不同，問對了才不會改錯地方
- 群聊共用一份歷史時，光給使用者的發言標名字還不夠：**機器人自己的回覆也要標回給誰**，
  否則模型分不出上一句是對誰說的，別人一開口就串話
- 機器人回覆的標記不能也用「名字：」格式，否則模型會把那句當成對方說的話，比不標更糟
- 改行為前先 grep 有沒有既有測試把舊行為釘死了。這次有三條
  （`test_assistant_never_gets_prefix`、`test_assistant_line_is_not_prefixed`、
  `test_assistant_payload_stays_empty`），其中一條在 `test_speaker.py` 而不是
  `test_speaker_identity.py`，只跑新測試檔不會發現，必須跑全套才抓到
- 這類測試不是壞測試，它們精確記錄了當初的設計決策；改的時候要保留原意
  （assistant 不能被當成說話者）而不是直接刪掉
- `payload` 欄位的語義要在 docstring 寫清楚：它記的是「這則訊息關聯的人」，
  user 是說話者、assistant 是回覆對象，同一組鍵名兩種角色才不會讓後人困惑
- system prompt 注入順序固定為 人設 → 時間行 → 發話者宣告 → 記憶；
  宣告放在記憶之前，模型才知道接下來那段側寫是誰的
- README 裡描述舊行為的句子要跟著改。這次「機器人自己的回覆不冠」直接變成錯的


## 第十五階段教訓

- 新增參數前先 grep 有沒有測試在做「kw dict 精確相等」比對：`tests/test_group_flow.py:112` 斷言
  `mem.observed == [{四個鍵}]`，無條件轉傳 `profile=` 就會炸。改成「只在要關閉時才傳」既不動既有測試，
  也讓舊的記憶元件接得住
- 動 `context_for` 的注入內容前必讀 `tests/test_recall.py`：它同時釘死 `blocks` 精確相等、
  `chars == len(text)`、`budget=50` 時 `chars == 50`。所以導讀只能「最後才決定要不要前置」，
  不能從 budget 前扣；而且不可計入 blocks、必須計入 chars
- `tests/test_memory.py::test_titles_are_present` 斷言 `text.startswith("#")`，導讀第一行因此必須用 `#` 開頭
- 假元件缺方法反而安全：其他測試的假 memory 沒有 `observe` 時，`service.observe` 的 try/except
  會把 AttributeError 吞掉回 False，所以 `chat()` 新增的記錄呼叫不會波及它們
- 同一個字串常數被兩層用到就該公開（`speaker.TO`），不要在記憶層再寫一份「（回{name}）」
- 側寫這種會固化的資料，素材缺上下文比缺資料更危險：少一句話只是漏掉，
  誤把別人的主張寫成他的會長期污染之後每一輪對話
- 先讀碼再下結論：使用者說「記憶錯亂」時我原本以為要補名字，讀完發現名字早就有了
  （`observations.name` / `transcript(with_name=True)` / `PERSON_SYSTEM` 要求寫名字），
  真正的洞是素材沒有上下文與來源
- directory-context 附的檔案內容可能是舊快照（這輪看到的 README 少了前兩階段加的章節），
  要確認檔案現狀一律自己 grep 或 read，不要相信注入的快照


## 第十六階段教訓（AC-30 檔案點名守門）

- 掛在附件 filter（`F.document`）的 handler 排在 `on_text` 前面，不會經過那裡的 `classify_message()`；
  任何新增的附件 handler 都必須自己跑一次觸發判定，否則群組裡每個檔案都會被當成對機器人說話
- 被忽略的檔案用 `_UNASKED` 文案，不要借 `_UNREAD`（「還讀不了」）：排查「群裡沒反應」時，
  看到讀不了會誤以為機器人不支援檔案，其實只是沒被點名
- aiogram `Bot.download(doc)` 的假 session 最小需求：`GetFile` 回 `File(file_id, file_unique_id, file_path)`，
  `stream_content(url=...)` yield bytes；不需要實作 `GetUpdates` 或 `DownloadFile` 類請求
- `feed_update` 回傳 handler 的回傳值，正常 return None 時 `None is not UNHANDLED` 成立
- 守門類改動要同時保留「被點名時照常運作」的測試（@ / 回覆機器人 / 私聊），RED 階段這些本來就會通過，
  作用是證明守門沒有擋過頭，不是每條新測試都該在 RED 失敗
- 既有假 bot 缺 `me()` 時，改成先呼叫 `bot.me()` 的 handler 會直接 AttributeError；
  補方法屬於測試基建，不算放寬斷言

## 第十七階段寫入 / 修改紀錄（AC-31 對話 session 隔離）

寫入（新建）：
- `src/tgbot/core/session.py`（resolve）
- `src/tgbot/db/bot_messages.py`（bind / target_of）
- `tests/test_session.py`（43 項 10 class）

修改：
- `src/tgbot/db/models.py`、`db/schema.py`、`db/history.py`、`core/mention.py`、`core/agent.py`、`bot/service.py`、`bot/app.py`
- `agent/question.md`（追加第十七階段 AC-31）
- 測試假物件（斷言未動）：`tests/test_app_log.py`、`test_bot_app.py`、`test_dispatch_real.py`、`test_group_flow.py`、`test_media_caption.py`、`test_privacy_flow.py`、`test_typing_hint.py`

## 第十七階段教訓（AC-31）

- SQLite SQL 裡 `'?'`（加引號）是字串字面量不是佔位符；`seed()` 第一次就踩到 `Incorrect number of bindings supplied`，要寫裸 `?`
- 舊庫遷移的索引不能放 DDL：`CREATE INDEX ... ON messages(session_id, ...)` 在還沒 ALTER 的舊庫上會直接炸；
  改由 `_add_session()` 先 `PRAGMA table_info` 查欄位、沒有才 ALTER，再建索引（幂等）
- 種子必須是 **user 角色**：Anthropic API 要求對話第一則是 user，兩個 client 都沒有防護；引述 bot 的話時寫成
  「我回覆的是機器人這則訊息：「…」」的 user 訊息，payload 給 NULL 讓 `voiced()` 不加名字前綴
- `trigger is REPLY` ≠ `reply_to_bot`：`classify()` 有 @ 時優先回 MENTION，但此時使用者可能同時在回覆 bot；
  session 判定要看 `Decision.reply_to_bot`，不能看 trigger
- `_send()` 回傳型別不能動（`on_patch` 與多個測試靠 bool 判成敗、「分=N段」log 靠 `_reply` 的段數）；
  要拿到送出的訊息物件就加 `out: list` 參數蒐集，回傳仍是 bool
- 走 `on_text` 文字分支的假 service 現在必須有 `open_session()` / `anchor()`，且 `chat()` 要能收 `session_id=` kwarg；
  假 `reply()` / `answer()` 回 None 沒關係（`_send` 跳過 None 不 append），此時 `anchor` 收到空清單就不綁
- `bot_messages.row_id` 由 `bind()` 當下查詢該 session 最後一則 assistant 列，**不要**在 agent 實例上記 `last_row`：
  同一個 `ChatAgent` 被多個 chat 並發共用，實例狀態會把 A 的回覆種進 B 的線
- LLM 失敗那輪不寫 assistant 列，`bind()` 會指到同線較舊的回覆（他人回覆該則時引到舊答案而非錯誤訊息），無害、不處理
- pytest 不要接 `2>&1 | Select-Object -Last N`：總數行會被緩衝吃掉，看起來像卡死
- 非同步函式不能放在 generator expression 裡直接解包（`TypeError: cannot unpack non-iterable async_generator object`），改用 list 推導式

## 第十八階段寫入 / 修改紀錄（AC-26 ～ AC-31 提交並推送 GitHub）

需求（原文）：「把更新都丟上github」

操作（git，不含程式碼改動）：
- 提交前：`pytest tests/ -q` 全綠（約 1231 項）；機密掃描（Telegram token / `sk-` / API_KEY 格式）對 diff 與 src、tests、agent 零命中；
  工作區無 `.env`，`.env.example` 只有 `BOT_TZ` / `PRIVACY_PREFIX` 佔位值
- 盤點 42 檔（29 修改 + 13 新增），依相依順序拆成 9 個原子提交（雜湊見「git 設定」），提交後 `git push origin main`
- 本階段只寫入 `agent/memory.md`、`agent/deep_todos.md`（本節），隨文件提交一併推送

## 第十八階段教訓（提交切分）

- 共用檔（`core/agent.py`、`bot/app.py`、`bot/service.py`、`config.py`、`.env.example`）各自同時含多個功能的 hunk；
  非互動式環境不手刻 patch 做 hunk 拆分（`git apply --cached` 出錯代價高），整檔歸入「所有相依都已提交」的那個 commit，
  共用檔因此決定提交順序：clock / privacy / speaker / db → agent 接線 → app / service → 全棧整合測試
- `app.py` 同時 import `journal.ignored`、`core.privacy`、`mention.Decision.reply_to_bot`、`service.open_session`，
  這些被依賴方必須排在 `app.py` 之前，否則該 commit 的樹會 import 失敗
- `git status` 不要接 `Select-Object -First N`：untracked 清單會被截斷，以為只剩文件；要用 `git -c core.quotepath=false status --porcelain -uall`
- 動手前先確認提交身分（`git config user.name` / `user.email`）：落回全域身分 `s12ryt` 才符合「禁止 Sisyphus 身分」的要求
