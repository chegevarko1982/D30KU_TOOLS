"""Offline PANEL-06 routing proposal. No writes to XML, Wwise or simulator."""

from collections import defaultdict


class Router:
    """Single consumer of native counters, replacing parallel generic play.

    Time in simulation milliseconds. Each frame supplies complete snapshots.
    Raw changes identify the source only. Never replay a counter delta.
    """

    def __init__(self, rows):
        self.mapping = defaultdict(set)
        for r in rows:
            if r["family"] in ("metal", "metal2", "rot") and r["mode"] in (
                "0",
                "6",
                "7",
            ):
                self.mapping[r["lvar"]].add((r["family"], int(r["mode"])))
        self.previous = None
        self.pending = {}

    def frame(self, t, raw, counters, ready=True, cut=False):
        previous = self.previous
        active = ready and not cut
        self.previous = t, dict(raw), dict(counters), active
        if not (active and previous and previous[3] and 0 <= t - previous[0] <= 500):
            self.pending.clear()
            return {}
        _, old, last, _ = previous
        self.pending = {v: x for v, x in self.pending.items() if t - x[0] <= 35}
        for v in self.mapping.keys() & raw.keys() & old.keys():
            if raw[v] == old[v]:
                continue
            touches_one = 1 in (old[v], raw[v])
            families = {
                f
                for f, m in self.mapping[v]
                if m == 0 or m == (6 if touches_one else 7)
            }
            self.pending[v] = t, families
        fired = {f for f, count in counters.items() if f in last and last[f] != count}
        result = {}
        used = set()
        for f in fired:
            candidates = [
                v for v, (_, families) in self.pending.items() if f in families
            ]
            used.update(candidates)
            # None = one unpositioned fallback, never an extra sound.
            result[f] = None
            if len(candidates) == 1 and counters[f] - last[f] == 1:
                v = candidates[0]
                if len(self.pending[v][1] & fired) == 1:
                    result[f] = v
        for v in used:
            del self.pending[v]
        return result


def verify(rows):
    router = Router(rows)
    checked = 0
    for v, entries in router.mapping.items():
        for f, mode in entries:
            for start, end in [(0, 1), (1, 0), (0, -1), (-1, 0), (1, -1), (-1, 1)]:
                if mode and mode != (6 if 1 in (start, end) else 7):
                    continue
                for delay in (0, 17, 35, 36):
                    for cut in (False, True):
                        r = Router([])
                        r.mapping = router.mapping
                        assert not r.frame(0, {v: start}, {f: 8})
                        assert not r.frame(16, {v: end}, {f: 8})
                        out = r.frame(16 + delay, {v: end}, {f: 9}, cut=cut)
                        assert out == ({} if cut else {f: v if delay <= 35 else None})
                        assert not r.frame(75, {v: end}, {f: 9})
                        assert r.frame(76, {v: end}, {f: 10}) == {f: None}
                        checked += 1
    a, b = [v for v, entries in router.mapping.items() if ("metal", 0) in entries][:2]

    def step(t, x, y, n):
        return router.frame(t, {a: x, b: y}, {"metal": n})

    assert not step(0, 0, 0, 1)
    assert step(17, 1, 1, 2) == {"metal": None}
    assert step(33, 0, 1, 3) == {"metal": a}
    assert step(50, 0, 0, 4) == {"metal": b}
    assert step(67, 1, 0, 7) == {"metal": None}
    assert not step(600, 0, 1, 8)
    assert not step(5, 0, 0, 9)
    return checked
