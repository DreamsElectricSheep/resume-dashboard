# Resume Dashboard

Paste a job posting and see how well your resume fits it, including the gaps.
If the job is worth applying for, the dashboard drafts a version of your resume
for that posting. You edit it in the browser and save it as a PDF.

It runs on your own computer and never submits an application for you. Use the AI
you like, and [change the app](#change-it-with-your-own-ai) however you want.

## Set it up with Claude Code

Paste this into [Claude Code](https://code.claude.com/docs/en/overview), or another AI coding tool that can run
commands on your computer. It installs the app, connects your AI, and adds your resume.
The tool reads your resume to do this, so its provider sees it too.

```text
Set up Resume Dashboard on this computer for me: https://github.com/DreamsElectricSheep/resume-dashboard
It scores job postings against my resume and drafts a tailored PDF. I may not be technical, so do the work yourself, explain things simply, and ask me one question at a time.

1. Check that Python 3.10 or newer is installed. If it isn't, ask me before installing it.
2. Clone the repo into a folder called resume-dashboard in my home folder. If git isn't installed, download and unzip https://github.com/DreamsElectricSheep/resume-dashboard/archive/refs/heads/main.zip instead. Then read AGENTS.md and README.md.
3. Start it in the background: start_dashboard.bat on Windows, or sh start_dashboard.sh on Mac or Linux. The first run installs what it needs and creates a settings file called .env. Check that http://127.0.0.1:5010 opens. If that port is taken, change PORT in .env.
4. Ask which AI I want the app to use: Google Gemini, OpenAI, Claude, or a model on my own computer with Ollama or LM Studio. All but the last need an API key, which a Claude or ChatGPT subscription doesn't include. Fill in LLM_BASE_URL and LLM_MODEL in .env if my choice needs them, using the README.
5. If my choice needs a key, tell me where to get it, open .env for me, and tell me which line to put it on. I'll type it in and save the file myself. Never ask me to paste a key into this chat, and don't read or print .env after I add it.
6. Ask where my resume file is. Copy personal_data.example.py to personal_data.py and replace all the sample details with mine. Use only what my resume says. Don't invent or improve anything, and ask me about anything missing or unclear. Each role_key must match in EMPLOYMENT_META and MASTER_BULLETS_BY_EMPLOYER. Show me the result so I can correct it.
7. Restart the app. Check that the sample resume notice is gone from the home page, then run the tests as described in AGENTS.md.
8. Ask me for a job posting, have me paste it into the dashboard and click Check Fit & Gaps, and help me fix any error.
9. Finish by telling me how to start and stop the app next time, and where my PDFs are saved.

My resume, .env, and personal_data.py are private. Keep them on this computer and never commit or upload them.
```

To do it yourself, follow the steps below.

## What you need

- Python 3.10 or newer
- An AI to do the reading and writing. Either a Gemini API key from
  [Google AI Studio](https://aistudio.google.com/apikey), or [another provider](#use-a-different-ai)

## Set it up

1. Get the code: click **Use this template** or **Code > Download ZIP** on GitHub,
   or clone the repo.
2. Start it. The first run installs what it needs.
   - Windows: double-click `start_dashboard.bat`
   - Mac or Linux: run `sh start_dashboard.sh`
3. The first run also creates a file named `.env`. Open it in a text editor, put your
   key after `GEMINI_API_KEY=`, then stop and restart the dashboard.
4. Go to <http://127.0.0.1:5010>.

It starts with a made-up sample resume (Jane Doe), so you can try it first.

To set it up by hand instead:

```
python -m venv venv
venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
venv/bin/python app.py
```

On Windows, use `venv\Scripts\python.exe` in place of `venv/bin/python`.

## Use your own resume

1. Copy `personal_data.example.py` to `personal_data.py`.
2. Replace every value with your own. The comments explain each part:

   | Name | What goes in it |
   |---|---|
   | `CONTACT` | Name, location, phone, email, links |
   | `EMPLOYMENT_META` | Each job, newest first: employer, title, dates |
   | `MASTER_BULLETS_BY_EMPLOYER` | What you did in each job, 4 or more bullets if you can |
   | `MASTER_SKILLS` | Your skills, in labeled groups |
   | `EDUCATION_CERTIFICATIONS` | One per line, ending in `Month Year` |
   | `INTERESTS` | Projects and interests |

3. Restart the dashboard. The sample resume notice disappears.

The `role_key` for each job must match in `EMPLOYMENT_META` and
`MASTER_BULLETS_BY_EMPLOYER`.

If you'd rather use a Word resume as the source of facts, put the `.docx` in your
resume folder and set `MASTER_RESUME_FILENAME`. You still need to fill in the lists.

## Use a different AI

Any provider with an OpenAI-compatible API works, including models running on your own
computer. Set these in `.env` and restart:

```
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=the-model-name
LLM_API_KEY=
```

| Provider | `LLM_BASE_URL` | Key |
|---|---|---|
| Ollama | `http://localhost:11434/v1` | Not needed |
| LM Studio | `http://localhost:1234/v1` | Not needed |
| OpenAI | `https://api.openai.com/v1` | Yes |
| Claude | `https://api.anthropic.com/v1` | Yes |

- The prompts are long. Ollama can default to a 4k context, which is too small. Raise
  it in Ollama's settings or with `OLLAMA_CONTEXT_LENGTH=32000`.
- Small local models may miss instructions or return answers the app can't read.
- The team research card needs a Gemini key, because it uses Google Search. Everything
  else works without one.

## Change it with your own AI

Open the folder in an AI coding tool such as Claude Code, Codex, or Cursor and say what
you want, for example "add a cover letter page" or "make the PDF one column narrower".
[AGENTS.md](AGENTS.md) tells the tool how the app is put together, how to test it, and
which files hold your private data.

## How it works

1. **Check Fit & Gaps** reads the posting, scores your fit, lists the gaps, and
   looks up recent news about the team. Tick anything you've done that your resume
   doesn't show yet.
2. **Generate Document** drafts the resume. A second pass merges repeated bullets,
   trims it to two pages, and checks rewritten bullets against the originals.
3. **Generate PDF** saves whatever is on the page to
   `Resume/<year>/<company>/<role>/` in your home folder.

Employers, titles, and dates come from your file, not from the AI. The AI is told to
use only facts you gave it, but it can still get things wrong, so read every line
before you send it.

Facts you add along the way are saved in `learned_facts.json` and reused next time.

## Your data

- `personal_data.py`, `learned_facts.json`, `.env`, and your PDFs stay on your
  computer and are ignored by git.
- Your resume and the job posting are sent to the AI you set up. With a local model
  they stay on your computer. With Gemini they go to Google, whose
  [terms](https://ai.google.dev/gemini-api/terms) say how it may use them, and they
  differ between free and paid keys.
- If you add a Hunter.io key, company names and any recruiter names you look up are
  sent to Hunter.
- There is no login. The dashboard only accepts connections from your own computer
  unless you set `HOST=0.0.0.0` in `.env`, which lets anyone on your network open it.

## Settings

These go in `.env`. You need a Gemini key or the `LLM_` settings. The rest is optional.

| Setting | What it does |
|---|---|
| `GEMINI_API_KEY` | Your Gemini key |
| `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | [A different AI](#use-a-different-ai), used instead of Gemini |
| `LLM_TIMEOUT` | Seconds to wait for that AI. Default: `300` |
| `RESUME_ROOT` | Folder for finished PDFs. Default: `Resume` in your home folder |
| `HUNTER_API_KEY` | Finds recruiter email formats with [Hunter.io](https://hunter.io) |
| `GEMINI_MODEL_FAST`, `GEMINI_MODEL_QUALITY` | Use different Gemini models |
| `PORT` | Default: `5010` |

## Known limits

- Some job sites, including LinkedIn, block automatic reading. Paste the job text instead.
- PDFs use Calibri if your computer has it, otherwise Helvetica.
- The fit score is an AI's opinion, not a hiring decision.

## Tests

`python -m unittest` runs offline and needs no key.

## License

[MIT](LICENSE)
