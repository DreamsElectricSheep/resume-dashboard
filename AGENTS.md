# Guide for AI coding tools

Resume Dashboard is a small Flask app that one person runs on their own computer. It
scores a job posting against their resume, drafts a tailored version, and saves a PDF.
There is no database, build step, or login.

## Private files

`personal_data.py`, `learned_facts*.json`, `recruiter_cache.json`, `.env`, and the PDFs hold
the user's real details and keys. They are gitignored. Don't commit them, and don't copy
their contents into code, prompts, tests, or examples. Use the made-up data in
`personal_data.example.py`. Don't print or read out keys from `.env`.

## Run and test

- Start: `sh start_dashboard.sh` (Mac, Linux) or `start_dashboard.bat` (Windows)
- Test: `venv/bin/python -m unittest`, or `venv\Scripts\python.exe -m unittest` on Windows.
  Tests are offline and need no key. Run them after every change.
- Python 3.10+. Restart the app to see changes.

## Where things are

| File | What it does |
|---|---|
| `app.py` | All pages and routes: `/analyze`, `/generate`, `/generate-pdf`, and small JSON endpoints |
| `llm_client.py` | Every prompt and AI call. `_call()` picks the provider |
| `resume_screener.py` | Second pass on a draft: bullet limits, two pages, fact check |
| `resume_loader.py` | Loads the user's resume and saved facts |
| `pdf_builder.py` | PDF layout and fonts |
| `job_fetcher.py` | Reads a posting from a URL |
| `web_research.py` | Team research with Google Search, Gemini only |
| `recruiter_lookup.py` | LinkedIn search links and Hunter.io |
| `templates/` | `index.html`, `review.html`, `edit.html`, with their CSS and JavaScript inside |

## Common changes

- **PDF look:** `_styles()`, `_MARGINS`, and `_story()` in `pdf_builder.py`.
- **Page or bullet limits:** the constants at the top of `resume_screener.py`. The
  bullet limits are also described in `edit.html`.
- **Writing style:** the prompts in `llm_client.py`. Keep examples generic, because
  the AI can copy them into someone's resume.
- **New resume section:** `personal_data.example.py`, `resume_loader.py`,
  `_read_draft_state()` and both `edit.html` renders in `app.py`, `edit.html`, and
  `_story()` in `pdf_builder.py`.
- **AI provider:** usually just `.env`. For an API that isn't OpenAI-compatible, add a
  branch in `_call()`.
- **New setting:** read it from the environment, then add it to `.env.example` and the README.

## Keep these true

- The AI never supplies employers, titles, or dates. They come from `personal_data.py`.
- The AI may only use facts the user gave it. Keep the checks in code that back this up:
  numbers, placeholders, and the screener's fact check.
- The app never submits an application or sends a message.
- It listens on `127.0.0.1` by default, because there is no login.
- `missing_terms()` in `llm_client.py` and the matching JavaScript in `edit.html` must agree.
