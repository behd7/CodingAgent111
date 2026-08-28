from Tools.Read_tools.apply_patch_tool import apply_patch
from Tools.Read_tools.bash_tool import bash
from Tools.Read_tools.edit_file_tool import edit_file
from Tools.Read_tools.file_operation_tool import (
    delete_file,
    move_file
)
from Tools.Read_tools.git_tool import git_diff, git_status
from Tools.Read_tools.glob_file_tool import glob_files
from Tools.Read_tools.grep_tool import grep
from Tools.Read_tools.list_file_tool import list_files
from Tools.Read_tools.read_file_tool import read_file
from Tools.Read_tools.write_file_tool import write_file
from Tools.tool_runtime import (
    ToolTimeoutMiddleware,
    invoke_tool_with_timeout,
)


# Agent 使用的完整工具列表。
# 以后增加新工具时，只需要在这里导入并加入列表。
ALL_TOOLS = [
    list_files,
    glob_files,
    grep,
    read_file,
    write_file,
    edit_file,
    apply_patch,
    move_file,
    delete_file,
    bash,
    git_status,
    git_diff
]


# create_deep_agent 已经提供 ls、glob、grep、read_file、
# write_file、edit_file 和 delete。这里只注入不重名的扩展工具，
# 避免覆盖 DeepAgents 原生工具及其参数格式。
DEEP_AGENT_TOOLS = [
    apply_patch,
    move_file,
    delete_file,
    bash,
    git_status,
    git_diff,
]
