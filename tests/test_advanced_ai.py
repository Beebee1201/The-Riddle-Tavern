import random
import unittest

from bcai import NUMBERS,STRATEGIES,feedback_code,select_guess
from bcadvanced import OpponentModel,secret_profile,select_secret


class AdvancedTests(unittest.TestCase):
    def test_uniform_secret_preserves_original_stream(self):
        for seed in range(30):
            self.assertEqual(NUMBERS[select_secret('random',random.Random(seed))],
                             random.Random(seed).choice(NUMBERS))

    def test_secret_profile_mixed_not_fixed(self):
        p=secret_profile()
        self.assertEqual(p['uniform_fraction'],.5)
        self.assertEqual(len(p['pool']),1008)
        rng=random.Random(81)
        values=[select_secret('robust',rng) for _ in range(500)]
        self.assertGreater(len(set(values)),300)
        self.assertTrue(all(0<=s<5040 for s in values))
        self.assertTrue(any(s not in p['pool'] for s in values))

    def test_model_starts_without_opponent_or_own_secret_leak(self):
        m=OpponentModel(0,[0,1,2],17,random.Random(82))
        self.assertEqual(len(m.public[0]),5040)
        self.assertEqual(len(m.public[1]),5040)
        self.assertEqual(len(m.weights[1]),7)
        self.assertAlmostEqual(sum(m.weights[1]),1)

    def test_public_update_and_known_answer(self):
        m=OpponentModel(0,[0,1],0,random.Random(83),learn=False)
        m.public={0:[0,1,2],1:[17]}
        self.assertEqual(m.choose(),17)
        guess=17
        code=feedback_code(NUMBERS[guess],NUMBERS[0])
        m.observe(1,guess,[(0,code//5,code%5)])
        self.assertIn(0,m.public[0])
        self.assertEqual(m.public[1],[17]) # guesser supplies no feedback

    def test_model_floor_and_unknown_hypothesis(self):
        m=OpponentModel(0,[0,1],0,random.Random(84))
        m.public={0:[0,1,2,3],1:[4,5,6]}
        for _ in range(8):m._learn(1,0)
        self.assertEqual(m.observations[1],8)
        self.assertAlmostEqual(sum(m.weights[1]),1)
        self.assertGreaterEqual(min(m.weights[1]),.02/7)

    def test_tree_and_rollout_matrix_parity(self):
        try:
            from tools.train_secret_policy import solve_tree
            from tools.benchmark_ai import MatrixScores
        except ImportError:
            self.skipTest('Optional NumPy benchmark dependency')
        from pathlib import Path
        scores=MatrixScores(Path(__file__).resolve().parents[1]/'test-results/ai/score-matrix.npy')
        for strategy in STRATEGIES:
            depths=solve_tree(strategy,85,scores)
            for secret in (0,17,1520,5039):
                candidates=list(range(5040));rng=random.Random(85)
                for depth in range(1,61):
                    g=select_guess(strategy,[(0,candidates)],rng,scores.histograms)
                    result=scores.matrix[g,secret]
                    if result==20:break
                    candidates=[s for s in candidates if scores.matrix[g,s]==result]
                self.assertEqual(int(depths[secret]),depth)
        # Same public history, private own answer and RNG must give the same
        # decision with accelerated or pure-Python calculation.
        python=OpponentModel(0,[0,1,2],17,random.Random(86),budget_seconds=None)
        matrix=OpponentModel(0,[0,1,2],17,random.Random(86),histograms=scores.histograms,
            code=lambda g,s:int(scores.matrix[g,s]),budget_seconds=None)
        for model in (python,matrix):
            model.public={0:[17,28,54],1:[300,301,302,303],2:[1000,1100,1200]}
            model._learn(1,28)
        self.assertEqual(python.weights,matrix.weights)
        self.assertEqual(python.choose(),matrix.choose())


if __name__=='__main__':unittest.main()
