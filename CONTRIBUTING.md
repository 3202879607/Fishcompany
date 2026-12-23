# Contributing · 参与贡献

For a first change, reproduce the problem in a fresh checkout. Use synthetic examples. Describe the command, expected result, observed result, Python version and OS. For sensitive reports see [SECURITY.md](SECURITY.md).

1. Follow [README.md](README.md) to set up Python 3.11. Work on a branch.
2. Keep the change focused. Add a test for the normal case and the relevant failure case. Tests must run without API keys, external services or personal data.
3. Run `python -m unittest discover -v`. For interface changes check the first visit, keyboard interaction, narrow screens and recovery from failed requests.
4. Submit a pull request with the reason for the change, verification results and any limitations. Review the staged diff for secrets, local paths, screenshots and runtime files.

Contribute only material you have the right to share under Apache-2.0. Identify any third-party material and its license. Dependencies are installed separately.

欢迎中文或英文提交。请用全新目录复现，附最小示例和测试结果。不要提交真实工作记录、密钥、账号、个人配置或模型会话。变更授权、计费或外发逻辑时，必须覆盖越权拒绝和重复执行。
