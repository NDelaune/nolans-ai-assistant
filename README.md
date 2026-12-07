# Nolan's AI Assistant

A Windows-first assistant for working with local documents, data, and code using Ollama and your own models. The goal is not another chatbot: it is an assistant that shows its sources, previews changes before making them, and tells you what it could not verify.

**Status:** Build plan only. The application is not implemented yet.

## Three things that will make it stand out

1. **A model switchboard you control.** Discover installed models, select one manually, and offer Fast and Thorough modes. Start by benchmarking a small and a larger Qwen model on the same tasks. Show the exact model, elapsed time, and outcome. No silent cloud fallback. Support compatible custom models after they are registered in Ollama, with a capability check rather than assuming every model can call tools or produce valid JSON.
2. **Answers you can check.** Build read-only search over explicitly approved folders, with local citations to file names and line or section ranges. If the evidence is missing, say so. For spreadsheets and CSVs, let code calculate the totals; let the model explain them.
3. **A visible plan, preview, and approval flow.** Give each job a timeline. Preview a proposed file write or patch, require approval for that exact change, and record the result. Make runs cancellable and give interrupted runs a clear status rather than silently repeating writes.

## Architecture

Start with Python and FastAPI, a small browser UI served on localhost, and SQLite for conversations and run history. Keep the browser UI thin. An Ollama adapter handles model discovery, streamed chats, timeouts, and cancellation. Keep the model adapter separate from tools so new local models can be swapped in without rewriting workflows. Start with local text search; add local embeddings only if a small benchmark shows better retrieval.

Use Ollama's [model listing](https://docs.ollama.com/api/tags), [chat API](https://docs.ollama.com/api/chat), and [custom model import guide](https://docs.ollama.com/import). Validate structured model output in the application before it can become a tool request. No model weights, private prompts, local paths, data files, or secrets belong in the public repo.

## Build order and tests

| Milestone | Build | Done when |
| --- | --- | --- |
| 1. Local chat | Model picker, streamed chat, Stop button, and a Windows start script. | A clean Windows launch lists installed models, switches models, cancels a response, and handles Ollama being stopped with a clear error. |
| 2. Ask your files | Folder opt-in, read-only indexing, and clickable citations. | A small fixed test set returns correct source citations, refuses answers without support, and cannot read outside an approved folder. |
| 3. First useful workflow | Import a sample CSV, flag duplicates, compute exact totals with Decimal, and preview report export. | Expected totals match on repeat runs; rejected exports write nothing; one approved export creates one file, even if approval is sent twice. |
| 4. Reliability pass | Run history, error and restart handling, and a local model benchmark. | Tests cover invalid model output, service timeouts, cancellation, restarted sessions, and failed tool requests. Record actual Windows and test results before calling it ready. |

## First demo

Select a local model, load a synthetic expense CSV, review three flagged rows, then approve a report export. The user sees the source rows, verified total, selected model, and exact output path. Do not add shell execution, account integrations, or autonomous background jobs to this first version.

## Next commit

Scaffold the Ollama adapter and Windows launcher, then add a fake model for deterministic tests and an opt-in live Ollama smoke test. Build the model picker before memory, integrations, or multi-agent orchestration. Keep model concurrency at one initially; measure latency and memory before adding parallel workers.
