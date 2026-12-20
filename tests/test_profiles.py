"""Multi-profile gateway: each profile's hooks export that profile's own state.db into its own vault.

Hermes binds the active profile's home in a context variable (`hermes_constants.get_hermes_home()`), and a new
thread starts with an empty context. Here a stand-in `hermes_constants` reads the home from a ContextVar the same
way, the export thread is held until the hook thread has switched to the other profile, and the process-wide
HERMES_HOME points at a third, empty home that neither export may touch.
"""
import contextvars
import sys
import threading
import types
from pathlib import Path

import pytest
from test_plugin import FakeCtx, load_plugin

from helpers import fixture_db

_HOME: contextvars.ContextVar = contextvars.ContextVar("hermes_home_under_test", default=None)


@pytest.fixture
def profile_homes(tmp_path, monkeypatch):
    fallback = tmp_path / "process-home"
    fallback.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(fallback))
    fake = types.ModuleType("hermes_constants")
    fake.get_hermes_home = lambda: Path(_HOME.get() or fallback)
    monkeypatch.setitem(sys.modules, "hermes_constants", fake)
    homes = {}
    for name in ("alpha", "beta"):
        home = tmp_path / name
        home.mkdir()
        fixture_db(types.SimpleNamespace(state_db=str(home / "state.db")))
        homes[name] = home
    return fallback, homes


def _notes(home: Path) -> list[str]:
    return sorted(p.name for p in (home / "vault").rglob("*.md")) if (home / "vault").exists() else []


def test_each_profile_exports_into_its_own_vault(profile_homes):
    fallback, homes = profile_homes
    mod = load_plugin()
    # Relative paths (the defaults): they resolve against whichever Hermes home is active.
    ctx = FakeCtx({"timezone": "UTC", "export_window_days": 100_000, "quiet_minutes": 0})
    mod.register(ctx)

    gate = threading.Event()
    seen: list[tuple[str, str, str]] = []
    real_export = mod.export

    def held_export(st, *a, **kw):
        assert gate.wait(10), "export thread was never released"
        seen.append((str(st.vault), str(st.db), str(st.cache)))
        return real_export(st, *a, **kw)

    mod.export = held_export
    started_before = set(threading.enumerate())
    for name in ("alpha", "beta"):
        token = _HOME.set(str(homes[name]))
        try:
            ctx.hooks["on_session_finalize"]()
        finally:
            _HOME.reset(token)  # the hook thread moves on before the export thread runs
    gate.set()
    for t in set(threading.enumerate()) - started_before:
        if t.name == "vault-memory-export":
            t.join(10)

    assert len(seen) == 2, f"expected one export per profile, got {seen}"
    for name, home in homes.items():
        assert (str(home / "vault"), str(home / "state.db"), str(home / "cache" / "vault-memory")) in seen
        notes = _notes(home)
        assert notes and any("rotate-the-staging-key" in n for n in notes), (name, notes)
        assert (home / "cache" / "vault-memory" / "index.sqlite").exists()
    assert not (fallback / "vault").exists() and not (fallback / "cache").exists()


def test_settings_load_resolves_paths_in_the_calling_context(profile_homes):
    _, homes = profile_homes
    from vault_memory import config

    token = _HOME.set(str(homes["alpha"]))
    try:
        st = config.load()
    finally:
        _HOME.reset(token)
    # Read later (another thread, another profile bound): still alpha's absolute paths.
    token = _HOME.set(str(homes["beta"]))
    try:
        assert st.vault == homes["alpha"] / "vault"
        assert st.db == homes["alpha"] / "state.db"
        assert st.index_db == homes["alpha"] / "cache" / "vault-memory" / "index.sqlite"
        assert all(Path(v).is_absolute() for v in (st.vault_path, st.state_db, st.cache_dir))
    finally:
        _HOME.reset(token)


def test_index_refresh_throttle_is_per_profile(profile_homes, monkeypatch):
    _, homes = profile_homes
    mod = load_plugin()
    ctx = FakeCtx({"timezone": "UTC", "auto_export": False})
    mod.register(ctx)
    for home in homes.values():
        note = home / "vault" / "Notes" / "n.md"
        note.parent.mkdir(parents=True)
        note.write_text(f"# {home.name} note\n\nzebracrossing {home.name}\n")
    search = ctx.tools["vault_search"][1]
    for name, home in homes.items():
        token = _HOME.set(str(home))
        try:
            out = search({"query": "zebracrossing"})
        finally:
            _HOME.reset(token)
        assert f"{name} note" in out, (name, out)
