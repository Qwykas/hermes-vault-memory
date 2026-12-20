"""Load plugin/ as a Hermes plugin package (the way the Hermes loader does) and call register()."""
import importlib.util
import json
import sys
from pathlib import Path

import yaml

from helpers import PLUGIN, ROOT, T0, fixture_db


class FakeCtx:
    def __init__(self, settings: dict):
        self.settings, self.tools, self.hooks, self.skills, self.cli, self.blueprints = settings, {}, {}, {}, {}, {}

    def get_config(self, key, default=None):
        return self.settings.get(key, default)

    def register_tool(self, name, toolset, schema, handler, **kw):
        self.tools[name] = (schema, handler)

    def register_hook(self, name, cb):
        self.hooks[name] = cb

    def register_skill(self, name, path, description=""):
        assert Path(path).exists()
        self.skills[name] = path

    def register_cli_command(self, name, help, setup_fn, handler_fn=None, description=""):
        self.cli[name] = (setup_fn, handler_fn)

    def register_automation_blueprint(self, key, **kw):
        self.blueprints[key] = kw


def load_plugin():
    import types
    sys.modules.setdefault("hermes_plugins", types.ModuleType("hermes_plugins"))  # the loader's namespace
    name = "hermes_plugins.vault_memory_under_test"
    spec = importlib.util.spec_from_file_location(name, PLUGIN / "__init__.py",
                                                  submodule_search_locations=[str(PLUGIN)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_register_matches_manifest(settings):
    mod = load_plugin()
    ctx = FakeCtx({})
    mod.register(ctx)
    m = yaml.safe_load((PLUGIN / "plugin.yaml").read_text())
    assert sorted(ctx.tools) == sorted(m["provides_tools"])
    assert sorted(ctx.hooks) == sorted(m["provides_hooks"])
    assert list(ctx.skills) == ["vault-memory"] and list(ctx.cli) == ["vault-memory"]
    assert sorted(ctx.blueprints) == ["morning-brief", "nightly-digest"]
    for key in ("vault_path", "sessions_folder", "exclude_sources", "auto_export", "timezone"):
        assert key in m["config_schema"], key


def test_tools_end_to_end(settings, tmp_path):
    fixture_db(settings)
    mod = load_plugin()
    ctx = FakeCtx({"vault_path": str(settings.vault), "state_db": settings.state_db, "cache_dir": settings.cache_dir,
                   "timezone": "UTC", "auto_export": False})
    mod.register(ctx)
    from vault_memory.config import load
    from vault_memory.exporter import export
    export(load(ctx.get_config), now=T0)
    search = ctx.tools["vault_search"][1]
    out = search({"query": "staging key", "limit": 3})
    assert "rotate-the-staging-key" in out and str(settings.vault) in out
    assert "error" in json.loads(search({"query": ""}))
    assert "No vault notes matched" in search(json.dumps({"query": "zebra"}))
    act = ctx.tools["vault_activity"][1]({"day": "2026-05-28"})
    assert act.startswith("# Hermes activity for")


def test_auto_export_disabled_does_nothing(settings):
    fixture_db(settings)
    mod = load_plugin()
    ctx = FakeCtx({"vault_path": str(settings.vault), "state_db": settings.state_db, "cache_dir": settings.cache_dir,
                   "auto_export": False})
    mod.register(ctx)
    ctx.hooks["on_session_finalize"]()
    assert not settings.vault.exists()


def test_installed_tree_holds_only_the_plugin():
    """Hermes installs plugin/ alone (catalog `subdir: plugin`); the bake-off harness must stay outside it."""
    import subprocess
    assert sorted(p.name for p in PLUGIN.iterdir() if p.name != "__pycache__") == [
        "README.md", "__init__.py", "plugin.yaml", "skills", "templates", "vault_memory"]
    for f in PLUGIN.rglob("*"):
        assert "bakeoff" not in f.parts and f.name != "sdk_proxy.py", f
        if f.suffix == ".py":
            text = f.read_text()
            assert "import bakeoff" not in text and "from bakeoff" not in text, f
    # Tracked files only: what a clone of the subdirectory actually contains.
    tracked = subprocess.run(["git", "ls-files", "plugin"], cwd=ROOT, capture_output=True, text=True)
    if tracked.returncode == 0 and tracked.stdout:
        assert not [p for p in tracked.stdout.split() if "bakeoff" in p or p.endswith("sdk_proxy.py")]


def test_root_import_alias_runs_the_plugin_code():
    """`python -m bakeoff...` from the repo root imports vault_memory through the alias, from plugin/."""
    import os
    import subprocess
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    r = subprocess.run([sys.executable, "-c", "import vault_memory.index as m; print(m.__file__)"], cwd=ROOT,
                       env=dict(env, PYTHONPATH=str(ROOT)), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert Path(r.stdout.strip()).resolve() == (PLUGIN / "vault_memory" / "index.py").resolve()
