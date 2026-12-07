# First run: chat, Excel, and SQLite

This Windows walkthrough ends with a live Ollama reply and a workbook report you can check against a known total. It also includes an optional SQLite exercise. Both examples use made-up data.

## 1. Install the prerequisites

- Install [Python 3.11 or newer](https://www.python.org/downloads/windows/) and make sure the Windows Python launcher is available. Open PowerShell and run `py -3 --version` to check.
- Install and open [Ollama for Windows](https://ollama.com/download). In PowerShell, run `ollama list`. If it lists a local model you already use, keep it. If the list is empty, one option is:

```powershell
ollama pull qwen2.5:7b
```

Downloading a model requires internet access and disk space. The assistant app itself does not pull models or fall back to cloud chat.

## 2. Download and open the assistant

1. Open the [GitHub repository](https://github.com/NDelaune/nolans-ai-assistant). Select **Code → Download ZIP**, then right-click the ZIP in File Explorer and choose **Extract All**. Do not run the app from inside the ZIP.
2. Open the extracted folder that contains `start.cmd`. Double-click **start.cmd**. The first launch installs the Python packages into a virtual environment inside this folder. Internet access is needed on the first launch and when an update requires packages that aren't available locally. The launcher checks for dependency changes automatically.
3. When the browser opens, choose a username and a unique passphrase of at least 15 characters. Store it somewhere safe: there is no in-app password recovery. On subsequent visits, sign in to unlock the workspace. Once signed in, look for **Nolan's AI Assistant** and an **Ollama connected** badge. If no tab opens, visit [http://127.0.0.1:8765/](http://127.0.0.1:8765/) on the same PC. Leave the terminal window open while using the app.

To run it from a terminal instead, type `powershell` in File Explorer's address bar while the extracted folder is open. Press Enter, then run:

```powershell
.\start.cmd
```

## 3. Send your first chat message

After signing in, choose **Chat** from **Home**. Each tool has its own page. The top navigation lets you switch tools without reloading or losing work in the current tab.

1. In **Conversation**, pick an installed **Local model**. The **Active model** card on the dashboard shows which one is selected.
2. Type a short message such as `Explain in one sentence what a spreadsheet subtotal is.` Select **Send**. You should see the reply appear as Ollama produces it.
3. Use **Stop** to cancel a reply and recover the draft. Use **New chat** to start fresh, **History** to reopen a saved conversation, or **Delete chat** to remove one from the local history. Ollama must be running for chat, but Excel/CSV calculations and manually written SQLite queries do not need a model.
4. For a conversation you do not want in **History**, enable **Private chat (not saved)** before sending. It starts a separate chat; closing or reloading the tab discards it.

## 4. Analyze the sample Excel workbook

Keep the app running. Open a **second** PowerShell window in the extracted project folder, then run:

```powershell
.\.venv\Scripts\python.exe examples/make_sample.py
```

The command creates `sample-expenses.xlsx` in that folder. If the file already exists, use the existing copy or rename it before rerunning the generator. It will not overwrite an existing file.

1. Open **Excel & CSV** from Home or the top navigation, then choose `sample-expenses.xlsx` under **Workbook**. Choose the **Expenses** worksheet, keep **Header row** at `1`, and leave **Cell range** blank.
2. Wait for **Microsoft Defender found no threats**, then select **Preview worksheet**. Check that the headers are **ID**, **Category**, **Amount**, and **Date**.
3. In **Report settings**, set **Amount** to **Amount**, **Group by** to **Category**, **Duplicate key** to **ID**, and **Duplicates** to **Keep first**. Leave the date filters blank for this demo. Select **Analyze worksheet**.
4. Compare the result with the expected values:

   | Check | Expected |
   | --- | ---: |
   | Total | 26.00 |
   | Food | 17.70 |
   | Office | 8.30 |
   | Included rows | 3 of 4 |

   You should also see one repeated row and a source range of `Expenses!A1:D5`. Home's **Latest report** should show `26.00`.

5. To get a plain-language explanation, go back to **Conversation**, check **Include the spreadsheet result in this message**, and ask: `Which category was highest, and what was the verified total?` The checkbox attaches the calculated summary to that message. Check the answer against the displayed report; the model should explain the numbers, not recalculate them.
6. To save a separate report, select **Review and download report**, then confirm. Your browser downloads a JSON report; it does not replace the Excel file.

For your own data, start with a copy of a small `.xlsx` or UTF-8 `.csv`. The selected header row needs unique, nonblank column names. For precise totals, use numeric amounts or decimal-point values without currency symbols. Start with **Keep and flag** if you are not sure which rows should count as duplicates. Excel formulas are not recalculated; cached values may be stale and missing values are reported. The app rejects workbooks with macros, external workbook links, or embedded objects. If you trust the source, copy only the required values into a clean workbook or export those values to CSV.

## 5. Teach the assistant something and try autosave

1. Open **Saved Memory**. Enter `LanternDesk release` as the title and `The LanternDesk release verification code is LANTERN_OK.` as the note. Select **Save note**.
2. Start a normal **New chat**, leave **Use saved memory in this message** checked, and ask `What is the LanternDesk release verification code?` The assistant should show **Saved notes matched** below the conversation. Expand it to see the source. A saved reply keeps a reference to the note so you can check it later. Use **Forget note** when you are done with the demo. This removes the note from future searches and marks its reference as forgotten, but it does not redact past answers.
3. Type an unfinished chat message or note without submitting, then refresh the browser. The draft and latest completed spreadsheet report should come back at the same local address. To remove the saved report, use **Clear saved report**.
4. To keep a conversation out of local history and autosave, enable **Private chat (not saved)** first. Private Chat does not look up saved notes. Don't use saved memory as a password vault.

## Query a SQLite backup

1. Open **SQLite analyzer** from Home or the top navigation. Select a standalone `.sqlite`, `.sqlite3`, or `.db` reporting copy, up to 6 MiB. Use your database's [SQLite backup tools](https://www.sqlite.org/backup.html) to make a consistent snapshot in DELETE journal mode. Do not copy a live write-ahead-log database file by itself.
2. Expand the tables to see their columns. Write a query yourself, or select up to eight tables and describe the columns, labels, filters, groups, and order you want. For example: “Show each region and total sales in cents, highest total first.”
3. Select **Draft SQL with local model** if you want help. Only your request and the selected schema go to local Ollama; no rows are sent. Nothing runs automatically. Check the SQL and edit it if needed before selecting **Run read-only query**.
4. The preview shows up to 100 rows and 48 columns. Long cell values may be shortened, and expensive queries are stopped. **Clear SQL workspace** removes the selected backup, request, query, and results from the tab. It does not edit the backup. Queries and results are not autosaved or added to chat history.

Try it with fictional sales: run `.\.venv\Scripts\python.exe examples/make_sample_sqlite.py` from the project folder, then open the generated `sample-sales.sqlite3`. This example should return West (5,000 cents), then East (4,000 cents):

```sql
SELECT region, SUM(amount_cents) AS total_cents
FROM sales
GROUP BY region
ORDER BY total_cents DESC, region;
```

This version supports standalone SQLite files only, not live PostgreSQL, MySQL, or SQL Server databases.

## Lock the workspace and review activity

Select **Lock workspace** when stepping away. Open **Activity log → Show recent activity** while signed in to see sign-in attempts and major actions. The file is kept on the PC, without passwords or work contents. Make sure Windows itself is locked when you step away: the app login does not encrypt your saved files.

## Troubleshoot or shut down

| What you see | What to try |
| --- | --- |
| **Ollama unavailable** or no models | Open Ollama, run `ollama list`, and select **Refresh models** in the assistant. |
| `py` not recognized | Install Python with the Windows launcher. Open a new terminal and check `py -3 --version`. |
| Browser cannot connect | Check that the launcher window is still open. If it says the port is busy, check whether the assistant is already running at [localhost:8765](http://127.0.0.1:8765/). |
| **Preview worksheet** reports a header or range problem | Confirm the worksheet and header row. For a smaller selection, use a range like `A1:F200`. Supported inputs are `.xlsx` and UTF-8 CSV. |
| File check blocked or Defender unavailable | Do not bypass the warning or turn off antivirus. Check **Windows Security** and **Diagnostics**. If the file came from an unfamiliar sender, ask for a clean copy from a trusted source. |
| **No ordinary SQLite tables** | Choose a reporting snapshot with regular tables. Views and virtual tables are not supported. |
| SQL draft doesn't match the request | Name the exact output columns, grouping, filters, and sort order. Edit the SQL after reviewing it, or run a manually written query. |
| **History changed in another tab** | Download your unsaved conversation first if you want to keep it, then reload saved history. The older tab cannot overwrite newer work. |
| **Local session not recognized** | Reload the assistant tab. A restart creates a new request token for the current launcher session. |
| An error has an incident ID | Open **Diagnostics** and look for the matching ID and next step. You can **Download error report** if needed. It does not include prompts, filenames, SQL text, or workbook or database rows. It is not sent automatically. |

To shut down the assistant, press **Ctrl+C** in the terminal that launched it. Your saved chats and notes stay on your PC. The normal draft and latest completed report return in the same browser at the same address. Private Chat and the in-memory diagnostic list do not carry over.

[Back to the project README](README.md)
