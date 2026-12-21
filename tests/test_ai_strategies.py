"""Strategy safety, original-policy equivalence, and accelerated-backend parity."""
import random
import unittest

import bc
from bcai import (NUMBERS, STRATEGIES, STRONGEST_STRATEGY, feedback_code,
                  python_histograms, select_guess)


def original(opponents, rng):
    c = min(opponents, key=lambda row:len(row[1]))[1]
    if not c:
        return rng.randrange(5040)
    if len(c)<=2 or len(c)>2000:
        return rng.choice(c)
    pool = c if len(c)<=150 else rng.sample(c,150)
    sample = c if len(c)<=500 else rng.sample(c,500)
    return max(pool,key=lambda g:len({bc.score(NUMBERS[g],NUMBERS[s]) for s in sample}))


class StrategyTests(unittest.TestCase):
    def test_score_encoding(self):
        rng=random.Random(41)
        for _ in range(1000):
            g,s=rng.choice(NUMBERS),rng.choice(NUMBERS)
            a,b=bc.score(g,s)
            self.assertEqual(feedback_code(g,s),a*5+b)

    def test_original_baseline_preserved(self):
        rng=random.Random(42)
        for count in (0,1,2,3,30,150,151,500,501,2000,2001,5040):
            public=[(1,rng.sample(range(5040),count)),(2,list(range(5040)))]
            self.assertEqual(original(public,random.Random(count)),
                             select_guess('baseline',public,random.Random(count)),count)

    def test_legal_and_repeatable(self):
        public=[(1,[17,28,301]),(2,[7,16,150,912])]
        for strategy in STRATEGIES:
            first=select_guess(strategy,public,random.Random(43))
            self.assertIn(first,range(5040))
            self.assertEqual(first,select_guess(strategy,public,random.Random(43)))

    def test_multiplayer_takes_known_shared_kill(self):
        public=[(1,[17]),(2,[28]),(3,[28]),(4,[5,17,28])]
        for strategy in ('multi_entropy','hybrid'):
            self.assertEqual(select_guess(strategy,public,random.Random(44)),28)

    def test_strongest_uses_multiplayer_benchmark_winner(self):
        self.assertEqual(STRONGEST_STRATEGY, 'multi_entropy')
        self.assertNotIn('strongest', STRATEGIES)
        sampler = random.Random(46)
        scenarios = [[], [(1, [])], [(1, [17]), (2, [28]), (3, [28])]]
        for sizes in ((2, 9), (19, 40), (160, 510)):
            scenarios.append([(i, sampler.sample(range(5040), n))
                              for i, n in enumerate(sizes)])
        for public in scenarios:
            with self.subTest(sizes=[len(c) for _, c in public]):
                preset_rng, policy_rng = random.Random(47), random.Random(47)
                self.assertEqual(select_guess('strongest', public, preset_rng),
                                 select_guess('multi_entropy', public, policy_rng))
                self.assertEqual(preset_rng.getstate(), policy_rng.getstate())

    def test_acceleration_has_identical_decisions(self):
        try:
            from tools.benchmark_ai import MatrixScores
        except ImportError:
            self.skipTest('NumPy is an optional offline benchmark dependency')
        from pathlib import Path
        scores=MatrixScores(Path(__file__).resolve().parents[1]/'test-results/ai/score-matrix.npy')
        rng=random.Random(45)
        for sizes in ((2,9),(19,40),(160,510),(5040,5040)):
            public=[(i,rng.sample(range(5040),n)) for i,n in enumerate(sizes)]
            for strategy in STRATEGIES:
                with self.subTest(sizes=sizes,strategy=strategy):
                    seed=123+sum(sizes)
                    self.assertEqual(select_guess(strategy,public,random.Random(seed),python_histograms),
                                     select_guess(strategy,public,random.Random(seed),scores.histograms))


if __name__=='__main__':
    unittest.main()
