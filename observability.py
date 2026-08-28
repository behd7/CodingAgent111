import json
import re

from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any

from langchain_core.messages import AIMessage


LOG_DIR = Path(__file__).parent.resolve() / "logs"
TERMINAL_LIMIT = 1000
LOG_LIMIT = 20000

SECRET_PATTERN = re.compile(
    r"(?i)(api[_ -]?key|password|secret|token)"
    r"(\s*[:=]\s*)([^\s,}\]]+)"
)


class AgentObserver:
    """Display Agent events and save one JSONL log per session."""

    def __init__(self, thread_id: str, log_dir: str | Path = LOG_DIR):
        self.thread_id = thread_id
        self.log_dir = Path(log_dir).resolve()
        self.write_error_reported = False
        self._streaming = False
        self._stream_buffer: list[str] = []
        self._tool_started_at: dict[str, float] = {}

        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.path = self.log_dir / f"{timestamp}-{thread_id[:8]}.jsonl"
        self._write("session_start")

    def user(self, content: str):
        self._write("user", content=content)

    def error(self, error: Exception):
        self._write("error", message=str(error))

    def interrupted(self, reason: str):
        self._write("interrupted", reason=reason)

    def command(self, name: str):
        self._write("command", name=name)

    def code_index(
        self,
        *,
        event: str,
        message: str,
        show: bool = True,
        **data: Any,
    ):
        """Display and log a code-index lifecycle event."""

        if show:
            self._show("Code Index", message)
        self._write(
            "code_index",
            event=event,
            message=message,
            **data,
        )

    def close(self):
        self._write("session_end")

    def handle(self, event: Any):
        """Display and log one event from agent.astream_events()."""

        if not isinstance(event, dict):
            return

        event_type = event.get("event")
        name = event.get("name", "")
        data = event.get("data") or {}

        if event_type == "on_chat_model_stream":
            chunk = data.get("chunk")
            text = self._message_text(chunk)
            if not text:
                return
            if not self._streaming:
                print("\n[Agent]")
                self._streaming = True
            print(text, end="", flush=True)
            self._stream_buffer.append(text)

        elif event_type == "on_chat_model_end":
            streamed_text = "".join(self._stream_buffer)
            self._stream_buffer.clear()
            if self._streaming:
                print()
                self._streaming = False
            output = data.get("output")
            if isinstance(output, AIMessage):
                self._handle_ai_message(output, streamed_text=streamed_text)

        elif event_type == "on_tool_start":
            run_id = str(event.get("run_id", ""))
            if run_id:
                self._tool_started_at[run_id] = perf_counter()

        elif event_type == "on_tool_end":
            output = data.get("output")
            content = self._message_text(output)
            duration_ms = self._tool_duration(event.get("run_id"))
            title = f"Tool Result: {name}"
            if duration_ms is not None:
                title += f" ({duration_ms} ms)"
            self._show(title, content)
            self._write(
                "tool_result",
                tool=name,
                content=content,
                duration_ms=duration_ms,
            )

        elif event_type == "on_tool_error":
            duration_ms = self._tool_duration(event.get("run_id"))
            error = data.get("error")
            self._show(f"Tool Error: {name}", error)
            self._write(
                "tool_error",
                tool=name,
                message=str(error),
                duration_ms=duration_ms,
            )


    def _handle_ai_message(self, message: AIMessage, streamed_text: str = ""):
        for tool_call in message.tool_calls:
            name = tool_call.get("name", "unknown")
            arguments = tool_call.get("args", {})

            self._show(f"Tool Call: {name}", arguments, json_value=True)
            self._write(
                "tool_call",
                tool=name,
                tool_call_id=tool_call.get("id"),
                arguments=arguments
            )

        text = self._message_text(message).strip() or streamed_text.strip()
        if text:
            if not streamed_text:
                self._show("Agent", text)
            self._write("assistant", content=text)

    def _show(self, title: str, value: Any, json_value: bool = False):
        """Print one terminal event with redaction and truncation."""

        if json_value:
            value = json.dumps(
                self._sanitize(value),
                ensure_ascii=False,
                indent=2,
                default=str
            )

        print(f"\n[{title}]")
        print(self._clean(str(value), TERMINAL_LIMIT))

    def _tool_duration(self, run_id: Any) -> int | None:
        started_at = self._tool_started_at.pop(str(run_id or ""), None)
        if started_at is None:
            return None
        return round((perf_counter() - started_at) * 1000)

    def _write(self, event_type: str, **data: Any):
        """Write one safe log event without interrupting the Agent."""

        record = self._sanitize({
            "time": datetime.now(timezone.utc).isoformat(),
            "thread_id": self.thread_id,
            "type": event_type,
            **data
        })

        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as log_file:
                log_file.write(
                    json.dumps(record, ensure_ascii=False, default=str)
                    + "\n"
                )
        except OSError as e:
            if not self.write_error_reported:
                print(f"[Log Warning] Failed to write log: {e}")
                self.write_error_reported = True

    def _sanitize(self, value: Any, key: str = "") -> Any:
        """Recursively redact secrets and limit string values."""

        normalized_key = key.lower().replace("-", "_")
        secret_suffixes = (
            "api_key",
            "apikey",
            "authorization",
            "password",
            "secret",
            "token"
        )

        if normalized_key.endswith(secret_suffixes):
            return "<redacted>"
        if isinstance(value, dict):
            return {
                str(item_key): self._sanitize(item_value, str(item_key))
                for item_key, item_value in value.items()
            }
        if isinstance(value, (list, tuple)):
            return [self._sanitize(item) for item in value]
        if isinstance(value, str):
            return self._clean(value, LOG_LIMIT)
        return value

    @staticmethod
    def _clean(text: str, limit: int) -> str:
        """Redact secrets in text and truncate long content."""

        text = SECRET_PATTERN.sub(r"\1\2<redacted>", text)
        text = re.sub(
            r"\bsk-[A-Za-z0-9_-]{10,}\b",
            "sk-<redacted>",
            text
        )
        text = re.sub(
            r"(?i)(bearer\s+)[^\s,}\]]+",
            r"\1<redacted>",
            text
        )

        if len(text) <= limit:
            return text
        return (
            text[:limit]
            + f"\n... <truncated {len(text) - limit} characters>"
        )

    @staticmethod
    def _message_text(message: Any) -> str:
        """Extract visible text from a LangChain message or raw value."""

        if message is None:
            return ""
        if isinstance(message, str):
            return message

        content = getattr(message, "content", None)
        if content is None:
            return str(message)
        if isinstance(content, str):
            return content

        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("text"):
                parts.append(str(block["text"]))
        return "\n".join(parts)
