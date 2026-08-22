import unittest

from market_sdk.quality import reconcile, format_amount_cn
from market_sdk.models import MarketSnapshot, Indicator
from market_sdk.summarizer import Summary


class TestQuality(unittest.TestCase):
    def test_reconcile_high(self):
        ind = reconcile(
            "test", "测试",
            [
                {"source": "a", "value": 100.0},
                {"source": "b", "value": 100.1},
            ],
            tolerance=0.01,
        )
        self.assertEqual(ind.quality, "high")
        self.assertAlmostEqual(ind.value, 100.05, places=2)

    def test_reconcile_single_medium(self):
        ind = reconcile("test", "测试", [{"source": "a", "value": 100}])
        self.assertEqual(ind.quality, "medium")

    def test_reconcile_conflict(self):
        ind = reconcile(
            "test", "测试",
            [
                {"source": "a", "value": 100},
                {"source": "b", "value": 200},
            ],
            tolerance=0.01,
        )
        self.assertEqual(ind.quality, "conflict")

    def test_format_amount(self):
        self.assertEqual(format_amount_cn(1.5e12), "1.50万亿")
        self.assertEqual(format_amount_cn(2.3e8), "2.30亿")
        self.assertEqual(format_amount_cn(-5.6e4), "-5.60万")


class TestSummary(unittest.TestCase):
    def test_summary_text_with_empty(self):
        snap = MarketSnapshot(
            date="20260822",
            generated_at="2026-08-22 10:00:00",
            indicators={
                "a_shanghai": Indicator(
                    key="a_shanghai", name="上证指数", value=3245.12,
                    unit="点", change_pct=0.5, quality="high",
                ),
            },
        )
        text = Summary(snap).to_text()
        self.assertIn("上证指数", text)
        self.assertIn("今日", text)


if __name__ == "__main__":
    unittest.main()
