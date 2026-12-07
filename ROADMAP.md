# Nolan's AI Assistant

A Windows-first assistant for working with local documents, data, and code using Ollama and your own models. The goal is not another chatbot: it is an assistant that shows its sources, previews changes before making them, and tells you what it could not verify.

**Status:** The local Windows app is running today: Ollama chat, Excel/CSV analysis, a dashboard, diagnostics, saved memory, and autosave. The sections below describe the product direction, including work not yet shipped.

## Three things that will make it stand out

1. **A model switchboard you control.** Discover installed models, select one manually, and offer Fast and Thorough modes. Start by benchmarking a small and a larger Qwen model on the same tasks. Show the exact model, elapsed time, and outcome. No silent cloud fallback. Support compatible custom models after they are registered in Ollama, with a capability check rather than assuming every model can call tools or produce valid JSON.
2. **Answers you can check.** Build read-only search over explicitly approved folders, with local citations to file names and line or section ranges. If the evidence is missing, say so. For spreadsheets and CSVs, let code calculate the totals; let the model explain them.
3. **A visible plan, preview, and approval flow.** Give each job a timeline. Preview a proposed file write or patch, require approval for that exact change, and record the result. Make runs cancellable and give interrupted runs a clear status rather than silently repeating writes.

## Chat box and Excel analysis

### Chat box

- A message composer, Send and Stop buttons, and a streamed conversation. Show the active Ollama model beside the composer and let the user choose a model at the start of a chat.
- Keep conversation history on the PC, with New Chat and Delete Chat controls. Let users attach a workbook explicitly and remove it from the conversation. Changing models must not silently send anything to a cloud endpoint.
- If Ollama is offline or a response is cancelled, show the status next to the message. Retain the user's unsent draft and offer a retry rather than silently resending it.

### Excel analysis

- First support read-only `.xlsx` alongside CSV. List worksheets and let the user choose a sheet, a header row, and an optional range. Show a small preview before analyzing.
- Let users ask for totals, counts, grouped summaries, period comparisons, duplicate rows, or missing values. Calculate results in code, not in the model. Return a short explanation, a table when useful, and references such as `Expenses!A2:F40`. Show the selected date range, row count, and exclusions so the totals can be checked.
- Do not modify the source workbook, execute macros, or follow external links. Version 1 does not recalculate Excel formulas: use cached values when present, warn that they may be stale, and flag missing caches rather than substituting zero. Report unsupported file formats clearly.
- Start with synthetic fixtures covering multiple sheets, blank cells, Excel dates, duplicate rows, and formula cells with and without cached results. Compare the same data in Excel and CSV to a known subtotal.

## Architecture

Start with Python and FastAPI, a small browser UI served on localhost, and SQLite for conversations and run history. Keep the browser UI thin. An Ollama adapter handles model discovery, streamed chats, timeouts, and cancellation. Keep the model adapter separate from tools so new local models can be swapped in without rewriting workflows. Start with local text search; add local embeddings only if a small benchmark shows better retrieval.

Use Ollama's [model listing](https://docs.ollama.com/api/tags), [chat API](https://docs.ollama.com/api/chat), and [custom model import guide](https://docs.ollama.com/import). Validate structured model output in the application before it can become a tool request. No model weights, private prompts, local paths, data files, or secrets belong in the public repo.

## Build order and tests

| Milestone | Build | Done when |
| --- | --- | --- |
| 1. Local chat | Chat box, model picker, streamed replies, local history, and a Windows start script. | Users can send and stop a reply, start or delete a conversation, and recover from an Ollama disconnect without losing their draft. |
| 2. Ask your files | Folder opt-in, read-only indexing, and clickable citations. | A small fixed test set returns correct source citations, refuses answers without support, and cannot read outside an approved folder. |
| 3. Excel and CSV analysis | Attach a workbook from chat, choose a sheet, flag duplicates, compute exact totals with Decimal, and preview report export. | Excel and CSV fixtures match expected totals; citations identify the source cells; the input file remains unchanged; rejection writes nothing and repeat approval creates only one export. |
| 4. Reliability pass | Run history, error and restart handling, and a local model benchmark. | Tests cover invalid model output, service timeouts, cancellation, restarted sessions, and failed tool requests. Record actual Windows and test results before calling it ready. |

## First demo

Select a local model, attach a synthetic Excel expense workbook in the chat box, and ask “What did I spend this month, by category?” Choose the sheet and resolve three flagged rows. Check the cell references and exact subtotal, then approve a separate report export. The original workbook stays unchanged. Do not add shell execution, account integrations, or autonomous background jobs to this first version.

## Next improvements

1. Save each conversation independently so separate tabs can work on different chats without conflict.
2. Add a local backup and restore flow for chat history and saved notes, with a preview before overwriting anything.
3. Build a repeatable benchmark for installed models that compares answer quality, citations, and response time on the same synthetic documents.
