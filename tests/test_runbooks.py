import unittest

from netops_agent.data import load_runbooks
from netops_agent.runbooks import RunbookIndex


class RunbookIndexTest(unittest.TestCase):
    def setUp(self):
        self.index = RunbookIndex(load_runbooks())

    def test_expected_runbook_ranks_first(self):
        cases = [
            ("OSPF neighbor stuck ExStart MTU mismatch", "ospf-mtu-mismatch"),
            ("interface flap CRC errors duplex mismatch", "interface-flap-duplex"),
            ("broadcast storm STP loop high CPU", "broadcast-storm-loop"),
            ("ACL deny tcp 443 https", "acl-deny-https"),
            ("DNS unreachable domain resolution failed", "dns-unreachable"),
        ]
        for query, expected in cases:
            with self.subTest(query=query):
                results = self.index.search(query, top_k=2)
                self.assertTrue(results, f"没有检索结果：{query}")
                self.assertEqual(results[0]["id"], expected)

    def test_result_shape(self):
        results = self.index.search("ospf mtu", top_k=1)
        self.assertEqual(len(results), 1)
        for key in ("id", "title", "score", "snippet"):
            self.assertIn(key, results[0])
        self.assertGreater(results[0]["score"], 0)

    def test_empty_query_returns_empty(self):
        self.assertEqual(self.index.search("", top_k=2), [])


if __name__ == "__main__":
    unittest.main()
