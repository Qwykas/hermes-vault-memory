import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugin"  # the folder Hermes installs (catalog `subdir: plugin`)
sys.path.insert(0, str(ROOT))  # bakeoff
sys.path.insert(0, str(PLUGIN))  # vault_memory, the real package (ahead of the root import alias)


T0 = 1_780_000_000.0  # fixed clock for deterministic tests


def make_state_db(path: Path, sessions: list[dict], messages: list[dict]) -> Path:
    """Minimal Hermes-like state.db with the columns the exporter reads."""
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, source TEXT, parent_session_id TEXT, started_at REAL, "
                "ended_at REAL, title TEXT, last_activity_at REAL)")
    con.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT, content TEXT, "
                "tool_calls TEXT, timestamp REAL, _compressed_summary INTEGER, active INTEGER, compacted INTEGER, "
                "message_uid TEXT)")
    for s in sessions:
        con.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?,?)",
                    (s["id"], s.get("source", "cli"), s.get("parent"), s["started_at"], s.get("ended_at"),
                     s.get("title", ""), s.get("last", s["started_at"])))
    for m in messages:
        con.execute("INSERT INTO messages(session_id, role, content, tool_calls, timestamp, _compressed_summary, active, "
                    "compacted, message_uid) VALUES (?,?,?,?,?,?,?,?,?)",
                    (m["sid"], m["role"], m["content"], json.dumps(m["tool_calls"]) if m.get("tool_calls") else None,
                     m["ts"], m.get("summary", 0), m.get("active", 1), m.get("compacted", 0), m.get("uid")))
    con.commit()
    con.close()
    return path


KANBAN_BRIEF = "# Kanban task t_ab12cd34: Rotate the staging key\n\nDo it safely."


def fixture_db(settings, extra_msgs=(), last_cli=T0 - 3600):
    sessions = [
        {"id": "sess-chat-00000001", "source": "cli", "started_at": T0 - 7200, "title": "Release planning",
         "last": last_cli},
        {"id": "sess-kanban-00000002", "source": "kanban", "started_at": T0 - 7000, "ended_at": T0 - 6000,
         "title": "", "last": T0 - 6000},
        {"id": "sess-cron-00000003", "source": "cron", "started_at": T0 - 5000, "ended_at": T0 - 4900,
         "title": "nightly", "last": T0 - 4900},
        {"id": "sess-child-00000004", "source": "cli", "parent": "sess-chat-00000001", "started_at": T0 - 5000,
         "ended_at": T0 - 4800, "title": "child", "last": T0 - 4800},
        {"id": "sess-active-00000005", "source": "cli", "started_at": T0 - 300, "title": "still talking",
         "last": T0 - 60},
    ]
    msgs = [
        {"sid": "sess-chat-00000001", "role": "user", "ts": T0 - 7200, "uid": "u1",
         "content": "Plan the v2.3 release <memory-context>stale recall</memory-context>"},
        {"sid": "sess-chat-00000001", "role": "assistant", "ts": T0 - 7100, "uid": "u2",
         "content": "Tagged v2.3.0 at 9c8b7a6d."},
        {"sid": "sess-chat-00000001", "role": "assistant", "ts": T0 - 7100, "uid": "u2", "active": 0,
         "content": "Tagged v2.3.0 at 9c8b7a6d."},  # replay copy, deduped by uid
        {"sid": "sess-chat-00000001", "role": "user", "ts": T0 - 7050, "uid": "u3", "active": 0, "compacted": 1,
         "content": "Older turn kept after compaction"},
        {"sid": "sess-chat-00000001", "role": "user", "ts": T0 - 7000, "uid": "u4",
         "content": "[CONTEXT COMPACTION] summary of turns"},
        {"sid": "sess-chat-00000001", "role": "assistant", "ts": T0 - 6990, "uid": "u5", "summary": 1,
         "content": "compressed summary row"},
        {"sid": "sess-chat-00000001", "role": "user", "ts": T0 - 6980, "uid": "u6", "active": 0,
         "content": "inactive replay row"},
        {"sid": "sess-kanban-00000002", "role": "user", "ts": T0 - 7000, "content": KANBAN_BRIEF},
        {"sid": "sess-kanban-00000002", "role": "assistant", "ts": T0 - 6000, "content": "",
         "tool_calls": [{"function": {"name": "mcp__hermes__kanban_complete",
                                      "arguments": json.dumps({"summary": "Rotated key; old one revoked."})}}]},
        {"sid": "sess-cron-00000003", "role": "assistant", "ts": T0 - 4900, "content": "cron output"},
        {"sid": "sess-child-00000004", "role": "assistant", "ts": T0 - 4800, "content": "child output"},
        {"sid": "sess-active-00000005", "role": "user", "ts": T0 - 60, "content": "still talking"},
        *extra_msgs,
    ]
    make_state_db(Path(settings.state_db), sessions, msgs)
