# CodingAgent111 项目协作说明

## 项目用途

这是一个基于 DeepAgents、LangChain 和 codebase-memory-mcp 的 Python 命令行 Coding Agent：
接收用户任务，调用文件/代码索引工具完成项目检查与修改，并通过可选的 Langfuse 进行追踪。

## 目录职责

- `main.py`：命令行 REPL、会话切换、代码索引命令和 Ctrl+C 中断处理。
- `agent.py`：组装模型、文件系统后端、自定义工具、Skills 和项目指令。
- Agent 流程：按任务类型决定是否修改，然后依次执行定位、最小方案、修改、验证和汇总。
- `settings.py`：定位项目根目录，读取 `config/agent.yaml` 和本地环境变量，创建聊天模型。
- `codebase_memory.py`：连接 codebase-memory-mcp，发现项目索引并执行索引更新/状态查询。
- `observability.py`：展示 Agent 事件、记录 Langfuse 追踪并脱敏敏感信息。
- `Tools/`：自定义扩展工具及统一超时、重复调用控制。
  - `apply_patch`：校验后原子应用多文件补丁。
  - `move_file`：在项目内移动或重命名文件。
  - `bash`：在项目根目录执行 Shell 命令并控制超时。
  - `git_status`、`git_diff`：查看 Git 状态和差异。
  - `ToolTimeoutMiddleware`：在同一线程同一轮任务中阻止连续相同签名调用，签名写入 `ToolMessage.additional_kwargs["call_signature"]`。
  - DeepAgents 已提供 `ls`、`read_file`、`write_file`、`edit_file`、`delete`、`glob`、`grep`，项目不重复维护这些工具。
- `config/agent.yaml`：模型和代码索引配置；`config/.env`：本地密钥等环境变量，不读取、不提交。
- `tests/`：Python `unittest` 测试。
- `skills/`：项目级 Skill 目录；`test/AGENTS.md` 是 `test/` 目录的局部协作说明。
- `logs/`：运行日志目录，已在 `.gitignore` 中忽略。

## 运行方法

- 入口文件是 `main.py`；已有项目文档记录的启动命令为 `python main.py`。
- 启动前需要按 `config/agent.yaml` 配置模型，并通过 `config/.env` 或系统环境变量提供运行所需的密钥。
- REPL 支持 `/new` 新建会话、`/index` 更新索引、`/index-status` 查询索引、`/exit` 退出；回答过程中可按 Ctrl+C 中断。

## 测试与验证

在当前已配置的虚拟环境中，已验证以下命令：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m compileall -q main.py agent.py settings.py observability.py codebase_memory.py Tools
git diff --check
```

## 代码风格

- Python 版本要求为 `>=3.13`，依赖由 `pyproject.toml` 和 `uv.lock` 管理。
- 遵循单一职责、避免重复、优先简单实现；使用能表达意图的命名和守卫式返回。
- 源码注释、用户提示和工具描述使用中文；注释只说明业务规则、边界条件或非显而易见的原因。
- 文件读写使用 UTF-8；涉及密钥、令牌、密码等内容时必须脱敏，禁止读取或输出 `config/.env`。
- 变更前先检查调用方和测试，变更后执行相关测试与编译检查。

## 格式化命令

项目未配置 Black、Ruff、autopep8 或 YAPF，当前没有已验证的自动格式化命令。
使用上面的 `git diff --check` 检查空白问题，并保持现有 Python 排版风格。
