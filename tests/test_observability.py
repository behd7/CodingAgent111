"""Langfuse observability integration tests."""

import os
import unittest
from unittest.mock import MagicMock, patch

from observability import AgentObserver, _redact_text


class AgentObserverTest(unittest.TestCase):
    @patch.dict(
        os.environ,
        {"LANGFUSE_PUBLIC_KEY": "", "LANGFUSE_SECRET_KEY": ""},
        clear=False,
    )
    def test_langfuse_is_optional(self):
        observer = AgentObserver("thread-1")
        config = {"configurable": {"thread_id": "thread-1"}}

        self.assertFalse(observer.enabled)
        self.assertIs(observer.configure(config), config)

    @patch("observability.CallbackHandler")
    @patch("observability.Langfuse")
    @patch("observability.propagate_attributes")
    @patch.dict(
        os.environ,
        {
            "LANGFUSE_PUBLIC_KEY": "pk-test",
            "LANGFUSE_SECRET_KEY": "sk-test-secret",
            "LANGFUSE_BASE_URL": "https://langfuse.example.com",
        },
        clear=False,
    )
    def test_callback_and_session_are_added_to_config(
        self,
        propagate_attributes,
        langfuse_class,
        handler_class,
    ):
        client = MagicMock()
        callback = MagicMock()
        langfuse_class.return_value = client
        handler_class.return_value = callback
        propagate_attributes.return_value.__enter__ = MagicMock()
        propagate_attributes.return_value.__exit__ = MagicMock(
            return_value=False,
        )
        observer = AgentObserver("thread-1")

        config = observer.configure({"recursion_limit": 50})

        self.assertEqual(config["callbacks"], [callback])
        self.assertEqual(
            config["metadata"]["langfuse_session_id"],
            "thread-1",
        )
        self.assertIn("coding-agent", config["metadata"]["langfuse_tags"])

        observer.code_index(
            event="index_end",
            message="索引完成",
            show=False,
            duration_ms=123,
        )
        client.create_event.assert_called_once_with(
            name="code-index.index_end",
            input={"duration_ms": 123},
            output="索引完成",
            level="DEFAULT",
        )

        observer.set_session("thread-2")
        self.assertEqual(observer.thread_id, "thread-2")
        client.flush.assert_called_once()

        observer.close()
        client.shutdown.assert_called_once()

    def test_secret_values_are_redacted(self):
        text = "api_key=abc123 token: xyz bearer credential sk-abcdefghijk"

        redacted = _redact_text(text)

        self.assertNotIn("abc123", redacted)
        self.assertNotIn("xyz", redacted)
        self.assertNotIn("credential", redacted)
        self.assertNotIn("abcdefghijk", redacted)


if __name__ == "__main__":
    unittest.main()
