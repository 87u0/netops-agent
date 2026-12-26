import unittest

from netops_agent.evaluate import _point_matches, evaluate, render_markdown


class EvaluateTest(unittest.TestCase):
    def test_mock_regression_passes(self):
        report = evaluate(provider="mock")
        summary = report["summary"]
        self.assertEqual(summary["scenarios"], 5)
        self.assertEqual(summary["errors"], 0)
        self.assertEqual(summary["root_cause_accuracy"], 1.0)
        self.assertEqual(summary["runbook_accuracy"], 1.0)
        self.assertEqual(summary["avg_tool_recall"], 1.0)

    def test_key_point_synonyms(self):
        self.assertTrue(_point_matches(["拒绝", "拦截"], "该端口被拦截了"))
        self.assertFalse(_point_matches(["拒绝"], "该端口被拦截了"))

    def test_markdown_marks_mock_as_baseline(self):
        report = evaluate(provider="mock")
        markdown = render_markdown(report)
        self.assertIn("不代表大模型能力", markdown)
        self.assertIn("s1_ospf_mtu", markdown)


if __name__ == "__main__":
    unittest.main()
