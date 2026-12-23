# Fishcompany · 鱼鱼公司

[English](README.en.md) · [快速开始](#快速开始) · [第一个目标](#第一个目标) · [运行规则](CONSTITUTION.md) · [Apache-2.0](LICENSE)

**把一个人的 AI 开发任务交给一支分工明确的团队。** Fishcompany 是一个本地运行的多智能体工作台。你可以给任务指定负责人、限制模型用量、跟踪每一步的证据，并把实现、测试和最终回审分开。

例如，交给后端鱼一个目标：「导出清单；失败后重试」。再写清楚验收条件：「重复提交只生成一份文件」。目标中心会列出基线、实现、故障恢复、验收与独立复查步骤。你可以随时查到下一步和缺少的证据。

![目标中心：一项交办的负责人、验收条件和六步进度](docs/goals.png)

**v0.2.0 · 开发者预览**。中文界面，单机单用户。首次启动是空公司，包含 11 个岗位和 6 份技能。截图使用临时示例数据。看工作台、创建目标和运行测试无需模型账号。

## 多项目交付

一个 Goal 可关联只读目录、ZIP 快照和 Git 仓库。逐项预览授权，在独立目录开发，按依赖顺序离线构建、测试和联合验收。[用合成项目跑一遍](PROJECTS.md)。本版还提供阶段接续 `goal relay`、批量收证 `goal run --collect`、依赖检查。接续需要原会话当天提前确认下一阶段契约，仍须人工审查与双岗验收。

## 快速开始

测试环境为 macOS、Python 3.11。下载 [发行包](https://github.com/3202879607/Fishcompany/releases/latest) 解压后进入含 `fish.py` 的目录，或使用 Git：

```sh
git clone https://github.com/3202879607/Fishcompany.git
cd Fishcompany
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover
python fish.py serve --port 8078
```

打开 **[127.0.0.1:8078](http://127.0.0.1:8078/)**。在「公司 → 员工」查看岗位，在「FishCore」查看不同档位的模型分工。`Ctrl+C` 停止服务。仅浏览可加 `--readonly`。

## 第一个目标

在全新副本中停止上面的服务，保持虚拟环境激活。在同一个终端执行以下命令。若已有 OpenCode 会话则沿用它，否则为这次本地演示生成临时标识。

```sh
export OPENCODE_SESSION_ID="${OPENCODE_SESSION_ID:-demo-$(python -c 'import uuid; print(uuid.uuid4().hex)')}"
python fish.py project LAB '离线任务板' '项目鱼'
python fish.py create TASK01 '导出任务清单' '只使用示例数据'
python fish.py bind TASK01
python fish.py mandate TASK01 1 LAB backend,tester,review "$(date +%F)" 1
python fish.py goal create TASK01 export 2 first general backend \
  '导出清单；失败后重试' '重复提交只生成一份文件' --auto-steps
python fish.py goal next TASK01 export
python fish.py serve --port 8078 --goal-task TASK01
```

`mandate` 把交办从版本 1 更新为 2，示例授权截至本机当天，最多一次辅助调用。**这些命令只建档、规划和查询，模型调用为零。** `--auto-steps` 用本地规则拆分目标。`goal next` 返回 `readonly: true`、当前步骤与剩余步骤，不会执行导出。

回到工作台点击「目标中心」，可以看到 `0/6`。试着输入「让后端鱼学习外部等待，验收：独立复现迟到回执」，先核对再确认。重启后数据仍在。如果版本或会话变化，用 `python fish.py context` 核对绑定，再用 `python fish.py status` 查询。不要重复创建同名项目。

![工作台：当前交办、进展和用量](docs/workbench.png)

## 团队如何分工

- **项目鱼**由主会话承担，负责界定任务、审查改动、集成与交付。CEO 鱼、统筹鱼、鱼小小和勤务鱼负责资源建议、排单、进度和本机操作。
- **小小鱼、设计鱼、前端鱼和后端鱼**分别负责知识整理、设计、界面和服务实现。
- **测试鱼和评审鱼**分别进行验收与独立回审。质量通过后，涉及发布和权限的决定仍然由所有者做出。

![员工页：按职责展示的团队](docs/roles.png)

岗位是职责与执行规则，不会在启动时拉起 11 个后台进程。可从以下入口了解实现：

- [Goal](core/goals.py)：创建目标、记录证据、暂停和续办。`python fish.py goal --help` 列出可用操作。
- [FishCore](fishcore.py)：职责、三档配置和模型路线。查看[岗位技能](skills/)。
- [交付工作区](core/candidate_tree.py)：`develop` 隔离开发，`verify` 记录版本与测试结果。完整验证依赖 macOS `sandbox-exec`。
- [质量流程](core/quality_gate.py)：核对同版证据和验收结论。详细约定见 [AGENTS.md](AGENTS.md)。

## 使用边界

实际模型派工需要兼容的 OpenCode CLI、相应模型的访问权、有效配额和明确授权。默认关闭自动派工。预设模型名和本机工具路径可能需要按环境调整；先检查 [模型路由](core/router.py) 和 [执行适配器](economy.py)。官方 DeepSeek 接口可从 `DEEPSEEK_API_KEY` 读取密钥。外部服务可能收费，首版未验证所有服务商组合。

本地数据在 `.fish/`，不随源码分发。服务无多用户身份认证，请勿暴露到公网。不要直接分享运行过的目录。详见 [安全说明](SECURITY.md)。

## 参与项目

欢迎提交可复现的问题、文档改进和离线测试。请先阅读 [贡献指南](CONTRIBUTING.md)。本项目采用 [Apache License 2.0](LICENSE)，依赖和外部服务各自适用其许可及条款。

## 一次查看整单目标

在当前绑定会话执行 `python fish.py goal next 交办号`，省略目标名即可按处理顺序查看所有建议。先核对异常回执，再检查已有成果、失败步骤和待办。组内失败次数多的排在前面。加上目标名仍可单独查询。两种查询都不会派工、计费或确认操作。

`core/goals.py` 负责命令与事件，`core/goal_planning.py` 负责读取证据。`core/goal/` 中的纯函数按状态转换、反馈、学习、调度、执行、复查分组；`agenda.py` 只排序。历史账本表名、锁和回执格式保持不变。

`python fish.py goal run 交办号 --targets 目标甲 目标乙`：原会话一次预览最多八个学习目标，按返回的整批指纹加 `--approve 指纹` 确认。经 `core.goals` 复用 `core.goal_queue`，与逐项 `--job` 等价。不能混用 `--resume`，目标变更须重新预览；不自动附带材料或证据。确认后可能调用模型并计费。
