"""啟動自檢：把 Telegram 回報的事實翻成中文三段式診斷（純邏輯，不呼叫 API）。

功能實作位置：
- BotFacts  : 診斷所需的四項事實（username / 群組讀取權 / webhook / 待處理量）
- diagnose(): 依嚴重度排序回傳問題字串，全部正常回空 tuple
- report()  : 把 diagnose 結果組成一段可直接寫進 log 的報告

為什麼需要：群組 @ 沒反應時，程式碼層看不出任何異常，真正的原因幾乎都在
平台設定（webhook 佔用 getUpdates、群組隱私模式、bot 沒有 username），
過去完全不可見。
"""

from __future__ import annotations

from dataclasses import dataclass

from tgbot.core.errors import detail

HEALTHY = "啟動自檢通過"


@dataclass(frozen=True, slots=True)
class BotFacts:
    username: str
    reads_all_group_messages: bool
    webhook_url: str
    pending_updates: int = 0


def _webhook(facts: BotFacts) -> str:
    return detail(
        f"這個 bot 已設定 webhook：{facts.webhook_url}",
        cause=(
            "Telegram 不允許同時用 webhook 與 getUpdates，polling 會一直收到 "
            f"409 Conflict，任何訊息都進不來（目前積壓 {facts.pending_updates} 筆）"
        ),
        fix="呼叫 deleteWebhook 清掉它（本程式啟動時會自動處理），或改用 webhook 模式部署",
    )


def _privacy(_: BotFacts) -> str:
    return detail(
        "群組隱私模式是開啟狀態",
        cause="開啟時 bot 在群組只收到指令、@ 提及自己、以及對自己訊息的回覆，平時閒聊收不到",
        fix="要累積群組印象請到 @BotFather 用 /setprivacy 選 Disable，或把 bot 設為群組管理員",
    )


def _username(_: BotFacts) -> str:
    return detail(
        "這個 bot 沒有 username",
        cause="沒有 username 就無法在群組被 @ 提及，觸發判定永遠不會成立",
        fix="到 @BotFather 用 /setname 之外的 Bot Settings 補上 username 後重啟",
    )


_CHECKS = (
    (lambda f: bool(f.webhook_url.strip()), _webhook),
    (lambda f: not f.username.strip(), _username),
    (lambda f: not f.reads_all_group_messages, _privacy),
)


def diagnose(facts: BotFacts) -> tuple[str, ...]:
    return tuple(build(facts) for hit, build in _CHECKS if hit(facts))


def report(facts: BotFacts) -> str:
    issues = diagnose(facts)
    if not issues:
        return f"{HEALTHY}：@{facts.username} 可正常接收群組訊息"
    return "\n".join((f"啟動自檢發現 {len(issues)} 項異常", *issues))
