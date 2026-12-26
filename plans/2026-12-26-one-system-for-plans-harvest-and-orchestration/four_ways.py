"""The same driver's work done four ways, from the measured sizes and costs. Reads nothing; the numbers are below.

Every way does WORK replies that add GROWTH tokens each and write OUT of output (medians of main-3 to main-6).
Opus list prices: cache write 8, cache read 0.4, output 20 dollars a million.
"""

WORK, GROWTH, OUT = 472, 3900, 0.020  # replies of main-2 to main-6 that evening; tokens; dollars


def lasting(limit, start, after, each):
    """One session, or a chain: at the limit it falls to `after` and pays `each` for the change."""
    size, cost, cuts, held = start, start * 8 / 1e6, 0, 0
    for _ in range(WORK):
        if size + GROWTH > limit:
            size, cuts = after, cuts + 1
            cost += each
        cost += size * 0.4 / 1e6 + GROWTH * 8 / 1e6 + OUT
        size += GROWTH
        held += size
    return cost, cuts, held / WORK / 1000


def fresh(replies, start, page):
    """A new session for each decision: its start, the page it reads, its replies, and the state written back."""
    cost = (44000 + page) * 8 / 1e6
    size = start + page
    for _ in range(replies + 1):
        cost += size * 0.4 / 1e6 + GROWTH * 8 / 1e6 + OUT
        size += GROWTH
    return cost * WORK / replies, WORK / replies


# a compaction: the request that reads the whole and writes some 8k, and the first reply's writing of what stays
def compaction(limit, after):
    return limit * 0.4 / 1e6 + 8000 * 20 / 1e6 + (after - 18000) * 8 / 1e6


rows = [
    ("a. hands over at 300k, as measured ($4.50 a time)", *lasting(300000, 63000, 107000, 4.5)),
    ("a. hands over at 300k, the cheapest measured ($2.70)", *lasting(300000, 63000, 107000, 2.7)),
    ("a. hands over near 400k, as it really happens", *lasting(400000, 63000, 107000, 4.5)),
    ("b. one session, limit 300k", *lasting(300000, 63000, 134000, compaction(300000, 134000))),
    ("b. one session, setting 400k (compacts at 367k)", *lasting(367000, 63000, 134000, compaction(367000, 134000))),
    ("b. the same, but it falls only to 185k", *lasting(367000, 63000, 185000, compaction(367000, 185000))),
    ("b. one session, setting 600k (567k), as it was", *lasting(567000, 63000, 185000, compaction(567000, 185000))),
    ("c. lean takeover: 85k and $3.60, a guess", *lasting(300000, 63000, 85000, 3.6)),
    ("b and c together: 400k, and 110k after", *lasting(367000, 63000, 110000, compaction(367000, 110000))),
]
print("way | $ for the evening's work | changes | mean size in thousand tokens")
for name, cost, cuts, mean in rows:
    print(f"{name} | {cost:.0f} | {cuts} | {mean:.0f}")
for replies in (4, 8, 15):
    cost, many = fresh(replies, 63000, 25000)
    print(f"d. a fresh session for each {replies} replies | {cost:.0f} | {many:.0f} |")
