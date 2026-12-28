# Resume Dashboard

Paste a job posting and see how well your resume fits it, including the gaps.
If the job is worth applying for, the dashboard drafts a version of your resume
for that posting. You edit it in the browser and save it as a PDF.

It runs on your own computer and never submits an application for you.

## What you need

- Python 3.10 or newer
- A Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey)

## Set it up

1. Get the code: click **Use this template** or **Code > Download ZIP** on GitHub,
   or clone the repo.
2. Start it. The first run installs what it needs.
   - Windows: double-click `start_dashboard.bat`
   - Mac or Linux: run `sh start_dashboard.sh`
3. The first run also creates a file named `.env`. Open it, put your key after
   `GEMINI_API_KEY=`, then stop and restart the dashboard.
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
- Your resume and the job posting are sent to Google's Gemini API. Google's
  [terms](https://ai.google.dev/gemini-api/terms) say how it may use them, and they
  differ between free and paid keys.
- If you add a Hunter.io key, company names and any recruiter names you look up are
  sent to Hunter.
- There is no login. The dashboard only accepts connections from your own computer
  unless you set `HOST=0.0.0.0` in `.env`, which lets anyone on your network open it.

## Settings

These go in `.env`. Only the Gemini key is required.

| Setting | What it does |
|---|---|
| `GEMINI_API_KEY` | Your Gemini key |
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
