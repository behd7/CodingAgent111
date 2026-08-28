import asyncio
import signal

from uuid import uuid4

from langgraph.errors import GraphDrained
from langgraph.runtime import RunControl

from agent import build_agent
from codebase_memory import CodebaseMemoryManager
from observability import AgentObserver


async def run_agent_turn(
    agent,
    user_input: str,
    config: dict,
    observer: AgentObserver
) -> bool:
    """Run one Agent turn with LangGraph cooperative interruption."""

    stream = None
    control = RunControl()
    previous_handler = signal.getsignal(signal.SIGINT)
    main_task=asyncio.current_task()


    def request_interrupt(_signum, _frame):
        """Ask LangGraph to stop at the next safe graph boundary."""

        if control.drain_requested:
            main_task.cancel()
            return

        control.request_drain("user_interrupt")
        print("\n[Interrupt Requested] 正在安全中断当前回答...")


    signal.signal(signal.SIGINT, request_interrupt)


    try:

        stream = agent.astream_events(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": user_input
                    }
                ]
            },
            config=config,
            control=control,
            version="v2"
        )


        async for event in stream:
            observer.handle(event)


        return True


    except GraphDrained as e:

        print("\n[Interrupted] 当前回答已中断。")
        return False


    except asyncio.CancelledError:

        print("\n[Interrupted] 当前回答已强制中断。")
        return False


    except Exception as e:

        print(f"\nAgent execution failed: {e}")
        return False


    finally:

        signal.signal(signal.SIGINT, previous_handler)
        close = getattr(stream, "aclose", None)


        if callable(close):

            try:
                await close()
            except Exception:
                pass


async def main():
    """Run the Coding Agent command-line interface."""

    thread_id = str(uuid4())
    observer = AgentObserver(thread_id)
    code_index = CodebaseMemoryManager(
        event_handler=observer.code_index,
    )
    agent = await build_agent(code_index)


    print("CodingAgent111")
    print("输入 /new 开始新会话，输入 /exit 退出。")
    print("输入 /index 更新代码索引，输入 /index-status 查看状态。")
    print("回答过程中按 Ctrl+C 可以中断当前回答。")
    print(
        "Langfuse 追踪: "
        + ("已启用" if observer.enabled else "未配置")
    )


    try:

        while True:

            try:
                user_input = input("\nYou: ").strip()


            except (EOFError, KeyboardInterrupt):

                print("\nBye.")
                break


            if not user_input:
                continue


            if user_input.lower() in {"/exit", "/quit"}:

                print("Bye.")
                break


            if user_input.lower() == "/new":

                thread_id = str(uuid4())
                observer.set_session(thread_id)

                print("已开始新会话。")
                continue


            if user_input.lower() == "/index":

                await code_index.index()
                continue


            if user_input.lower() == "/index-status":

                await code_index.status()
                continue


            config = {
                "recursion_limit": 50,
                "configurable": {
                    "thread_id": thread_id
                }
            }
            config = observer.configure(config)


            await run_agent_turn(
                agent,
                user_input,
                config,
                observer
                )


    finally:

        observer.close()


if __name__ == "__main__":
    asyncio.run(main())
