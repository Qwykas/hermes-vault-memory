# Security policy

## Reporting a vulnerability

Please report security issues privately through GitHub:
**Security → Report a vulnerability** on this repository
(<https://github.com/roborick/hermes-vault-memory/security/advisories/new>).

Do not open a public issue for a vulnerability. Include what you found, how to reproduce it,
and which version or commit you tested. You should get a first reply within 7 days.

## Scope

- The `vault_memory` plugin and library (session export, transcript scrubber, FTS5/BM25 index).
- The bake-off scripts in `bakeoff/`.

Of particular interest: the transcript scrubber missing a secret or personal detail, search
reading outside the configured vault, and path or SQL injection through notes or queries.

## Supported versions

Only the latest commit on `main` is supported.
