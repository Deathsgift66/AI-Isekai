import itertools
import random
import unittest
from production_allocation import joint_allocation, missing_motif_slots

class JointTests(unittest.TestCase):
    def test_conflicting_choices(self):
        rows = joint_allocation([1, 1], {}, {'q': 1}, {'a': {0}, 'b': {1}, 'c': {0}}, {'c': {'q'}}, 2)
        self.assertEqual({r[0] for r in rows}, {'b', 'c'})
    def test_reassignment(self):
        rows = joint_allocation([1, 1], {'old': {0, 1}}, {}, {'a': {0}}, {}, 1)
        self.assertEqual(rows, [('a', [], 0)])
    def test_oracle(self):
        rng = random.Random(512)
        for _ in range(1500):
            m = [rng.randrange(1, 3) for _ in range(rng.randrange(0, 4))]
            old = {f'o{i}': {j for j in range(len(m)) if rng.random()<.5} for i in range(rng.randrange(3))}
            c = {str(i): {j for j in range(len(m)) if rng.random()<.5} for i in range(rng.randrange(7))}
            q = {i: {k for k in ('x','y') if rng.random()<.5} for i in c}
            d = {k:rng.randrange(3) for k in ('x','y')}
            cap = rng.randrange(len(c)+1)
            best = next((n for n in range(cap+1) if any(not missing_motif_slots(m, {**old, **{i:c[i] for i in subset}}) and all(sum(k in q[i] for i in subset)>=v for k,v in d.items()) for subset in itertools.combinations(c,n))), None)
            if best is None:
                with self.assertRaises(ValueError): joint_allocation(m,old,d,c,q,cap)
            else:
                rows=joint_allocation(m,old,d,c,q,cap)
                self.assertEqual(len(rows),best)
                self.assertEqual(len({r[0] for r in rows}),best)
                self.assertFalse(missing_motif_slots(m,{**old, **{i:{j} if j is not None else set() for i,_,j in rows}}))
                self.assertTrue(all(sum(k in qs for _,qs,_ in rows)==v for k,v in d.items()))
                self.assertEqual(rows,joint_allocation(m,old,d,dict(reversed(list(c.items()))),q,cap))
