import unittest
from copy import deepcopy
from core.project_order import schedule


class ScheduleTests(unittest.TestCase):
    def test_order_and_blocking(self):
        graph = {"z": ["b", "c"], "c": ["a"], "b": ["a"], "a": [], "d": []}
        cases = [
            (set(), set(), (["a", "d"], [])),
            ({"a"}, set(), (["b", "c", "d"], [])),
            ({"a", "b"}, set(), (["c", "d"], [])),
            ({"a", "b", "c"}, set(), (["d", "z"], [])),
            (set(), {"a"}, (["d"], ["b", "c", "z"])),
            ({"a"}, {"b"}, (["c", "d"], ["z"])),
            (set(graph), set(), ([], [])),
        ]
        for passed, failed, expected in cases:
            with self.subTest(passed=passed, failed=failed):
                original = deepcopy((graph, passed, failed))
                self.assertEqual(schedule(graph, passed, failed), expected)
                self.assertEqual((graph, passed, failed), original)

    def test_invalid_graph(self):
        for graph in [None, [], {}, {"": []}, {1: []}, {"a": ()},
                      {"a": [1]}, {"a": ["x"]}, {"a": ["a"]},
                      {"a": [], "b": ["a", "a"]},
                      {"a": ["b"], "b": ["a"], "c": []}]:
            with self.subTest(graph=graph), self.assertRaises(ValueError):
                schedule(graph, set(), set())

    def test_invalid_execution(self):
        graph = {"a": [], "b": ["a"], "c": ["b"]}
        for passed, failed in [([], set()), (set(), []), ({"a"}, {"a"}),
                               ({"x"}, set()), (set(), {"x"}), ({"b"}, set()),
                               (set(), {"b"}), ({"b"}, {"a"}), ({"a"}, {"c"})]:
            with self.subTest(passed=passed, failed=failed), self.assertRaises(ValueError):
                schedule(graph, passed, failed)

    def test_deep_chain(self):
        graph = {str(i): [str(i - 1)] if i else [] for i in reversed(range(2000))}
        self.assertEqual(schedule(graph, set(), set()), (["0"], []))
        self.assertEqual(schedule(graph, set(), {"0"}), ([], sorted(set(graph) - {"0"})))
        self.assertEqual(schedule(graph, set(graph) - {"1999"}, set()), (["1999"], []))


if __name__ == "__main__":
    unittest.main()
