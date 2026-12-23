def select(rows, available, retries):
    if type(available) is not int or available < 0:
        raise ValueError("available must be a non-negative integer")

    done = {row["step"] for row in rows if row["state"] == "done"}
    unlocks = {}
    for row in rows:
        if row["state"] == "blocked":
            missing = set(row["deps"]) - done
            if len(missing) == 1:
                step = next(iter(missing))
                unlocks[step] = unlocks.get(step, 0) + 1

    candidates = []
    for row in rows:
        step = row["step"]
        retry = retries.get(step, 0)
        if row["state"] != "ready" or retry >= 2:
            continue
        if done.issuperset(row["deps"]):
            candidates.append((retry, -unlocks.get(step, 0), row["cost"], step))

    selected = []
    for _, _, cost, step in sorted(candidates):
        if cost <= available:
            selected.append(step)
            available -= cost
    return selected


def plan_batch(rows, available, retries):
    """Compare schedules on a copy; only the first real, ready batch is actionable."""
    from functools import lru_cache

    @lru_cache(None)
    def depth(step):
        return 1 + max((depth(r["step"]) for r in rows if step in r["deps"]), default=0)

    def simulate(policy):
        state = [dict(r) for r in rows]
        waves = []
        for _ in rows:
            if policy == "unlock":
                preferred = select(state, available, retries)
            else:
                costs = {r["step"]: r["cost"] for r in state}
                done = {r["step"] for r in state if r["state"] == "done"}
                eligible = [r["step"] for r in state if r["state"] == "ready"
                            and done.issuperset(r["deps"]) and retries.get(r["step"], 0) < 2]
                eligible.sort(key=lambda i: (retries.get(i, 0),
                              -depth(i) if policy == "critical" else 0, i))
                preferred = []
                left = available
                for step in eligible:
                    if costs[step] <= left:
                        preferred.append(step)
                        left -= costs[step]
            if not preferred:
                break
            waves.append(preferred)
            for i in preferred:
                state[i-1]["state"] = "done"
            done = {r["step"] for r in state if r["state"] == "done"}
            for r in state:
                if r["state"] == "blocked" and done.issuperset(r["deps"]):
                    r["state"] = "ready"
        return waves

    waves = min((simulate(p) for p in ("unlock", "critical", "order")),
                key=lambda w: (-sum(map(len, w)), len(w)))
    return waves[0] if waves else []
