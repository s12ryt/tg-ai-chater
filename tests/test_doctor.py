"""啟動自檢的純邏輯診斷（RED）。

功能實作位置：
1. TestWebhook   L25  webhook 佔用 → 最高優先、明確指出 polling 收不到訊息
2. TestPrivacy   L55  群組隱私模式 → 說明只收 @ 與回覆、給 BotFather 修法
3. TestUsername  L80  沒有 username → @ 提及無法判定
4. TestReport    L100 report() 三段式格式、全部正常時的通過訊息、排序
"""

from __future__ import annotations

from tgbot.bot.doctor import BotFacts, diagnose, report


def facts(**kw) -> BotFacts:
    base = dict(username="cute_ai_bot", reads_all_group_messages=True, webhook_url="", pending_updates=0)
    base.update(kw)
    return BotFacts(**base)


class TestWebhook:
    def test_webhook_set_is_reported(self):
        issues = diagnose(facts(webhook_url="https://example.com/hook"))
        assert len(issues) == 1
        assert "webhook" in issues[0].lower()

    def test_webhook_issue_is_three_part(self):
        text = diagnose(facts(webhook_url="https://example.com/hook"))[0]
        assert text.startswith("問題：")
        assert "原因：" in text and "怎麼修：" in text

    def test_webhook_url_included(self):
        text = diagnose(facts(webhook_url="https://example.com/hook"))[0]
        assert "https://example.com/hook" in text

    def test_pending_updates_mentioned(self):
        text = diagnose(facts(webhook_url="https://x.dev/h", pending_updates=12))[0]
        assert "12" in text

    def test_no_webhook_no_issue(self):
        assert diagnose(facts()) == ()


class TestPrivacy:
    def test_privacy_on_is_reported(self):
        issues = diagnose(facts(reads_all_group_messages=False))
        assert len(issues) == 1
        assert "隱私" in issues[0]

    def test_privacy_fix_points_to_botfather(self):
        text = diagnose(facts(reads_all_group_messages=False))[0]
        assert "BotFather" in text
        assert "/setprivacy" in text

    def test_privacy_explains_mention_still_works(self):
        text = diagnose(facts(reads_all_group_messages=False))[0]
        assert "@" in text and "回覆" in text

    def test_privacy_off_no_issue(self):
        assert diagnose(facts(reads_all_group_messages=True)) == ()


class TestUsername:
    def test_missing_username_is_reported(self):
        issues = diagnose(facts(username=""))
        assert len(issues) == 1
        assert "username" in issues[0].lower()

    def test_blank_username_counts_as_missing(self):
        assert diagnose(facts(username="   ")) != ()

    def test_username_issue_is_three_part(self):
        text = diagnose(facts(username=""))[0]
        assert text.startswith("問題：") and "怎麼修：" in text


class TestReport:
    def test_healthy_report(self):
        text = report(facts())
        assert "自檢通過" in text
        assert "cute_ai_bot" in text

    def test_report_lists_every_issue(self):
        text = report(facts(username="", reads_all_group_messages=False, webhook_url="https://x/h"))
        assert text.count("問題：") == 3

    def test_webhook_ranks_first(self):
        issues = diagnose(facts(username="", reads_all_group_messages=False, webhook_url="https://x/h"))
        assert "webhook" in issues[0].lower()

    def test_report_is_single_string(self):
        assert isinstance(report(facts(webhook_url="https://x/h")), str)
