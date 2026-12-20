"""Command line: `hermes vault-memory <cmd>` inside Hermes, or `python -m vault_memory.cli <cmd>` standalone.

  export [--days N]        export finished sessions to the vault and refresh the index
  index                    refresh the index only
  search <keywords...>     search the vault
  activity [YYYY-MM-DD]    print one day's activity material (input for the nightly digest)
  paths                    print the resolved vault, database and cache paths
"""
from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable

from . import config
from .activity import day_material
from .exporter import export
from .index import VaultIndex


def setup(p: argparse.ArgumentParser) -> None:
    sub = p.add_subparsers(dest="vm_cmd")
    e = sub.add_parser("export", help="export finished sessions to the vault")
    e.add_argument("--days", type=float, default=None, help="look back N days (backfill)")
    sub.add_parser("index", help="refresh the search index")
    s = sub.add_parser("search", help="search the vault")
    s.add_argument("query", nargs="+")
    s.add_argument("--limit", type=int, default=5)
    a = sub.add_parser("activity", help="print one day's activity material")
    a.add_argument("day", nargs="?", default=None)
    sub.add_parser("paths", help="print resolved paths")


def make_handler(get: Callable | None = None) -> Callable:
    def handle(args: argparse.Namespace) -> int:
        st = config.load(get)
        cmd = getattr(args, "vm_cmd", None)
        if cmd == "export":
            print(json.dumps(export(st, days=args.days)))
        elif cmd == "index":
            print(json.dumps(VaultIndex(st.vault, st.index_db, st.exclude_globs).update()))
        elif cmd == "search":
            idx = VaultIndex(st.vault, st.index_db, st.exclude_globs)
            idx.update()
            q = " ".join(args.query)
            print(idx.format(q, idx.search(q, k=args.limit, chars=500)))
        elif cmd == "activity":
            print(day_material(st, args.day))
        elif cmd == "paths":
            print(json.dumps({"vault": str(st.vault), "state_db": str(st.db), "cache": str(st.cache)}, indent=1))
        else:
            print(__doc__)
            return 2
        return 0
    return handle


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="vault-memory", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    setup(p)
    return make_handler()(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
