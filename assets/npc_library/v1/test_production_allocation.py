import itertools
import random
import unittest
from production_allocation import missing_motif_slots, overlapping_quota_allocation


class AllocationTests(unittest.TestCase):
    def test_multiplicity_distinct(self):
        self.assertEqual(missing_motif_slots([2, 2], {"a": {0, 1}, "b": {0, 1}, "c": {1}}), [1])
        self.assertEqual(missing_motif_slots([2], {"a": {0}}), [0])
        self.assertEqual(missing_motif_slots([2, 1], {"a": {0}, "b": {0, 1}, "c": {1}}), [])

    def test_overlap(self):
        result = overlapping_quota_allocation({"women": 2, "young": 2}, {"a": {"women", "young"}, "b": {"women", "young"}}, 2)
        self.assertEqual(result, [("a", ["women", "young"]), ("b", ["women", "young"])])
        with self.assertRaises(ValueError):
            overlapping_quota_allocation({"a": 1, "b": 1}, {"x": {"a"}, "y": {"b"}}, 1)

    def test_oracle(self):
        rng = random.Random(20261124)
        keys = ("a", "b", "c", "d")
        for _ in range(2000):
            n = rng.randrange(9)
            candidates = {str(i): {k for k in keys if rng.random() < .45} for i in range(n)}
            deficits = {k: rng.randrange(4) for k in keys}
            capacity = rng.randrange(n + 1)
            best = None
            for count in range(capacity + 1):
                if any(all(sum(k in candidates[c] for c in chosen) >= v for k, v in deficits.items())
                       for chosen in itertools.combinations(candidates, count)):
                    best = count
                    break
            if best is None:
                with self.assertRaises(ValueError):
                    overlapping_quota_allocation(deficits, candidates, capacity)
            else:
                rows = overlapping_quota_allocation(deficits, candidates, capacity)
                self.assertEqual(len(rows), best)
                self.assertEqual(len({c for c, _ in rows}), best)
                self.assertTrue(all(set(q) <= candidates[c] for c, q in rows))
                self.assertTrue(all(sum(k in q for _, q in rows) == v for k, v in deficits.items()))
                self.assertEqual(rows, overlapping_quota_allocation(deficits, dict(reversed(list(candidates.items()))), capacity))

    def test_motif_oracle(self):
        rng = random.Random(315)
        for _ in range(1000):
            minima = [rng.randrange(1, 4) for _ in range(rng.randrange(1, 4))]
            candidates = {str(i): {j for j in range(len(minima)) if rng.random() < .5} for i in range(rng.randrange(7))}
            slots = [i for i, m in enumerate(minima) for _ in range(m)]
            def best(index, remaining):
                if index == len(slots):
                    return 0
                return max([best(index + 1, remaining)] + [1 + best(index + 1, remaining - {c}) for c in remaining if slots[index] in candidates[c]])
            self.assertEqual(len(missing_motif_slots(minima, candidates)), len(slots) - best(0, set(candidates)))


if __name__ == "__main__":
    unittest.main()
