"""Reference experiment fairness, failure scoring and paired uncertainty."""
import unittest

from tools.benchmark_reference_ai import report, schedule, summarize, win_score


class ReferenceBenchmarkTests(unittest.TestCase):
    def test_pairs_swap_order_without_changing_secret_seeds(self):
        plan = schedule(100, 20261222)
        self.assertEqual(len(plan), 100)
        self.assertEqual(plan, schedule(100, 20261222))
        for first, second in zip(plan[::2], plan[1::2]):
            self.assertEqual(first['seeds'], second['seeds'])
            self.assertEqual(first['registration_order'], second['registration_order'][::-1])
        with self.assertRaises(ValueError):
            schedule(99, 0)

    def test_error_or_forfeiture_cannot_count_as_a_win(self):
        self.assertEqual(win_score(1, 0, 'SURVIVOR'), (1.0, False))
        self.assertEqual(win_score(2, 0, 'GUESSED'), (0.0, False))
        self.assertEqual(win_score(1, 1, 'SURVIVOR'), (0.0, True))
        self.assertEqual(win_score(1, 0, 'DQ'), (0.0, True))
        self.assertEqual(win_score(None, 0, None, False), (0.0, True))

    def test_uncertainty_preserves_matched_pairs(self):
        rows = []
        for i, value in enumerate((1, 0, .5, .5)):
            rows.append(dict(pair=i//2, first='ours' if i%2 == 0 else 'reference',
                completed=True, turns=8, log_verified=True, reveals_ok=2,
                ours=dict(win_share=value, rank=1 if value else 2, failure=False,
                          errors=0, guess_response_ms=[100]),
                reference=dict(failure=False, errors=0)))
        stats = summarize(rows)
        self.assertEqual(stats['win_rate'], .5)
        self.assertEqual(stats['win_rate_standard_error'], 0)
        self.assertEqual(stats['win_rate_ci95_paired_bootstrap'], [.5, .5])
        pilot = summarize(rows[:2])
        text = report(dict(seed=1, platform='test', python='3.10'), pilot)
        self.assertIn('配對樣本不足，無法估計', text)


if __name__ == '__main__':
    unittest.main()
