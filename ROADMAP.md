# Nolan's AI Assistant roadmap

The [README](README.md) is the guide to what ships today. This page separates the current release from future work.

## Shipped

| Area | Current release |
| --- | --- |
| Local chat | Installed Ollama model picker, streaming, stop, draft recovery, local history, and private chat. History revisions protect newer saves from an older tab. |
| Spreadsheets | Read-only Excel and CSV preview, exact decimal totals, grouping, date and duplicate filters, source ranges, and a confirmed JSON report download. |
| SQLite | Select a standalone reporting snapshot. Browse tables, write or draft SQLite SQL, review it, and run a bounded read-only query. No live database connections. |
| Context and memory | Opt-in workbook summaries and selected text snippets, local keyword search over saved notes, and note links on saved replies. No folder indexing or automatic learning. |
| Windows experience | Dashboard, diagnostics, local autosave, dependency-aware launcher, required Defender scans for selected files, and a local owner login with a rolling activity log. |

See the [first-run tutorial](TUTORIAL.md) for steps and synthetic examples. The app binds to localhost and uses locally installed Ollama models; it does not run shell commands or execute generated SQL automatically.

## Three next improvements

1. **Read-only database connections.** Start with the engine businesses request most. Use a reporting account with access limited to approved tables or views, no stored passwords by default, and the same review-before-run flow.
2. **Reusable report layouts.** Let people save a query or report template separately from its underlying data, then rerun it against a refreshed reporting snapshot.
3. **Local backup and restore.** Offer an explicit backup for saved chats and notes, with a preview before importing or replacing anything. Keep private chat and temporary SQL results out of backups.
