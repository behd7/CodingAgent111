"""汇总 Coding Agent 需要的自定义扩展工具。"""

from Tools.Read_tools.apply_patch_tool import apply_patch
from Tools.Read_tools.bash_tool import bash
from Tools.Read_tools.file_operation_tool import move_file
from Tools.Read_tools.git_tool import git_diff, git_status
from Tools.tool_runtime import ToolTimeoutMiddleware, invoke_tool_with_timeout


# DeepAgents 已提供基础文件操作，因此这里只保留项目特有的扩展能力。
DEEP_AGENT_TOOLS = [
    apply_patch,
    move_file,
    bash,
    git_status,
    git_diff,
]

# 保留旧名称，兼容其他只读取全部自定义工具的调用方。
CUSTOM_TOOLS = DEEP_AGENT_TOOLS
ALL_TOOLS = DEEP_AGENT_TOOLS

__all__ = [
    "ALL_TOOLS",
    "CUSTOM_TOOLS",
    "DEEP_AGENT_TOOLS",
    "ToolTimeoutMiddleware",
    "apply_patch",
    "bash",
    "git_diff",
    "git_status",
    "invoke_tool_with_timeout",
    "move_file",
]
