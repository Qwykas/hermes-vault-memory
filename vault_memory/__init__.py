"""Import alias for the bake-off harness; not part of the plugin and never installed.

The plugin lives in `plugin/` (the only folder Hermes installs). The bake-off scripts were published importing
`vault_memory` from the repository root, so this package points its submodule search path at
`plugin/vault_memory/`: `python -m bakeoff...` and the round scripts keep running unchanged, against the same code
the plugin ships.
"""
from pathlib import Path

__path__ = [str(Path(__file__).resolve().parent.parent / "plugin" / "vault_memory")]
