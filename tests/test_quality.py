import unittest

from market_sdk.quality import derive, reconcile, format_amount_cn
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


class TestFreshness(unittest.TestCase):
    """date_source / age_days / usable 的口径（督查 2026-12-01 定死）。

    核心一句话：下游只能读 usable=True 的项，读裸 value 迟早把
    「8 个月前的北向资金」当成今天的数算进信号里。
    """

    TODAY = __import__("datetime").date(2026, 12, 1)

    def _one(self, **kw):
        cand = kw.pop("candidates")
        return reconcile("t", "测试", cand, today=self.TODAY, **kw)

    def test_source_long_ago_is_stale_and_unusable(self):
        """八个月前的数据（北向资金回退）→ stale 且 usable=False，value 仍在。"""
        ind = self._one(candidates=[{"source": "akshare", "value": 3.797483e10,
                                     "timestamp": "2026-04-08"}],
                        unit="元", date_source="source")
        self.assertEqual(ind.quality, "stale")
        self.assertEqual(ind.as_of, "2026-04-08")
        self.assertEqual(int(ind.age_days), 237)
        self.assertFalse(ind.usable)
        self.assertIsNotNone(ind.value)          # 数字留着给人看
        self.assertTrue(any("237" in w for w in ind.warnings))

    def test_unknown_date_is_unusable(self):
        """不知道是什么时候的数据 → usable=False，绝不默认成今天。"""
        ind = self._one(candidates=[{"source": "x", "value": 1.0}], date_source="unknown")
        self.assertEqual(ind.date_source, "unknown")
        self.assertIsNone(ind.age_days)
        self.assertFalse(ind.usable)

    def test_source_without_date_degrades_to_unknown(self):
        """自称 source 却给不出日期 → 降成 unknown，不装知道。"""
        ind = self._one(candidates=[{"source": "x", "value": 1.0}], date_source="source")
        self.assertEqual(ind.date_source, "unknown")
        self.assertFalse(ind.usable)

    def test_conflict_keeps_value_but_unusable(self):
        """冲突：value 留中位数供人看，usable 必为 False。"""
        ind = self._one(candidates=[{"source": "tencent", "value": 21.815},
                                    {"source": "yahoo", "value": 9.9}], tolerance=0.001)
        self.assertEqual(ind.quality, "conflict")
        self.assertIsNotNone(ind.value)
        self.assertFalse(ind.usable)
        self.assertEqual(len(ind.raw["candidates"]), 2)

    def test_three_sources_agree_is_high_and_usable(self):
        """三源一致的新数据 → high 且 usable=True。"""
        ind = self._one(candidates=[{"source": "a", "value": 3651.21},
                                    {"source": "b", "value": 3651.25},
                                    {"source": "c", "value": 3651.19}], tolerance=0.001)
        self.assertEqual(ind.quality, "high")
        self.assertEqual(ind.date_source, "live")
        self.assertEqual(ind.age_days, 0.0)
        self.assertTrue(ind.usable)

    def test_live_single_source_is_usable(self):
        """行情类单源（腾讯恒指）是 live，可用；否则整张表会因缺日期全废。"""
        ind = self._one(candidates=[{"source": "tencent", "value": 22710.93}])
        self.assertEqual(ind.quality, "medium")
        self.assertTrue(ind.usable)

    def test_recent_source_within_threshold(self):
        """源端日期在阈值内 → 仍可用。"""
        ind = self._one(candidates=[{"source": "fred", "value": 4.1,
                                     "timestamp": "2026-11-30"}],
                        unit="%", date_source="source")
        self.assertEqual(ind.date_source, "source")
        self.assertEqual(int(ind.age_days), 1)
        self.assertEqual(ind.quality, "medium")
        self.assertTrue(ind.usable)

    def test_threshold_comes_from_caller(self):
        """阈值可调：同样 5 天前，阈值 3 判 stale，阈值 10 仍可用。"""
        cand = [{"source": "fred", "value": 4.1, "timestamp": "2026-11-26"}]
        self.assertFalse(self._one(candidates=cand, date_source="source",
                                   max_age_days=3).usable)
        self.assertTrue(self._one(candidates=cand, date_source="source",
                                  max_age_days=10).usable)

    def test_old_snapshot_dict_without_new_fields_still_loads(self):
        """旧归档（没有 date_source/as_of/age_days/usable）也要能读回来。"""
        old = {"key": "x", "name": "旧", "value": 1.0, "unit": "", "quality": "high",
               "sources": ["a"], "warnings": []}
        ind = Indicator.from_dict(old)
        self.assertEqual(ind.date_source, "live")
        self.assertEqual(ind.as_of, "")
        self.assertFalse(ind.usable)      # 没算过就是不可用，不假设

    def test_derived_inherits_stale_from_inputs(self):
        """派生值不得比来源更新：stale 的国债收益率算出的利差也得不可用。"""
        bond = self._one(candidates=[{"source": "akshare", "value": 2.1,
                                      "timestamp": "2026-04-08"}],
                         unit="%", date_source="source")
        self.assertEqual(bond.quality, "stale")
        spread = derive([bond, bond], "spread", "利差", value=0.3, unit="%")
        self.assertEqual(spread.date_source, "source")
        self.assertEqual(spread.as_of, "2026-04-08")
        self.assertEqual(spread.quality, "stale")
        self.assertFalse(spread.usable)

    def test_derived_from_live_inputs_is_usable(self):
        """输入都是 live 时派生值照常可用，别把整条链判死。"""
        a = self._one(candidates=[{"source": "akshare", "value": 2.1}])
        b = self._one(candidates=[{"source": "akshare", "value": 1.8}])
        spread = derive([a, b], "spread", "利差", value=0.3, unit="%")
        self.assertEqual(spread.date_source, "live")
        self.assertEqual(spread.quality, "medium")   # 派生不算交叉验证
        self.assertTrue(spread.usable)


class TestBondFreshness(unittest.TestCase):
    """国债收益率带源日期（akshare 的 bond_zh_us_rate 最后一行不一定是今天）。"""

    def test_akshare_old_date_is_stale(self):
        import datetime as dt
        from market_sdk.collector import _build_bond_indicators
        old = (dt.date.today() - dt.timedelta(days=237)).isoformat()
        out = _build_bond_indicators(None, {"us10y": 4.2, "date": old}, 0.005)
        ind = out["us10y"]
        self.assertEqual(ind.date_source, "source")
        self.assertEqual(ind.as_of, old)
        self.assertEqual(ind.quality, "stale")
        self.assertFalse(ind.usable)

    def test_akshare_today_is_usable(self):
        import datetime as dt
        from market_sdk.collector import _build_bond_indicators
        today = dt.date.today().isoformat()
        out = _build_bond_indicators(None, {"us10y": 4.2, "date": today}, 0.005)
        self.assertEqual(out["us10y"].date_source, "source")
        self.assertEqual(out["us10y"].age_days, 0.0)
        self.assertTrue(out["us10y"].usable)

    def test_oldest_candidate_date_wins(self):
        """FRED 新鲜、akshare 八个月前：调和值是混出来的，只能按最旧来源判新旧。"""
        import datetime as dt
        from market_sdk.collector import _build_bond_indicators
        today = dt.date.today()
        fred = {"dgs10": {"value": 4.2, "date": today.isoformat()}}
        ak = {"us10y": 4.2, "date": (today - dt.timedelta(days=100)).isoformat()}
        ind = _build_bond_indicators(fred, ak, 0.005)["us10y"]
        self.assertEqual(ind.quality, "stale")
        self.assertFalse(ind.usable)


if __name__ == "__main__":
    unittest.main()
