# Nolan's AI Assistant

A Windows-first local workspace for Ollama chat, Excel/CSV reports, and read-only SQLite analysis. Use your installed models to chat and draft SQL; the app calculates spreadsheet totals and query results without the model. Developed separately from Perseverance.

**New here?** Follow the [first-run Windows tutorial](TUTORIAL.md) for setup, your first chat, and hands-on Excel and SQLite examples.

## Start on Windows

1. Install [Ollama](https://ollama.com/download) and [Python 3.11 or newer](https://www.python.org/downloads/). Start Ollama with at least one local model installed.
2. Clone or download this repository. Double-click **start.cmd**, or run it from PowerShell:

       .\start.cmd

3. The launcher installs dependencies into a project-local virtual environment on first run and refreshes them when requirements change. The app opens [http://127.0.0.1:8765](http://127.0.0.1:8765). Leave the command window open while using it; press Ctrl+C there to stop it.

4. On first launch, create a username and a unique passphrase of at least 15 characters. Use that login thereafter. Existing saved work stays in place. **Lock workspace** signs out the current browser; sessions also expire after 20 minutes without a protected app request or when the launcher stops.

The app prefers `qwen3.8:27b` if installed. Otherwise choose any listed local model. Register custom models in Ollama first using the [Ollama import guide](https://docs.ollama.com/import), then select **Refresh models**. The app does not download a model or switch to a cloud model.

## Find your tools

After signing in, **Home** shows color-coded cards for Chat, Excel & CSV, SQLite, Reference files, Saved Memory, Activity log, and Diagnostics. Use the navigation bar to move between pages. Switching pages in the same tab keeps drafts, selected files, and current results in place. Reloading still follows the regular autosave and private-chat rules.

## What works

- **Workspace status (Home):** see the local model count, selected model, last completed reply time in this tab, saved chats, and the latest spreadsheet total and source range. Empty states are labeled rather than displayed as zero.

- **Chat:** model picker, streamed replies, Stop, local conversation history, and New Chat / Delete Chat. If a reply fails or is stopped, the unsaved prompt returns to the composer.
- **Excel and CSV:** select a file, worksheet, header row, and optionally a range. Preview the columns, then choose an amount, category, date filter, and duplicate policy. The app calculates Decimal totals, flags blanks and duplicates, and reports the source cell range. To compare two periods, run the same report with each date filter. The source file is never edited. Formula results are not recalculated; cached results can be stale and unavailable results are counted, not silently replaced with zero.
- **File context in chat:** opt into including a completed spreadsheet report, or matching snippets from explicitly selected text or Markdown files. Files are not automatically indexed or pushed to the model. Context keywords are matched locally; model-generated answers can still be wrong. Check the displayed cell references and line numbers.
- **Export:** review a completed report and confirm downloading a separate JSON file. There is no server-side write to the workbook or export folder.

## SQLite analyzer

Choose a standalone `.sqlite`, `.sqlite3`, or `.db` reporting snapshot, up to 6 MiB and 32 ordinary tables. Write a read-only `SELECT` or describe the columns, filters, grouping, labels, and sort order you want. Optional Ollama drafting receives your request and selected table and column definitions, not database rows. A draft can be wrong: review or edit it, then run it yourself. SQL previews are limited to 100 rows and 48 columns and are not saved. No live PostgreSQL, MySQL, or SQL Server support. See the [SQLite tutorial](TUTORIAL.md#query-a-sqlite-backup).

## Saved Memory and autosave

- **Remember a note:** in **Saved Memory**, enter a title and short note, then select **Save note**. In a regular conversation, leave **Use saved memory in this message** checked. The assistant searches the notes locally, gives Ollama short relevant excerpts, and shows the source labels below the conversation. Saved replies also keep note links, not copies of note excerpts. Reopen the conversation to see the sources that are still available. You can turn this off for any message or use **Forget note** to remove a note from future searches. Forgetting a note does not remove earlier answers that quoted it.
- **How retrieval works:** this is local keyword-based retrieval augmented generation (RAG), using SQLite full-text search. It does not train or update the model, use a vector service, or learn automatically from your chats and files. Up to four matches are sent per turn. Use specific terms from the note when asking about it. Notes are stored in `memory.sqlite3` alongside local chat history; it is not encrypted storage.
- **Autosave:** ordinary completed chats and saved notes are stored on your PC. The draft chat message, draft note, and latest completed spreadsheet report are also kept in the same browser and restored when you reload at the same local address. This does not retain the original workbook, restore a reply that was stopped, copy data to the cloud, or replace backups. **Clear saved report** removes the browser copy, not downloaded files. Clearing browser site data removes drafts and the saved report.
- **Private Chat:** the app neither retrieves saved notes nor autosaves new work in private mode. Starting it does not erase your existing saved history or normal drafts.

## Security and privacy

- **Browser request protection:** the app remains on localhost. Its UI receives a fresh request token each time the app starts. The API also checks the request's origin and hostname. If a browser tab was left open across an app restart, reload it. These checks protect against web origins, not untrusted software already running on the same PC.
- **Read-only workbook checks:** encrypted files, macro components, external workbook links, embedded objects, suspicious archive paths, and oversized workbook parts are rejected before worksheet parsing. No workbook code or external data source is run.
- **Private chat:** enable **Private chat (not saved)** before sending. This starts a separate conversation that is kept in the tab only and is never added to the app's chat database. Reloading, closing the tab, or leaving private mode discards it. The prompt still goes to the selected local Ollama model. This is not encryption, and ordinary saved chats are unchanged.

**Login scope:** This is one local workspace-owner login, not a multi-user admin system. The app stores a salted scrypt password verifier, not the password. There is no built-in password recovery. The login gates the application, but does not encrypt existing data files, browser storage, or backups or protect against someone who can access those directly through your Windows account. Lock Windows and use a separate Windows account for each person on a shared PC.

## Attachment safety on Windows

Workbook, SQLite snapshot, and reference-file uploads are limited to supported file types. On Windows, the app asks [Microsoft Defender Antivirus](https://learn.microsoft.com/en-us/defender-endpoint/command-line-arguments-microsoft-defender-antivirus) to scan a temporary copy before parsing or adding it to chat context. If Defender does not confirm a clean scan, the app stops and reports the incident; it never runs attachments or attempts to repair the original. The app does not alter your Windows Security settings. Defender's cloud protection or sample submission follows your Windows configuration.

File analysis requires Microsoft Defender on Windows. If Defender is unavailable or busy, chat still works; attachment intake stops rather than silently skipping the check. A clean scan is not a guarantee. This feature does not watch the PC, check downloaded installers, stop running software, or replace antivirus and [Windows app reputation controls](https://support.microsoft.com/en-us/windows/security/windows-security/app-browser-control-in-the-windows-security-app).

## Error reporting

An error message includes an incident ID when the app records it. In **Diagnostics**, refresh recent incidents, see their suggested next steps, and optionally download or clear the report. At most 40 incidents are kept in memory per launcher session. Reports contain only time, operation, code, HTTP status, incident ID, and a preset suggestion. No prompts, filenames, spreadsheet or database rows, SQL text, keys, or stack traces are collected by this report. The app never sends it automatically.

## Workspace owner activity log

While signed in, open **Activity log** and choose **Show recent activity**. The app writes timestamps, fixed action names, and outcomes to `%LOCALAPPDATA%\NolansAIAssistant\activity.log` on Windows. It keeps that file and two 512 KiB rolling archives; the app shows the most recent 100 entries. This includes sign-in attempts, note changes, history-save requests, workbook and SQL operations, and generic chat-request events (including private chat). A chat stream opening does not mean it completed. No usernames, passwords, prompts, SQL text, file names, or row data are logged. The files are local and editable through Windows, not a tamper-proof compliance log.

## Limits and data

The workbook limit is 6 MiB and the selected area must fit within the first 64 columns and 10,000 rows. This version supports .xlsx and UTF-8 CSV, not .xls or macro-enabled files. Numeric text should use a decimal point without currency symbols or grouping separators. Blank or unrecognized amounts are flagged and excluded. A group summary contains up to 100 groups. Chat stores the last 20 conversations subject to a local size limit. Reference files, workbook files, and SQLite snapshots are not kept as project data. SQL requests, queries, and results are not added to chat, saved memory, or autosave. The SQL workspace does not persist across reloads. Conversation text can still contain data the user includes or the model quotes.

History is under `%LOCALAPPDATA%\NolansAIAssistant\history.sqlite3` on Windows; use **Delete Chat** to remove a conversation from displayed history. The UI and Ollama endpoints are local only. If another tab saves first, this tab cannot overwrite its history. Download any unsaved work before reloading the saved history. Chat history is not a shared account service. Model weights, workbooks, databases, and credentials do not belong in this repo.

## Try a sample workbook

After the first launch, run this from the repository in a second PowerShell window:

    .\.venv\Scripts\python.exe examples/make_sample.py

Open the generated sample-expenses.xlsx in the app. Set Amount to Amount, Group by to Category, Duplicate key to ID, and Duplicates to Keep first. The expected subtotal is 26.00. The generator will not overwrite an existing sample workbook.

## Verify

To verify the disposable `test` / `test` login, run `.\.venv\Scripts\python.exe -m unittest tests.test_local_login.LoginTests.test_demo_fixture_login -v`. The test creates and removes its own temporary workspace. `test` / `test` is not an app default and cannot be set through normal setup.

After running the launcher once:

    .\.venv\Scripts\python.exe -m unittest discover -s tests -v
    node --check assistant_app/static/app.js

The automated browser check uses synthetic data and a fake Ollama response; it does not need an installed model or Defender. Run it with Playwright and a Chromium browser installed:

    python -m pip install playwright==1.65.3
    python -m playwright install chromium
    python -m tests.browser_ci

For opt-in live tests, set `$env:NOLAN_LIVE_MODEL = "qwen3.8:27b"` for chat and `$env:NOLAN_LIVE_SQL_MODEL = "qwen3.8:27b"` for SQL drafting before running the suite. For the optional Windows Edge browser smoke:

    .\.venv\Scripts\python.exe -m pip install playwright==1.65.3
    .\.venv\Scripts\python.exe -m tests.browser_smoke

The Edge smoke uses synthetic Excel and SQLite fixtures, temporary data, the real launcher and Defender, and the local Qwen 27B model. No private files are needed. See the [roadmap](ROADMAP.md) for future work.
