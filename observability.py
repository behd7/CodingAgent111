"""终端事件展示和 Langfuse 追踪。"""

from __future__ import annotations

import json
import os
import re
from time import perf_counter
from typing import Any

from dotenv import load_dotenv
from langchain_core.messages import AIMessage
from langfuse import Langfuse, propagate_attributes
from langfuse.langchain import CallbackHandler
from langfuse.types import (
    MaskOtelSpansParams,
    MaskOtelSpansResult,
    OtelSpanPatch,
)

from settings import CONFIG_DIR


TERMINAL_LIMIT = 1000
AGENT_TAGS = ("coding-agent", "cli")
CODE_INDEX_TAGS = ("coding-agent", "code-index")
SECRET_PATTERN = re.compile(
    r"(?i)(api[_ -]?key|password|secret|token)"
    r"(\s*[:=]\s*)([^\s,}\]]+)"
)


def _redact_text(text: str) -> str:
    """脱敏常见凭据，避免密钥出现在终端或追踪数据中。"""

    text = SECRET_PATTERN.sub(r"\1\2<redacted>", text)
    text = re.sub(r"\bsk-[A-Za-z0-9_-]{10,}\b", "sk-<redacted>", text)
    return re.sub(r"(?i)(bearer\s+)[^\s,}\]]+", r"\1<redacted>", text)


def _mask_otel_spans(*, params: MaskOtelSpansParams) -> MaskOtelSpansResult:
    """在 Langfuse 导出前脱敏所有 Span 的字符串属性。"""

    patches: dict[str, OtelSpanPatch] = {}
    for identifier, span in params.spans.items():
        replacements = {
            key: masked
            for key, value in span.attributes.items()
            if isinstance(value, str)
            if (masked := _redact_text(value)) != value
        }
        if replacements:
            patches[identifier] = OtelSpanPatch(set_attributes=replacements)
    return MaskOtelSpansResult(span_patches=patches)


def _load_langfuse_credentials() -> tuple[str, str] | None:
    """加载可选的 Langfuse 凭据；缺少任一密钥时保持关闭。"""

    load_dotenv(CONFIG_DIR / ".env", override=False)
    public_key = os.getenv("LANGFUSE_PUBLIC_KEY")
    secret_key = os.getenv("LANGFUSE_SECRET_KEY")
    if not public_key or not secret_key:
        return None
    return public_key, secret_key


class AgentObserver:
    """实时展示 Agent 事件，并按会话写入可选的 Langfuse 追踪。"""

    def __init__(self, thread_id: str) -> None:
        self.thread_id = thread_id
        self._streaming = False
        self._stream_buffer: list[str] = []
        self._tool_started_at: dict[str, float] = {}
        self.langfuse: Langfuse | None = None
        self.callback: CallbackHandler | None = None

        credentials = _load_langfuse_credentials()
        if credentials is None:
            return
        public_key, secret_key = credentials

        self.langfuse = Langfuse(
            public_key=public_key,
            secret_key=secret_key,
            base_url=os.getenv("LANGFUSE_BASE_URL") or None,
            mask_otel_spans=_mask_otel_spans,
        )
        self.callback = CallbackHandler(public_key=public_key)

    @property
    def enabled(self) -> bool:
        return self.callback is not None

    def set_session(self, thread_id: str) -> None:
        """切换会话并先提交旧会话的追踪数据。"""

        self.flush()
        self.thread_id = thread_id

    def configure(self, config: dict) -> dict:
        """向 Runnable 配置附加 Langfuse 回调和会话元数据。"""

        if self.callback is None:
            return config

        configured = dict(config)
        configured["callbacks"] = [
            *configured.get("callbacks", []),
            self.callback,
        ]
        configured["metadata"] = {
            **configured.get("metadata", {}),
            "langfuse_session_id": self.thread_id,
            "langfuse_tags": list(AGENT_TAGS),
        }
        configured.setdefault("run_name", "CodingAgent111 turn")
        return configured

    def flush(self) -> None:
        if self.langfuse is not None:
            self.langfuse.flush()

    def close(self) -> None:
        if self.langfuse is not None:
            self.langfuse.shutdown()

    def code_index(
        self,
        *,
        event: str,
        message: str,
        show: bool = True,
        **data: Any,
    ) -> None:
        """展示并追踪代码索引生命周期事件。"""

        if show:
            self._show("Code Index", message)
        if self.langfuse is None:
            return

        level = "ERROR" if event.endswith("error") else "DEFAULT"
        with propagate_attributes(
            session_id=self.thread_id,
            tags=list(CODE_INDEX_TAGS),
        ):
            self.langfuse.create_event(
                name=f"code-index.{event}",
                input=data or None,
                output=message,
                level=level,
            )

    def handle(self, event: Any) -> None:
        """处理一条 ``astream_events(version='v2')`` 事件。"""

        if not isinstance(event, dict):
            return

        event_type = event.get("event")
        name = event.get("name", "")
        data = event.get("data") or {}
        if event_type == "on_chat_model_stream":
            self._handle_model_stream(data.get("chunk"))
        elif event_type == "on_chat_model_end":
            self._handle_model_end(data.get("output"))
        elif event_type == "on_tool_start":
            run_id = str(event.get("run_id", ""))
            if run_id:
                self._tool_started_at[run_id] = perf_counter()
        elif event_type == "on_tool_end":
            self._show_tool_result(name, data.get("output"), event.get("run_id"))
        elif event_type == "on_tool_error":
            self._tool_duration(event.get("run_id"))
            self._show(f"Tool Error: {name}", data.get("error"))

    def _handle_model_stream(self, chunk: Any) -> None:
        text = self._message_text(chunk)
        if not text:
            return
        if not self._streaming:
            print("\n[Agent]")
            self._streaming = True
        print(text, end="", flush=True)
        self._stream_buffer.append(text)

    def _handle_model_end(self, output: Any) -> None:
        streamed_text = "".join(self._stream_buffer)
        self._stream_buffer.clear()
        if self._streaming:
            print()
            self._streaming = False
        if isinstance(output, AIMessage):
            self._handle_ai_message(output, streamed_text)

    def _show_tool_result(self, name: str, output: Any, run_id: Any) -> None:
        """展示工具结果和耗时，帮助定位慢工具或失败工具。"""

        content = self._message_text(output)
        duration_ms = self._tool_duration(run_id)
        title = f"Tool Result: {name}"
        if duration_ms is not None:
            title += f" ({duration_ms} ms)"
        self._show(title, content)

    def _handle_ai_message(self, message: AIMessage, streamed_text: str) -> None:
        for tool_call in message.tool_calls:
            self._show(
                f"Tool Call: {tool_call.get('name', 'unknown')}",
                tool_call.get("args", {}),
                json_value=True,
            )

        text = self._message_text(message).strip() or streamed_text.strip()
        if text and not streamed_text:
            self._show("Agent", text)

    def _show(self, title: str, value: Any, json_value: bool = False) -> None:
        if json_value:
            value = json.dumps(value, ensure_ascii=False, indent=2, default=str)

        text = _redact_text(str(value))
        if len(text) > TERMINAL_LIMIT:
            text = text[:TERMINAL_LIMIT] + "\n... <truncated>"
        print(f"\n[{title}]\n{text}")

    def _tool_duration(self, run_id: Any) -> int | None:
        started_at = self._tool_started_at.pop(str(run_id or ""), None)
        if started_at is None:
            return None
        return round((perf_counter() - started_at) * 1000)

    @staticmethod
    def _message_text(message: Any) -> str:
        """提取字符串或 LangChain 内容块中的可展示文本。"""

        if message is None:
            return ""
        if isinstance(message, str):
            return message

        content = getattr(message, "content", message)
        if isinstance(content, str):
            return content
        if isinstance(content, dict):
            return str(content["text"]) if content.get("text") else str(content)
        if not isinstance(content, (list, tuple)):
            return str(content)

        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("text"):
                parts.append(str(block["text"]))
        return "\n".join(parts)
