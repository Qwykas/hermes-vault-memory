from pathlib import Path

from helpers import T0, fixture_db
from vault_memory.activity import day_material
from vault_memory.exporter import export
from vault_memory.index import VaultIndex


def notes(settings):
    return sorted(p.relative_to(settings.vault).as_posix() for p in settings.vault.rglob("*.md"))


def test_exports_finished_sessions_including_children(settings):
    fixture_db(settings)
    r = export(settings, now=T0)
    assert r["wrote"] == 3 and r["index"]["notes"] == 3
    paths = notes(settings)
    assert any(p.startswith("Sessions/2026/") and p.endswith("-release-planning-00000001.md") for p in paths)
    assert any("t-ab12cd34-rotate-the-staging-key-00000002.md" in p for p in paths)
    text = "\n".join((settings.vault / p).read_text() for p in paths)
    assert "child output" in text
    for absent in ("cron output", "still talking", "stale recall", "summary of turns",
                   "compressed summary row", "inactive replay row"):
        assert absent not in text, absent
    assert text.count("Tagged v2.3.0 at 9c8b7a6d.") == 1
    assert "Older turn kept after compaction" in text


def test_google_session_key_excluded_but_null_key_kept(settings):
    import sqlite3
    from vault_memory.sessions import list_sessions

    fixture_db(settings)
    with sqlite3.connect(settings.state_db) as con:
        con.execute("ALTER TABLE sessions ADD COLUMN session_key TEXT")
        con.execute("UPDATE sessions SET session_key = ? WHERE id = ?",
                    ("agent:google:private", "sess-child-00000004"))
    from vault_memory.sessions import connect
    with connect(settings.state_db) as con:
        ids = {row["id"] for row in list_sessions(con, T0 - 10000)}
    assert "sess-child-00000004" not in ids
    assert "sess-chat-00000001" in ids


def test_note_format(settings):
    fixture_db(settings)
    export(settings, now=T0)
    chat = next(settings.vault.rglob("*release-planning*.md")).read_text()
    assert chat.startswith("---\ndate: ")
    assert "source: cli" in chat and 'title: "Release planning"' in chat and "messages: 3" in chat
    assert "**User** · " in chat and "**Hermes** · " in chat
    kan = next(settings.vault.rglob("*rotate-the-staging-key*.md")).read_text()
    assert "kanban_task: t_ab12cd34" in kan and "**Kanban dispatcher**" in kan
    assert "[kanban_complete]" in kan and "Rotated key; old one revoked." in kan


def test_incremental_and_rewrite_on_continue(settings):
    fixture_db(settings)
    export(settings, now=T0)
    assert export(settings, now=T0)["wrote"] == 0
    # the chat continues later: the note is rewritten in place, not duplicated
    fixture_db_path = Path(settings.state_db)
    fixture_db_path.unlink()
    fixture_db(settings, extra_msgs=[{"sid": "sess-chat-00000001", "role": "user", "ts": T0 - 100,
                                      "content": "one more thing: bump to v2.3.1"}], last_cli=T0 - 100)
    r = export(settings, now=T0 + 3600)
    assert r["wrote"] == 2 and len(notes(settings)) == 4  # chat rewritten + the now-idle session
    assert "v2.3.1" in next(settings.vault.rglob("*release-planning*.md")).read_text()


def test_excluded_sources_setting(settings):
    fixture_db(settings)
    settings.exclude_sources = ["cron", "kanban"]
    export(settings, now=T0)
    assert not any("rotate" in p for p in notes(settings))


def test_search_after_export(settings):
    fixture_db(settings)
    export(settings, now=T0)
    idx = VaultIndex(settings.vault, settings.index_db)
    hits = idx.search("staging key rotated")
    assert hits and "rotate-the-staging-key" in hits[0]["path"] and hits[0]["kind"] == "kanban"


def test_missing_database_is_harmless(settings):
    r = export(settings, now=T0)
    assert r["wrote"] == 0 and r["index"]["notes"] == 0


def test_day_material(settings):
    fixture_db(settings)
    export(settings, now=T0)
    import datetime as dt
    day = dt.datetime.fromtimestamp(T0 - 7200, dt.UTC).date().isoformat()
    m = day_material(settings, day)
    assert m.startswith("# Hermes activity for ") and "3 chat sessions, 1 Kanban" in m
    assert "outcome: [kanban_complete]" in m and "asked: Plan the v2.3 release" in m
    assert "cron output" not in m
