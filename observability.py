import json
import re

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    ToolMessage
)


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
        self.streaming_text = []

        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.path = self.log_dir / f"{timestamp}-{thread_id[:8]}.jsonl"
        self._write("session_start")

    def user(self, content: str):
        self._write("user", content=content)

    def error(self, error: Exception):
        self._finish_stream("assistant_partial")
        self._write("error", message=str(error))

    def interrupted(self, reason: str):
        self._finish_stream("assistant_partial")
        self._write("interrupted", reason=reason)

    def close(self):
        self._finish_stream("assistant_partial")
        self._write("session_end")

    def handle(self, update: Any):
        """Display and log one update from agent.stream()."""

        if (
            isinstance(update, tuple)
            and len(update) == 2
        ):

            stream_mode, update = update


            if stream_mode == "messages":
                self._handle_message_chunk(update)
                return


        if not isinstance(update, dict):
            return

        for node_update in update.values():
            if not isinstance(node_update, dict):
                continue

            messages = node_update.get("messages", [])
            if not isinstance(messages, list):
                continue

            for message in messages:
                if isinstance(message, AIMessage):
                    self._handle_ai_message(message)
                elif isinstance(message, ToolMessage):
                    self._handle_tool_message(message)

    def _handle_message_chunk(self, update: Any):
        """Print one visible LLM token from messages stream mode."""

        if not (
            isinstance(update, tuple)
            and len(update) == 2
        ):
            return


        message, _metadata = update


        if not isinstance(message, AIMessageChunk):
            return


        text = self._message_text(message)


        if not text:
            return


        if not self.streaming_text:
            print("\n[Agent]")


        print(
            self._clean(text, TERMINAL_LIMIT),
            end="",
            flush=True
        )


        self.streaming_text.append(text)

    def _handle_ai_message(self, message: AIMessage):
        text = self._message_text(message).strip()
        had_stream = bool(self.streaming_text)


        if had_stream:
            self._finish_stream("assistant", text or None)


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

        if text and not had_stream:
            self._show("Agent", text)
            self._write("assistant", content=text)

    def _handle_tool_message(self, message: ToolMessage):
        name = message.name or "unknown"
        content = self._message_text(message)

        self._show(f"Tool Result: {name}", content)
        self._write(
            "tool_result",
            tool=name,
            tool_call_id=message.tool_call_id,
            content=content
        )

    def _finish_stream(
        self,
        event_type: str,
        final_text: str | None = None
    ):
        """Finish token output and write it once to the log."""

        if not self.streaming_text:
            return


        print()


        content = final_text or "".join(
            self.streaming_text
        )


        self.streaming_text.clear()
        self._write(event_type, content=content)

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
        """Extract visible text from a LangChain message."""

        if isinstance(message.content, str):
            return message.content

        parts = []
        for block in message.content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("text"):
                parts.append(str(block["text"]))
        return "\n".join(parts)
