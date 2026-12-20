"""Clean Hermes transcript text before it is written to the vault.

Hermes injects context into user turns (recalled memory, plugin route hints, phone-integration notes,
system reminders). Writing those blocks into every session note would make search return the same
boilerplate everywhere, and could copy one memory system's recall into another. This module removes them,
drops inline base64 payloads and compaction summaries, and redacts strings that look like credentials.

Pure stdlib. `scrub(text)` is the only call most code needs.
"""
from __future__ import annotations

import re
from collections.abc import Iterable

# Blocks injected by Hermes or by common plugins. Each is removed in full.
DEFAULT_BLOCKS: tuple[str, ...] = (
    r"<memory-context>.*?</memory-context>",  # memory-provider recall
    r"<omh-context>.*?</omh-context>",  # OMH route hints
    r"<system-reminder>.*?</system-reminder>",
    r"\[Conduit:.*?\]\s*",  # phone integration banner
    r"Conduit notifications:.*?(?:\n\n|$)",
    r"\[System note:.*?\]",
    r"The user hasn't heard from you in a while[^\n]*",
    r"\[Your active task list was preserved across context compression\].*?(?:\n\n|$)",
    r"## Recent work by @[\w-]+.*?(?=\n## |\Z)",  # Kanban dispatcher context
    r"\[OUT-OF-BAND USER MESSAGE[^\]]*\]|\[/OUT-OF-BAND USER MESSAGE\]",
    r"data:[a-z]+/[a-z0-9.+-]+;base64,[A-Za-z0-9+/=]+",  # inline images / files
    r"[A-Za-z0-9+/]{200,}={0,2}",  # any other long base64 run
)

# Messages that are compaction summaries, not real turns. Skipped entirely.
COMPACTION_PREFIXES: tuple[str, ...] = (
    "[CONTEXT COMPACTION",
    "[Context compaction",
    "Summary of earlier conversation",
)

SECRET_RE = re.compile(
    r"(sk-ant-[A-Za-z0-9_-]{10,}|sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,}"
    r"|ghs_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[bpa]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}"
    r"|AIza[0-9A-Za-z_-]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----)",
    re.S,
)
REDACTED = "[REDACTED]"


class Scrubber:
    """Configurable scrubber. `extra_patterns` are regexes (DOTALL) removed after the defaults."""

    def __init__(self, extra_patterns: Iterable[str] = (), redact_secrets: bool = True):
        self.patterns = [re.compile(p, re.S) for p in (*DEFAULT_BLOCKS, *extra_patterns)]
        self.redact_secrets = redact_secrets

    def is_compaction(self, text: str) -> bool:
        return bool(text) and text.lstrip().startswith(COMPACTION_PREFIXES)

    def __call__(self, text: str | None) -> str:
        if not text:
            return ""
        text = str(text).replace("\x00", "")
        for rx in self.patterns:
            text = rx.sub("", text)
        if self.redact_secrets:
            text = SECRET_RE.sub(REDACTED, text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()


_default = Scrubber()


def scrub(text: str | None) -> str:
    """Scrub with the default rules."""
    return _default(text)


def is_compaction(text: str | None) -> bool:
    return _default.is_compaction(text or "")
