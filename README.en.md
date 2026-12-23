# Fishcompany

[中文](README.md) · [Release](https://github.com/3202879607/Fishcompany/releases/latest) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

Fishcompany is a local workbench for coordinating AI agents. Assign a goal, define what counts as done, limit model use and track evidence across implementation, testing and independent review.

**Developer preview · v0.2.0.** The interface is in Chinese. A fresh installation starts with 11 roles, six skill guides and no projects or account data. The dashboard, goal planner and offline tests work without model keys.

![Goal Center with a six-step plan for a sample export task](docs/goals.png)

## Run locally

Tested on macOS with Python 3.11. From a fresh checkout:

```sh
git clone https://github.com/3202879607/Fishcompany.git
cd Fishcompany
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover
python fish.py serve --port 8078
```

Open [the workbench](http://127.0.0.1:8078/). Choose 公司 → 员工 for roles or FishCore for model policies. Stop the server with Ctrl+C. Use `--readonly` to disable browser writes.

## Plan a task without calling a model

In that same shell, run the following once. The example creates a session identifier if needed, binds a task and grants three roles a shared allowance of one call through today. Planning itself spends none of it.

```sh
export OPENCODE_SESSION_ID="${OPENCODE_SESSION_ID:-demo-$(python -c 'import uuid; print(uuid.uuid4().hex)')}"
python fish.py project LAB 'Offline task board' 'Project lead'
python fish.py create TASK01 'Export tasks' 'Use sample data only'
python fish.py bind TASK01
python fish.py mandate TASK01 1 LAB backend,tester,review "$(date +%F)" 1
python fish.py goal create TASK01 export 2 first general backend \
  'Export tasks; retry failed exports' 'Each request produces exactly one file' --auto-steps
python fish.py goal next TASK01 export
python fish.py serve --port 8078 --goal-task TASK01
```

Open 目标中心 (Goal Center) on the dashboard. `goal next` returns a read-only suggestion. Step generation uses local rules and some Chinese keywords; use repeated `--step` arguments instead of `--auto-steps` for precise instructions. The task revision changes from 1 to 2 when you grant the mandate.

## Scope

The lead reviews the task and integrates changes. Specialists work on the implementation, while testing and review use separate roles. A quality decision does not authorize deployment. See [goals](core/goals.py), [workspaces](core/candidate_tree.py) and [quality checks](core/quality_gate.py).

Real dispatch requires a compatible OpenCode CLI, access to the configured models, explicit approval and sufficient budget. Automatic dispatch starts disabled. Model identifiers and local tool paths are environment-specific. The full verification workflow requires macOS `sandbox-exec`. External provider combinations have not all been tested.

Keep `.fish/` private. The local HTTP server assumes a trusted single user and has no remote authentication. See [SECURITY.md](SECURITY.md). Licensed under [Apache-2.0](LICENSE).

## Multi-project workspaces

See [PROJECTS.md](PROJECTS.md) for the offline demo and manifest. On macOS run `python scripts/project_demo.py --verify` from your virtual environment. This checks a disposable Git repository, a read-only reference and a ZIP snapshot together. No model, production data or remote push is needed.
