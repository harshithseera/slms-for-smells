"""Stop when the server cuts off a prompt, instead of using an answer to half a prompt.

Ollama drops part of a prompt that doesn't fit, returns a normal answer and reports only the
tokens it kept: about half the context window (8,410 sent, 4,098 kept, with an 8,192 window).
"""
from __future__ import annotations

from smells.core.models import ChatModel, ChatResult

# Qwen used 2.8 characters per token on code, and English is about 4-4.5. A cut prompt looks
# much higher: at least twice its real value, because about half of its tokens are missing.
MAX_CHARS_PER_TOKEN = 5.0
MIN_CHARS = 4000  # the ratio is unreliable for short prompts, which always fit


class PromptTruncated(RuntimeError):
    """A setup problem, not a model failure: models.failure_kind() returns "pipeline"."""


class TruncationGuard:
    """Wraps a chat model. `unchecked` counts long prompts with no reported token count."""

    def __init__(self, model: ChatModel):
        self.model = model
        self.name = model.name
        self.unchecked = 0

    def chat(self, messages, tools=None, json_mode=False) -> ChatResult:
        out = self.model.chat(messages, tools=tools, json_mode=json_mode)
        chars = sum(len(m.get("content") or "") for m in messages)
        if chars < MIN_CHARS:
            return out
        if not out.tokens_in:
            self.unchecked += 1
        elif chars / out.tokens_in > MAX_CHARS_PER_TOKEN:
            raise PromptTruncated(f"{self.name}: sent {chars} characters but only {out.tokens_in} tokens were "
                                  "processed, so the prompt was probably cut off. Raise the context window "
                                  "(Ollama: OLLAMA_CONTEXT_LENGTH) and run it again.")
        return out
