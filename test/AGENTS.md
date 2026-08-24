# AGENTS.md — CodingAgent111

本项目是一个基于 **deepagents + LangChain** 的命令行 Coding Agent。
所有代码注释、用户提示均使用**中文**。修改代码时请保持这一约定。

---

## 1. 项目概览

| 项 | 值 |
| --- | --- |
| 名称 | `codingagent111` |
| Python | `>=3.13` |
| 包管理 | `uv`（见 `uv.lock` / `pyproject.toml`） |
| 框架 | `deepagents>=0.7.8`、`langchain>=1.3.16`、`langchain-openai>=1.6.0` |
| 配置 | `config/agent.yaml` + `config/.env`（不提交） |
| 入口 | `python main.py` |

运行模型由 `config/agent.yaml` 的 `model:` 字段决定，私密信息（API Key、Base URL）从 `config/.env` 加载，系统环境变量优先。

---

## 2. 架构

```mermaid
flowchart TD
    A["main.py<br/>CLI REPL"] --> B["agent.py<br/>build_agent()"]
    B --> C["deepagents.create_deep_agent"]
    B --> D["settings.load_model()<br/>LangChain init_chat_model"]
    B --> E["Tools.DEEP_AGENT_TOOLS<br/>自定义工具"]
    B --> F["skills/<br/>项目级 Skills"]
    B --> G["FilesystemBackend<br/>虚拟文件系统"]
    A --> H["observability.AgentObserver<br/>事件显示 + JSONL 日志"]
    H --> I["logs/*.jsonl"]
```

关键点：

- `create_deep_agent` 已内置 `ls / glob / grep / read_file / write_file / edit_file / delete`。
  `DEEP_AGENT_TOOLS` 只注入**不重名**的扩展工具，避免覆盖原生工具及其参数格式。
- 项目指令（`AGENTS.md` / `CLAUDE.md`）由 `agent.py` 的 `load_project_instructions()` 从运行目录向上逐级收集到 `PROJECT_ROOT`，最深目录优先，并直接嵌入系统提示词。
- Skill 目录按 `SKILL_DIRECTORY_CANDIDATES`（`skills` / `.agents/skills` / `.codex/skills`）探测，`create_deep_agent` 启动时读取元数据，Agent 仅在描述匹配当前任务时才读取完整 `SKILL.md`。
- `AgentObserver` 在 `astream_events(version="v2")` 流上实时显示 Agent 输出与工具调用，并对 `api_key / token / password / secret / bearer / sk-...` 等敏感字段脱敏后写入每会话一个的 JSONL 日志。
- 中断：通过 `signal.SIGINT` + LangGraph `RunControl.request_drain()` 实现协作式中断，在下一个安全边界停止；再次 Ctrl+C 升级为强制中断。

---

## 3. 目录结构

```
CodingAgent111/
├── main.py            # CLI 入口：REPL、会话切换、中断处理
├── agent.py           # 构建 Agent：模型、工具、Skill、系统提示词
├── settings.py        # 读取 agent.yaml + .env，init_chat_model
├── observability.py   # AgentObserver：终端显示 + JSONL 日志 + 脱敏
├── pyproject.toml     # 依赖与项目元信息（uv 管理）
├── uv.lock            # 依赖锁文件
├── config/
│   ├── agent.yaml     # 模型配置（model / model_provider / temperature）
│   └── .env           # 私密变量（不入库）
├── skills/            # 项目级 Skills，每个 Skill 一个目录 + SKILL.md
│   └── README.md
├── Tools/
│   ├── __init__.py     # 汇总 ALL_TOOLS / DEEP_AGENT_TOOLS
│   └── Read_tools/     # 具体工具实现
│       ├── list_file_tool.py
│       ├── glob_file_tool.py
│       ├── grep_tool.py
│       ├── read_file_tool.py
│       ├── write_file_tool.py
│       ├── edit_file_tool.py
│       ├── apply_patch_tool.py
│       ├── file_operation_tool.py   # move_file / delete_file
│       ├── git_tool.py              # git_status / git_diff
│       └── bash_tool.py
├── logs/               # 运行日志（不入库）
└── AGENTS.md           # 本文件
```

---

## 4. 工具清单

`Tools/__init__.py` 暴露两个列表：

- `ALL_TOOLS`：全部自研工具（含与原生重名者），仅作汇总参考。
- `DEEP_AGENT_TOOLS`：实际注入 Agent 的工具，仅保留 `apply_patch`、`move_file`、`delete_file`、`bash`、`git_status`、`git_diff`。

| 工具 | 文件 | 用途 |
| --- | --- | --- |
| `list_files` | `list_file_tool.py` | 单层列目录，返回 `[DIR]`/`[FILE]` |
| `glob_files` | `glob_file_tool.py` | 按文件名模式递归匹配，忽略 `.git/__pycache__/node_modules` 等 |
| `grep` | `grep_tool.py` | 正则搜文本内容，忽略大小写 |
| `read_file` | `read_file_tool.py` | 按行号区间读文件，返回带行号输出 |
| `write_file` | `write_file_tool.py` | 创建或完整覆盖文件，自动建父目录 |
| `edit_file` | `edit_file_tool.py` | 精确替换唯一匹配的文本块 |
| `apply_patch` | `apply_patch_tool.py` | 多文件补丁，先全量内存验证再原子落盘 |
| `move_file` | `file_operation_tool.py` | 安全移动/重命名，目标已存在则拒绝 |
| `delete_file` | `file_operation_tool.py` | 仅删普通文件，不删目录 |
| `git_status` | `git_tool.py` | `git status --short` |
| `git_diff` | `git_tool.py` | `git diff`，可选 `--cached` 与路径 |
| `bash` | `bash_tool.py` | Shell 执行，默认超时 60s（1–300s） |

安全约定：所有文件工具均以 `PROJECT_ROOT = Path.cwd().resolve()` 为根，用 `target.relative_to(PROJECT_ROOT)` 校验，拒绝路径逃逸。`bash` 的 `cwd` 也固定为 `PROJECT_ROOT`。

---

## 5. 常用命令

```bash
# 安装依赖（项目使用 uv）
uv sync

# 运行 Agent
python main.py

# 运行中 REPL 指令
#   /new    开启新会话（新 thread_id + 新日志）
#   /exit   退出
#   Ctrl+C  协作中断当前回答（再按一次强制中断）
```

新增工具流程：

1. 在 `Tools/Read_tools/` 下新建 `xxx_tool.py`，使用 `@tool(args_schema=...)`。
2. 在 `Tools/__init__.py` 导入，并按需加入 `DEEP_AGENT_TOOLS`（注意不要与 deepagents 原生工具重名）。

新增 Skill 流程：在 `skills/<name>/SKILL.md` 写 YAML frontmatter（`name`、`description`）+ 正文，重启后由 `create_deep_agent` 自动发现。

---

## 6. 代码风格与约定

- **注释一律用中文**；对外提示信息（`print`）也用中文。
- 工具参数使用 Pydantic `BaseModel` 作为 `args_schema`，描述字段面向 LLM，需清晰给出示例。
- 文件读写统一 `encoding="utf-8"`；读文件用 `errors="replace"` 以容忍异常字节。
- 敏感信息一律脱敏后再展示或写日志（见 `observability._sanitize` / `_clean`）。
- 日志路径：`logs/<时间戳>-<thread_id前8位>.jsonl`，每会话一文件，`logs/` 不入库。

---

## 7. Agent 工作准则

修改代码时遵循：

1. 先用 `list_files` / `glob_files` / `grep` 定位，再用 `read_file` 读取相关片段。
2. 小改动用 `edit_file`（要求 `old_text` 在文件中唯一匹配）；多文件结构化改动用 `apply_patch`；新建文件用 `write_file`。
3. 改完用 `git_diff` 复核，并按需运行测试/编译。
4. 不要读取或输出 `config/.env` 中的密钥；不要把 `logs/` 内容回显给用户。
5. 保持注释与提示为中文。
