# Contributing

Thanks for helping. This repo has two parts: the vault-memory plugin in `plugin/` (the only folder
Hermes installs) and the memory bake-off that motivated it. Small, focused pull requests are easiest to review.

## Ways to help

- **Report a plugin bug.** Use the bug report template.
- **Suggest a memory system to test.** Use the "Test a memory system" template. Systems that
  run locally and have a Hermes plugin or a documented API are easiest to add.
- **Question a result.** Open an issue or a discussion that points to the report section and
  question ID. Corrections are logged, not quietly edited.
- **Security or privacy problems**, including the scrubber missing a secret or personal detail:
  report them privately. See [SECURITY.md](SECURITY.md). Don't open a public issue.

## Development

```sh
uv venv && uv pip install pytest pyyaml ruff
.venv/bin/ruff check . && .venv/bin/pytest
```

CI runs the same commands on Python 3.11–3.13, and `ci-ok` must pass before a PR can merge.
Changes to `main` go through pull requests and are squash-merged.

## Pull request guidelines

- Add or update tests for plugin changes (scrubber, indexer, search, export).
- Keep the plugin dependency-free; `dependencies = []` in `pyproject.toml` is intentional.
- Keep everything the plugin needs at runtime inside `plugin/`, and nothing else: no bake-off code,
  proxies or test fixtures there.
- Use commit messages like `feat(scope): ...`, `fix(scope): ...` or `chore(scope): ...`.
- Never commit real chat transcripts, vault notes, credentials or personal data. The published
  questions and gold answers are scrubbed; keep it that way.

## Bake-off changes

- Scripts under `bakeoff/round*/` and `bakeoff/adapters/` are kept as they were run, so the
  published numbers stay reproducible. Fix bugs in a new script or round rather than rewriting
  a published one, and note it in that round's README.
- Frozen questions and gold answers are not edited. Stale or wrong gold goes in an errata entry
  with a dated source.
- Report the score spread across repeated runs, not just a single number.

## License

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).
