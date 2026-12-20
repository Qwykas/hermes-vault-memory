# Morning brief (cron prompt template)

Schedule suggestion: `0 7 * * *` (local time). Skills: `vault-memory`.

---

Give me a short morning brief from my vault.

1. Read yesterday's digest note (`vault_search` for "digest <yesterday's date>", or open the path directly).
   If there is none, call `vault_activity` for yesterday.
2. `vault_search` for anything still open: "blocked", "waiting", "needs input", "review".
3. Reply in at most 10 lines: what changed yesterday, what is waiting on me (with links to the notes), and
   anything due today. Quote identifiers exactly. Say "nothing pending" if that is the case.
