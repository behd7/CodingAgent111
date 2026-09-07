"""Coding Agent 命令行入口。"""

import asyncio
import signal
from collections.abc import AsyncIterator
from uuid import uuid4

from langgraph.errors import GraphDrained
from langgraph.runtime import RunControl

from agent import build_agent
from codebase_memory import CodebaseMemoryManager
from observability import AgentObserver


RECURSION_LIMIT = 50
EXIT_COMMANDS = frozenset({"/exit", "/quit"})


async def _close_stream(stream: AsyncIterator | None) -> None:
    """关闭事件流，避免中断后遗留异步生成器。"""

    close = getattr(stream, "aclose", None)
    if not callable(close):
        return
    try:
        await close()
    except Exception:
        # 清理阶段不应覆盖原始执行结果或中断原因。
        pass


async def run_agent_turn(
    agent,
    user_input: str,
    config: dict,
    observer: AgentObserver,
) -> bool:
    """执行一轮 Agent 对话，并支持 Ctrl+C 协作式中断。"""

    control = RunControl()
    stream: AsyncIterator | None = None
    main_task = asyncio.current_task()
    previous_handler = signal.getsignal(signal.SIGINT)

    def request_interrupt(_signum, _frame) -> None:
        """第一次中断请求安全停止，第二次中断强制取消当前任务。"""

        if control.drain_requested:
            if main_task is not None:
                main_task.cancel()
            return

        control.request_drain("user_interrupt")
        print("\n[中断请求] 正在安全中断当前回答...")

    signal.signal(signal.SIGINT, request_interrupt)
    try:
        stream = agent.astream_events(
            {"messages": [{"role": "user", "content": user_input}]},
            config=config,
            control=control,
            version="v2",
        )
        async for event in stream:
            observer.handle(event)
        return True
    except GraphDrained:
        print("\n[已中断] 当前回答已安全中断。")
        return False
    except asyncio.CancelledError:
        print("\n[已中断] 当前回答已强制中断。")
        return False
    except Exception as error:
        print(f"\nAgent 执行失败：{error}")
        return False
    finally:
        signal.signal(signal.SIGINT, previous_handler)
        await _close_stream(stream)


def _build_run_config(thread_id: str, observer: AgentObserver) -> dict:
    """生成一轮对话的递归限制、会话 ID 和观测配置。"""

    config = {
        "recursion_limit": RECURSION_LIMIT,
        "configurable": {"thread_id": thread_id},
    }
    return observer.configure(config)


def _print_welcome(observer: AgentObserver) -> None:
    """显示 CLI 操作说明。"""

    langfuse_status = "已启用" if observer.enabled else "未配置"
    print(
        "CodingAgent111\n"
        "输入 /new 开始新会话，输入 /exit 退出。\n"
        "输入 /index 更新代码索引，输入 /index-status 查看状态。\n"
        "回答过程中按 Ctrl+C 可以中断当前回答。\n"
        f"Langfuse 追踪：{langfuse_status}"
    )


async def main() -> None:
    """启动 Coding Agent 交互式命令行。"""

    thread_id = str(uuid4())
    observer = AgentObserver(thread_id)
    code_index = CodebaseMemoryManager(event_handler=observer.code_index)

    try:
        agent = await build_agent(code_index)
        _print_welcome(observer)
        while True:
            try:
                user_input = input("\n你：").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n再见。")
                break

            if not user_input:
                continue

            command = user_input.lower()
            if command in EXIT_COMMANDS:
                print("再见。")
                break
            if command == "/new":
                thread_id = str(uuid4())
                observer.set_session(thread_id)
                print("已开始新会话。")
                continue
            if command == "/index":
                await code_index.index()
                continue
            if command == "/index-status":
                await code_index.status()
                continue

            config = _build_run_config(thread_id, observer)
            await run_agent_turn(agent, user_input, config, observer)
    finally:
        observer.close()


if __name__ == "__main__":
    asyncio.run(main())
