"""Plugin settings (`plugins.entries.vault-memory.settings.*` in config.yaml) with defaults.

Every key can also be overridden by an environment variable (`VAULT_MEMORY_<KEY>`, upper case) for the
CLI and for tests. Paths may use `~`; relative paths resolve against the Hermes home.

`load()` resolves the vault, database and cache paths to absolute paths right away, in the calling thread. A
multi-profile gateway binds each profile's Hermes home in a context variable that a new thread does not
inherit, so resolving later (for example inside the background export thread) would use the wrong profile.
"""
from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Any


def hermes_home() -> Path:
    try:
        from hermes_constants import get_hermes_home  # public plugin API
        return Path(get_hermes_home())
    except Exception:  # running outside Hermes (CLI scripts, tests)
        return Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes")).expanduser()


@dataclass
class Settings:
    vault_path: str = "vault"  # Markdown vault root; point it at an Obsidian vault folder if you use Obsidian
    sessions_folder: str = "Sessions"  # exported session notes go to <vault>/<sessions_folder>/YYYY/MM/
    exclude_sources: list = field(default_factory=lambda: ["cron", "subagent", "oneshot", "tool"])
    exclude_globs: list = field(default_factory=list)  # vault-relative globs the index skips
    extra_scrub_patterns: list = field(default_factory=list)  # extra regexes removed from transcripts
    quiet_minutes: float = 10  # a session idle this long counts as finished
    export_window_days: float = 2  # how far back the incremental export looks
    auto_export: bool = True  # export finished sessions from inside Hermes (throttled hook)
    auto_export_interval_minutes: float = 15
    index_refresh_seconds: float = 60  # vault_search refreshes the index at most this often
    timezone: str = ""  # IANA name for note dates; empty = system local time
    user_label: str = "User"  # speaker label for your turns in notes
    state_db: str = "state.db"  # Hermes session database (read-only)
    cache_dir: str = "cache/vault-memory"  # index + export state

    # -- resolved paths ------------------------------------------------------------------------------
    def _path(self, value: str) -> Path:
        p = Path(value).expanduser()
        return p if p.is_absolute() else hermes_home() / p

    @property
    def vault(self) -> Path:
        return self._path(self.vault_path)

    @property
    def db(self) -> Path:
        return self._path(self.state_db)

    @property
    def cache(self) -> Path:
        return self._path(self.cache_dir)

    @property
    def index_db(self) -> Path:
        return self.cache / "index.sqlite"

    @property
    def export_state(self) -> Path:
        return self.cache / "export-state.json"

    def resolved(self) -> Settings:
        """A copy whose vault, database and cache paths are absolute, resolved against the Hermes home that is
        active now. Later reads never consult the Hermes home again."""
        return replace(self, vault_path=str(self.vault), state_db=str(self.db), cache_dir=str(self.cache))


def load(get: Callable[[str, Any], Any] | None = None) -> Settings:
    """Build Settings from `get(key, default)` (e.g. ctx.get_config), then env overrides, with every path
    resolved against the Hermes home active in the calling thread."""
    s = Settings()
    for f in fields(Settings):
        default = getattr(s, f.name)
        value = get(f.name, default) if get else default
        env = os.environ.get(f"VAULT_MEMORY_{f.name.upper()}")
        if env is not None:
            value = _coerce(env, default)
        if value is not None:
            setattr(s, f.name, value)
    return s.resolved()


def _coerce(raw: str, default: Any) -> Any:
    if isinstance(default, bool):
        return raw.strip().lower() in ("1", "true", "yes", "on")
    if isinstance(default, (int, float)):
        return float(raw)
    if isinstance(default, list):
        raw = raw.strip()
        if raw.startswith("["):
            return json.loads(raw)
        return [x.strip() for x in raw.split(",") if x.strip()]
    return raw
