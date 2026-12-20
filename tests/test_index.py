import os
import time

import pytest

from vault_memory.index import VaultIndex, best_window, fts_query, keywords, parse_note


def note(path, title, body, date="2026-01-05", source="cli"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'---\ndate: {date}\nsource: {source}\ntitle: "{title}"\n---\n\n# {title}\n\n{body}\n')
    return path


@pytest.fixture
def vault(tmp_path):
    v = tmp_path / "vault"
    note(v / "Sessions/a.md", "Deploy pipeline fix", "We merged PR #812 as 4f1c2d9e after CI passed.")
    note(v / "Sessions/b.md", "Lunch ideas", "Tacos on Friday. The deploy is unrelated.", date="2026-02-01")
    note(v / "Daily/2026-02-01.md", "Daily digest", "Done: rotated the staging key.", source="")
    (v / ".obsidian").mkdir()
    (v / ".obsidian/workspace.md").write_text("deploy deploy deploy")
    return v


def test_keywords_keep_non_ascii_letters():
    # Issue #43: accented letters used to split words ("Prüfung" -> "Pr", "fung").
    assert keywords("Übersetzung") == ["Übersetzung"]
    assert keywords("Prüfung") == ["Prüfung"]
    assert keywords("Können") == ["Können"]
    assert keywords("Straße") == ["Straße"]
    assert keywords("Döner-Preis 12,50 €") == ["Döner-Preis", "12", "50"]
    # Identifier and path queries are unchanged.
    assert keywords("PR #42 f45298c lcm-x snake_case_name") == ["PR", "42", "f45298c", "lcm-x", "snake_case_name"]


def test_search_finds_non_ascii_words(tmp_path):
    v = tmp_path / "vault"
    note(v / "Sessions/de.md", "Notiz", "Die Übersetzung der Prüfung ist fertig.")
    note(v / "Sessions/strasse.md", "Andere", "Können wir die Straße sperren?")
    note(v / "Sessions/en.md", "English", "Nothing German here at all.")
    idx = VaultIndex(v, tmp_path / "idx.sqlite", [])
    idx.update()
    for q, want in [("Übersetzung", "de.md"), ("Prüfung", "de.md"), ("Können", "strasse.md"), ("Straße", "strasse.md")]:
        hits = idx.search(q, k=3, chars=200)
        assert hits and str(hits[0]["path"]).endswith(want), (q, hits)


def test_keywords_drop_stop_words_and_dedupe():
    assert keywords("What did we merge for the Deploy, deploy?") == ["merge", "Deploy"]
    assert fts_query('PR #812 "quoted"') == '"PR" OR "812" OR "quoted"'
    assert fts_query("the and of") == ""


def test_parse_note_front_matter():
    meta, body = parse_note('---\ntitle: "T"\ndate: 2026-01-01\n---\n\nhello', "stem")
    assert meta == {"title": "T", "date": "2026-01-01"} and body == "hello"
    assert parse_note("no front matter", "stem") == ({"title": "stem"}, "no front matter")


def test_update_is_incremental(vault, tmp_path):
    idx = VaultIndex(vault, tmp_path / "idx.sqlite")
    first = idx.update()
    assert first["notes"] == 3 and first["added"] == 3  # .obsidian skipped
    assert idx.update()["added"] == 0  # nothing changed
    p = vault / "Sessions/a.md"
    p.write_text(p.read_text() + "\nfollow-up: reverted\n")
    os.utime(p, (time.time() + 5, time.time() + 5))
    (vault / "Sessions/b.md").unlink()
    r = idx.update()
    assert (r["changed"], r["removed"], r["notes"]) == (1, 1, 2)
    assert idx.search("reverted")[0]["path"] == "Sessions/a.md"
    assert idx.search("Tacos") == []


def test_search_ranks_title_and_returns_excerpt(vault, tmp_path):
    idx = VaultIndex(vault, tmp_path / "idx.sqlite")
    idx.update()
    hits = idx.search("deploy pipeline")
    assert [h["path"] for h in hits][:2] == ["Sessions/a.md", "Sessions/b.md"]
    assert "4f1c2d9e" in hits[0]["excerpt"] and hits[0]["date"] == "2026-01-05"
    assert idx.search("PR 812")[0]["path"] == "Sessions/a.md"


def test_search_filters(vault, tmp_path):
    idx = VaultIndex(vault, tmp_path / "idx.sqlite")
    idx.update()
    assert [h["path"] for h in idx.search("deploy", since="2026-01-31")] == ["Sessions/b.md"]
    assert [h["path"] for h in idx.search("rotated", kind="Daily")] == ["Daily/2026-02-01.md"]
    assert idx.search("deploy", kind="kanban") == []


def test_stemming(vault, tmp_path):
    idx = VaultIndex(vault, tmp_path / "idx.sqlite")
    idx.update()
    assert idx.search("merging")[0]["path"] == "Sessions/a.md"


def test_symlink_outside_vault_is_not_indexed(vault, tmp_path):
    secret = note(tmp_path / "outside/secret.md", "Secret", "password hunter2")
    (vault / "Sessions/link.md").symlink_to(secret)
    idx = VaultIndex(vault, tmp_path / "idx.sqlite")
    idx.update()
    assert idx.search("hunter2") == []


def test_exclude_globs(vault, tmp_path):
    idx = VaultIndex(vault, tmp_path / "idx.sqlite", exclude_globs=["Daily/*"])
    assert idx.update()["notes"] == 2
    assert idx.search("rotated") == []


def test_missing_vault_and_empty_query(tmp_path):
    idx = VaultIndex(tmp_path / "nope", tmp_path / "idx.sqlite")
    assert idx.update()["notes"] == 0
    assert idx.search("the") == []
    assert "No vault notes matched" in idx.format("x", [])


def test_best_window_finds_dense_region():
    body = "filler " * 500 + "needle needle needle " + "filler " * 500
    w = best_window(body, "needle", 200)
    assert "needle" in w and w.startswith("…") and w.endswith("…")
    assert best_window("short", "x", 200) == "short"
