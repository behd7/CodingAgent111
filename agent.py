from langchain.agents import create_agent
from langgraph.checkpoint.memory import InMemorySaver

from settings import load_model
from Tools import ALL_TOOLS


SYSTEM_PROMPT = """You are a Coding Agent working inside a project.

Use the provided tools to inspect, modify, and verify the project.

Before working on a task:

1. Use glob_files with **/AGENTS.md to find project instructions.
2. Read the AGENTS.md files that apply to the files you will work on.
3. A nested AGENTS.md only applies to its directory and descendants.
4. When multiple AGENTS.md files apply, the deepest one has priority.
5. Use glob_files with **/SKILL.md to discover available Skills.
6. Read the beginning of a SKILL.md to inspect its name and description.
7. If a Skill matches the task, read the complete SKILL.md and follow it.

For code changes, inspect relevant files first, make targeted edits,
and run appropriate tests or checks before reporting completion.
"""


def build_agent():
    """Create the Coding Agent with its model and tools."""

    return create_agent(
        model=load_model(),
        tools=ALL_TOOLS,
        system_prompt=SYSTEM_PROMPT,
        checkpointer=InMemorySaver(),
        name="CodingAgent111"
    )
