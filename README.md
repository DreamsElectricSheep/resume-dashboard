# Resume Dashboard

Paste a job posting and see how well your resume fits it, including the gaps.
If the job is worth applying for, the dashboard drafts a version of your resume
for that posting. You edit it in the browser and save it as a PDF.

It runs on your own computer with [Claude Code](https://code.claude.com/docs/en/overview),
using your own Claude plan. There are no API keys to get, and it never submits an
application for you.

## Which file do I open?

| Your computer | File to double-click |
|---|---|
| **Mac** | **`START-HERE-MAC.command`** |
| Windows | `start_dashboard.bat` |

Download the project first. Clicking a file here on GitHub only shows its code. Steps:
[Mac](#mac) · [Windows](#windows) · [Linux](#linux), or let Claude Code do it all with the text below.

## Set it up by pasting this into Claude Code

```text
Set up Resume Dashboard on this computer for me: https://github.com/DreamsElectricSheep/resume-dashboard
It scores job postings against my resume and drafts a tailored PDF. You do its AI work in this session, so it needs no API keys. I may not be technical, so do the work yourself, explain things simply, and ask me one question at a time.

1. Check that Python 3.10 or newer is installed. If it isn't, ask me before installing it.
2. Clone the repo into a folder called resume-dashboard in my home folder. If git isn't installed, don't install it. Use curl to download https://github.com/DreamsElectricSheep/resume-dashboard/archive/refs/heads/main.zip and unzip it instead. Work from inside that folder, and read AGENTS.md.
3. Install it: run "start_dashboard.bat install" on Windows, or "sh start_dashboard.sh install" on Mac or Linux.
4. Read .claude/skills/dashboard/SKILL.md and follow it. It starts the dashboard and tells you how to answer its requests. Keep doing that until I say stop. If I have to approve the same commands over and over, tell me how to allow them for this folder. If port 5010 is taken, copy .env.example to .env and change PORT.
5. Tell me to open the setup page (http://127.0.0.1:5010/setup) and add every resume I have: old ones and versions for different jobs, as Word, PDF, or text files. If I don't know where they are, offer to look, and ask which folders you may search.
6. While I use the setup page, answer its requests. It combines my resumes into one master resume, and I check it before it's saved. Use only what my resumes say. Never invent or improve a fact.
7. Next, the setup page asks how I want my dashboard: the jobs I'm after, how my resume looks and sounds, and what the dashboard does. If I describe a change of my own, tell me your plan, and build it once I say yes. My changes stay on this computer.
8. When that's done, ask me for a job posting to paste into the dashboard, and help me through Check Fit & Gaps, Generate Document, and Generate PDF. Fix any error you see.
9. Finish by telling me where my PDFs are, and how to start it next time: open the resume-dashboard folder, double-click START-HERE-MAC.command (Mac) or start_dashboard.bat (Windows), and keep the Claude Code window open.

My resumes, personal_data.py, and preferences.json are private. Keep them on this computer and never commit or upload them.
```

## Or set it up yourself

You need:

- [Claude Code](https://code.claude.com/docs/en/setup), signed in, on a paid Claude plan that includes it
- [Python](https://www.python.org/downloads/) 3.10 or newer

### Mac

1. [Download the ZIP](https://github.com/DreamsElectricSheep/resume-dashboard/archive/refs/heads/main.zip)
   and double-click it to unzip it, if your Mac hasn't already.
2. Open the `resume-dashboard-main` folder and double-click **`START-HERE-MAC.command`**.
3. The first time, your Mac says Apple couldn't verify it, because this free project isn't
   registered with Apple. Click **Done**, not **Move to Trash**.
4. If you're happy to run it, open **System Settings > Privacy & Security**, scroll down, and
   click **Open Anyway**. You only do this once.

Ignore `start_dashboard.sh`. The Mac file uses it for you.

### Windows

1. [Download the ZIP](https://github.com/DreamsElectricSheep/resume-dashboard/archive/refs/heads/main.zip),
   right-click it, and choose **Extract All**.
2. Open the `resume-dashboard-main` folder and double-click **`start_dashboard.bat`**.

### Linux

Download and unzip it, or clone the repo. Then run `sh start_dashboard.sh` in that folder.

### What happens next

1. The first start installs what the dashboard needs, which can take a few minutes.
2. Two things open: the dashboard in your browser, and Claude Code in a window. If Claude Code
   asks whether you trust the folder, say yes.
3. Follow the setup pages in the browser. They build your master resume, then ask how you
   want your dashboard.

Keep the Claude Code window open while you use the dashboard. It does the reading and
writing. If you already have Claude Code open in this folder, type `/dashboard` instead.

## Your master resume

Setup asks for every resume you have: old ones, and versions for different jobs. It
combines them into one master resume that the dashboard picks from for each job.

- Each line is checked against the resume it came from. Lines that don't match word
  for word are listed for you, not used.
- Repeated bullets are merged. Where your resumes disagree on a date, title, or number,
  it asks you which is right.
- You can add things in your own words, and nothing is saved until you've checked it.

It's saved in `personal_data.py`. To add more resumes later, use the link at the bottom of
the home page. You can also edit the file by hand and restart. `personal_data.example.py`
explains each part.

## How it works

1. **Check Fit & Gaps** reads the posting, scores your fit, lists the gaps, and
   looks up recent news about the team. Tick anything you've done that your resume
   doesn't show yet.
2. **Generate Document** drafts the resume. A second pass merges repeated bullets,
   trims it to the length you chose, and checks rewritten bullets against the originals.
3. **Generate PDF** saves whatever is on the page to
   `Resume/<year>/<company>/<role>/` in your home folder. It also drafts a short note
   to the recruiter, with LinkedIn searches to find them.

Each step takes a few minutes. Employers, titles, and dates come from your master resume. Claude
is told to use only facts you gave it, but it can still get things wrong, so read every
line before you send it.

Behind the scenes, the dashboard leaves each piece of work in the `ai_work` folder, and
the `/dashboard` command tells Claude Code to pick it up and answer it.

## Make it yours

Setup asks how you want your dashboard. Everything is optional, and you can change it later
with **Make it yours** on the home page:

- the kinds of jobs you want, how your resume should sound, and rules it should always follow
- resume style, heading color, one or two pages, paper size, and which sections show
- whether it looks up team news and drafts recruiter notes

Want something else? Describe it there, or tell Claude Code, for example "add a cover letter
page". It tells you its plan, asks before it changes anything, and keeps a copy of each file it
changes in `before_my_changes`. Your changes stay on your computer.
[AGENTS.md](AGENTS.md) tells Claude Code how the app is put together and how to test it.

## Updates and problems

- **Updates:** when a new version is out, the dashboard shows a link. One click downloads it, tests
  it, and restarts. You don't need a GitHub account. Your resumes, settings, and PDFs stay as they
  are, and if the update fails you keep the version you have. If you've changed the app yourself,
  Claude Code fits the update around your changes.
- **Problems:** if something breaks, the dashboard writes a report for you. You can read it, then
  send it with one click, or copy it. There's also a **Report a problem** link at the bottom of most pages.

## Your data

- Your master resume, saved facts, preferences, and PDFs stay on your computer and are ignored by git.
- Claude Code reads your resumes and job postings to do the work, so they go to Anthropic
  under [the terms of your Claude plan](https://code.claude.com/docs/en/data-usage). Claude Code
  also keeps its own record of the session on your computer.
- The dashboard never sees your Claude sign-in.
- It contacts GitHub when it starts and twice a day, to see if there's a new version.
- A problem report goes only when you click Send. It has the error, the app version, and your type of
  computer, not your resumes, job postings, or contact details.
- There is no login. The dashboard only accepts connections from your own computer
  unless you set `HOST=0.0.0.0` in `.env`, which lets anyone on your network open it.

## Settings

All optional. Copy `.env.example` to `.env` to change them.

| Setting | What it does |
|---|---|
| `RESUME_ROOT` | Folder for finished PDFs. Default: `Resume` in your home folder |
| `PORT` | Default: `5010` |
| `UPDATE_CHECK` | `off` stops the check for new versions |

To use a different Claude model, type `/model` in Claude Code.

## Known limits

- The work counts toward your Claude plan's usage limits. If you reach one, it waits until
  the limit resets.
- The dashboard only works while Claude Code is open and running `/dashboard`.
- Some job sites, including LinkedIn, block automatic reading. Paste the job text instead.
- It can't look up a recruiter's email address. It gives you LinkedIn searches and a note to send.
- PDFs use Calibri if your computer has it, otherwise Helvetica.
- The fit score is an AI's opinion, not a hiring decision.

## Tests

`python -m unittest`, with the Python in `venv`. The tests don't use Claude.

## License

[MIT](LICENSE)
