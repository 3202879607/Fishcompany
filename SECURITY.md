# Security policy · 安全说明

Fishcompany is a local, single-user application. Run it under a trusted account on a machine you control. It has no multi-user authentication. Do not expose the server using a public listener, reverse proxy, port forwarding or tunnel. `--readonly` disables browser writes; it does not hide data from local readers.

Keep `.fish/`, logs, credentials, database backups, prompts and model replies private. Anyone who controls the OS account can alter local records. Session identifiers and approval fingerprints help prevent accidental cross-task use; they are not a security boundary between users.

Local demos do not require provider keys. Provider calls may incur charges and send task text to third parties. Refreshing resource information may access local tools, credential stores or configured providers. Review the code and the exact outgoing material before enabling integrations. Use a separate OS account for experiments. Do not run model-produced code without review. The macOS verification sandbox is not a general-purpose isolation environment for hostile code.

For a sensitive issue, use GitHub's **Security → Report a vulnerability** if available. Otherwise open an issue requesting a private contact channel, without technical details, logs or identifying information. Include the affected version and a minimal synthetic reproduction in the private report.

本项目仅供受信任的单用户本机使用。请勿开放公网访问或上传运行目录。凭据、提示词、回执、日志和数据库均应保密。敏感问题请通过 GitHub 私密报告提交；入口不可用时，仅公开请求建立私密联系方式。
