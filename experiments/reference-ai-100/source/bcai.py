"""Reproducible BC/1.0 guessing policies. Runtime uses only the standard library.

Policies receive public candidate sets, never the opponents' secret numbers.
An optional histogram callback lets offline experiments use a cached score matrix
without changing sampling, tie-breaking, or policy decisions.
"""
from __future__ import annotations

from collections import Counter
import itertools
import math
import random

NUMBERS = tuple(''.join(p) for p in itertools.permutations('0123456789', 4))
NUMBER_ID = {s: i for i, s in enumerate(NUMBERS)}
STRATEGIES = ('baseline', 'entropy', 'expected', 'minimax', 'multi_entropy', 'hybrid')
# The strongest preset uses the winner of the balanced multiplayer benchmark.
# Keep aliases outside STRATEGIES so experiments do not count a policy twice.
STRONGEST_STRATEGY = 'multi_entropy'
LABELS = {
    'baseline': '原版 Most-parts', 'entropy': '單目標資訊熵',
    'expected': '最小預期候選數', 'minimax': '最小最壞候選數',
    'multi_entropy': '多人總資訊熵', 'hybrid': '淘汰機率＋多人資訊',
}


def feedback_code(guess: str, secret: str) -> int:
    a = sum(g == s for g, s in zip(guess, secret))
    # 把 A/B 組合編成單一整數。B 最多為 4，所以 A 每加 1 就換到另一組代碼。
    return 5 * a + len(set(guess) & set(secret)) - a


def python_histograms(pool, candidates):
    """Histogram counts for each guess; code is A*5+B, including 4A0B=20."""
    return [Counter(feedback_code(NUMBERS[g], NUMBERS[s]) for s in candidates)
            for g in pool]


def entropy(hist):
    n = sum(hist.values())
    # Sort counts so the pure-Python and matrix backends have identical float
    # summation order, including exact ties between equally good guesses.
    return math.log2(n) - sum(v * math.log2(v) for v in sorted(hist.values())) / n


def select_guess(strategy, opponents, rng=None, histograms=python_histograms):
    """Choose an integer NUMBER_ID from [(player_id, candidate_ids), ...].

    All candidates are equally likely under the uniform-secret model. All new
    policies evaluate <=150 guesses against <=500 candidates per opponent.
    Baseline deliberately retains the original >2000 random-opening shortcut.
    Ties keep the first sampled guess, just like the original implementation.
    """
    if strategy == 'strongest':
        strategy = STRONGEST_STRATEGY
    if strategy not in STRATEGIES:
        raise ValueError(f'Unknown strategy: {strategy}')
    rng = rng or random.Random()
    opponents = [(p, list(c)) for p, c in opponents]
    if not opponents:
        return rng.randrange(len(NUMBERS))
    # 單目標策略只看候選最少的對手。多人策略則會拿同一個猜測逐一評估。
    target, candidates = min(opponents, key=lambda row: len(row[1]))
    if not candidates:
        return rng.randrange(len(NUMBERS))
    if strategy in ('baseline', 'entropy', 'expected', 'minimax'):
        if len(candidates) <= 2 or (strategy == 'baseline' and len(candidates) > 2000):
            return rng.choice(candidates)
        pool = candidates if len(candidates) <= 150 else rng.sample(candidates, 150)
        sample = candidates if len(candidates) <= 500 else rng.sample(candidates, 500)
        # 同一種 A/B 回報對應一組候選。收到實際回報時，試算保留的是對應的那一組。
        rows = histograms(pool, sample)
        if strategy == 'baseline':
            # Most-parts 只數有多少種回報，不考慮各組內有多少候選。
            keys = [len(h) for h in rows]
        elif strategy == 'entropy':
            keys = [entropy(h) for h in rows]
        elif strategy == 'expected':
            # 候選越多的組出現機率越高，出現後也留下越多候選，所以期望值用組大小的平方。
            keys = [-sum(v*v for v in h.values()) / len(sample) for h in rows]
        else:
            # Minimax 看候選最多的那組，以收到最不利回報時仍剩多少候選來評分。
            keys = [-max(h.values()) for h in rows]
        return pool[max(range(len(pool)), key=keys.__getitem__)]

    # Multiple players can share a secret. A known answer is a guaranteed kill;
    # choose the answer that eliminates the most already-solved opponents.
    known = Counter(c[0] for _, c in opponents if len(c) == 1)
    if known:
        return max(known, key=known.get)
    # 一次猜測會得到多人的回報，候選池取各對手候選的聯集，保留第一次出現的順序。
    union = list(dict.fromkeys(s for _, c in opponents for s in c))
    pool = union if len(union) <= 150 else rng.sample(union, 150)
    information = [0.0] * len(pool)
    kills = [0.0] * len(pool)
    for _, c in opponents:
        if not c:
            continue
        sample = c if len(c) <= 500 else rng.sample(c, 500)
        rows = histograms(pool, sample)
        membership = set(c)
        for i, h in enumerate(rows):
            h_value = entropy(h)
            # Hybrid averages information as a fraction of remaining uncertainty.
            information[i] += (h_value / math.log2(len(c)) if strategy == 'hybrid'
                               else h_value)
            # 猜測必須在完整候選內才有機會猜中。此項使用完整集合，並假設各答案等可能。
            kills[i] += (1.0 / len(c) if pool[i] in membership else 0.0)
    if strategy == 'multi_entropy':
        # 先比較各對手資訊熵的總和。資訊量相同時，比較預期能當場猜中的人數。
        keys = [(information[i], kills[i]) for i in range(len(pool))]
    else:
        # Predeclared weight; not fitted to the benchmark outcomes.
        keys = [2.5 * kills[i] + information[i] / len(opponents)
                for i in range(len(pool))]
    return pool[max(range(len(pool)), key=keys.__getitem__)]
