def check(task, revision, sha, receipts):
    if (
        type(task) is not str or not task.strip()
        or type(revision) is not int or revision <= 0
        or type(sha) is not str or len(sha) != 64
        or any(c not in "0123456789abcdef" for c in sha)
        or type(receipts) is not list or len(receipts) != 2
    ):
        raise ValueError

    runs = set()
    answers = []
    for row, (role, step) in zip(
        receipts, (("tester", "acceptance"), ("review", "review"))
    ):
        if type(row) is not tuple or len(row) != 9:
            raise ValueError
        run, t, rev, digest, job, stage, model, state, answer = row
        if (
            type(run) is not int or run <= 0 or run in runs
            or type(rev) is not int or rev != revision
            or any(type(s) is not str for s in (t, digest, job, stage, model, state, answer))
            or t != task or digest != sha
            or job != role or stage != step
            or model != "openai/gpt-6.3-astra" or state != "已答复"
            or not answer.strip()
        ):
            raise ValueError
        runs.add(run)
        answers.append(answer)

    return answers == ["质量验收通过", "独立回审通过"]