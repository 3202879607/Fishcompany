# 一个 Goal 验收多个工程

适用：单机、单用户、macOS、Python 3.11。只接入已获授权、已人工核对的本地源码。下面的演示创建临时公司、只读规则目录、Git 库和 ZIP。先让库失败，确认联合测试被阻断，然后修正任务副本，重跑、验收、改动产物并检查拒绝。退出时销毁临时公司。

```sh
python scripts/project_demo.py --verify
```

## 接入自己的工程

沿用原终端和 `OPENCODE_SESSION_ID`。以下为新空公司样例，已有任务使用实际编号和版本。

```sh
python fish.py project LAB '工程协作' '项目鱼'
python fish.py create APP '接口升级' '只在本地验证'
python fish.py bind APP
python fish.py mandate APP 1 LAB backend,tester,review "$(date +%F)" 8
python fish.py develop APP 2
python fish.py goal create APP joint 2 init general backend '升级接口' '联合测试通过' --step '构建与联测'
```

在工程之外保存由项目鱼维护的 `projects.json`。键是工程编号，`needs` 指向直接依赖；联合任务必须有一个最终汇总测试工程。清单在确认后按交办、版本、Goal、会话和委托登记，项目内部配置与技能不能授予权限。

```json
{
  "rules":{"mode":"read","path":"/absolute/rules","files":["SKILL.md"],"skills":["SKILL.md"],"write":[],"needs":[],"tests":null,"artifacts":[]},
  "lib":{"mode":"git","path":"/absolute/repo","files":["lib.py","test_lib.py"],"skills":[],"write":["lib.py"],"needs":[],"tests":"unittest","artifacts":["lib.py"]},
  "joint":{"mode":"snapshot","path":"/absolute/check.zip","files":["test_joint.py"],"skills":[],"write":["test_joint.py"],"needs":["rules","lib"],"tests":"unittest","artifacts":["test_joint.py"]}
}
```

`files` 为精确相对路径；`write` 还可列出允许新增的路径。技能文件只读，供对应岗位在本机查阅，不自动执行或发送模型。`read` 只核对资料，不运行代码，依赖它的工程能看到选中的全部资料。`snapshot` 从目录或 ZIP 取文件。`git` 取独立 Git 仓库 HEAD 的已提交文件，忽略未提交修改；为所选文件初始化无远端的独立 task 分支，不共享原库引用。目录、压缩包或 Git 基线变化后需另版登记。不要选入凭据、运行状态、客户资料或生产数据。

```sh
python fish.py goal workspace APP joint open --manifest projects.json
# 逐项核对来源、技能、写集和摘要后，用上一步返回的 approve：
python fish.py goal workspace APP joint open --manifest projects.json --approve <登记摘要>
python fish.py goal workspace APP joint status
python fish.py goal workspace APP joint skills --project rules
```

仅修改返回目录中的授权文件。Git 工程可用 `git --git-dir=<返回目录>/../history/lib --work-tree=<返回目录>/lib diff HEAD` 查看改动。按公司流程交办、独测和审查；外部文件不混入公司源码，不自动向模型发送。

```sh
python fish.py goal workspace APP joint test
python fish.py goal workspace APP joint test --approve <测试摘要>
```

测试指纹包含完整输入与执行环境标识。`unittest` 使用当前 Python 标准库发现测试；`node` 需要本机支持 TAP 的 Node（实测 24）。测试工程从环境变量 `FISH_DEPS` 所指目录按 `工程编号/产物路径` 读取直接依赖。默认从所选源码提取 `artifacts`。如需构建，显式加入 `"build":"build.py"` 并把该文件列入 `files`，脚本须把产物写到 `FISH_OUT`；测试期间同一变量指向只读产物副本。

执行使用本机 sandbox-exec、临时副本、清空的环境、禁止网络和源码写入。单步限 90 秒，最多 16 个工程，单工程及汇总交付各限 64 MiB、4096 个文件。只支持已审查代码；这不是用于运行恶意代码的虚拟机。无依赖自动安装、远端克隆、长期服务或无人值守发布。

看 `passed`、`failed` 和 `blocked`，不能只看命令退出码。独立支路继续执行；修复后重新预览并确认整组测试。`delivery/` 保存逐项日志、产物、改动文件和 `receipt.json`，删除项摘要为 null。失败时可能有部分结果，不可交付。`status` 展示上次结果和输入一致性。通过后执行 `python fish.py verify APP 2 '联合验收说明'`；专业签署、质量验收、回审及 `submit` 仍沿用公司流程。项目、技能、日志和产物变更会使原证据失效。源仓合并、部署和发布须分别授权。保留 `.fish/projects` 原件，不要将其加入版本库。
