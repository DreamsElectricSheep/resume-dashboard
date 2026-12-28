"""
Problem reports. When something breaks, the app works out what it can, writes
the report, and shows it. The person sends it with one click, to a Google Form
that needs no account. Nothing is ever sent without that click.

A report has versions, and where in the code the error happened. An error's own
message can quote a resume or a posting, so it's left out unless the exact text
is written in this app's code. Folder names are left out too.

FORM_URL is the only setting: the form's address, ending in /viewform. The form
needs the four questions in QUESTIONS, as Paragraph questions, none required.
While it's empty, people can only copy the report.
"""

import json
import platform
import re
import sys
import traceback
from collections import deque
from datetime import datetime
from pathlib import Path

import requests
from flask import Blueprint, g, has_request_context, render_template, request

import ai_queue
import updater

FORM_URL = "https://docs.google.com/forms/d/e/1FAIpQLSe5fPHtkXbkoMcNuxPY6atutetsU9aDVNlmQP1TSj4k80Bf3g/viewform"
QUESTIONS = {"what": "What went wrong", "details": "Error details", "system": "App version and computer",
             "extra": "Anything to add"}
MAX_CHARS = 5000
ROOT = Path(__file__).resolve().parent
STEPS = {"/analyze": "checking a job posting", "/generate": "drafting the resume", "/generate-pdf": "making the PDF",
         "/recheck_fit": "re-checking the fit", "/edit_section": "editing a section", "/suggest_options": "suggesting bullets",
         "/recruiter_outreach": "drafting the recruiter note", "/setup/resumes": "building the master resume",
         "/setup/review": "saving the master resume", "/setup/style/preview": "making the preview"}

bp = Blueprint("problem_report", __name__)
_errors = deque(maxlen=3)


def _known_text(message: str) -> bool:
    """Whether an error message is one of this app's own sentences. Never looks
    in personal_data.py: that's the person's resume."""
    return " " in message and len(message) > 15 and any(
        message in p.read_text(encoding="utf-8") for p in ROOT.glob("*.py")
        if not p.name.startswith(("personal_data", "test_")))


def _explain(e: BaseException, where: str) -> str:
    """The likely cause in plain words, as far as the error's type tells."""
    if _known_text(str(e)):
        return str(e)
    if isinstance(e, requests.RequestException):
        return "A website couldn't be reached, or refused to answer."
    if isinstance(e, PermissionError):
        return "The computer didn't allow a file to be opened or saved. It may be open in another program."
    if isinstance(e, FileNotFoundError):
        return "A file the dashboard needs is missing."
    if isinstance(e, OSError):
        return "The computer couldn't read or save a file."
    if isinstance(e, json.JSONDecodeError):
        return "An answer from Claude Code wasn't in the format the dashboard expects."
    if isinstance(e, (ImportError, SyntaxError)):
        return "Part of the app is missing or damaged. This can follow a change to its files."
    if isinstance(e, (KeyError, IndexError, TypeError, AttributeError)) and "llm_client" in where:
        return "An answer from Claude Code was missing something the dashboard expects."
    return f"The app hit an error it doesn't recognize ({type(e).__name__}). This is probably a bug."


def note(e: BaseException, step: str = ""):
    """Remembers an error for the report, without its data."""
    try:
        frames = [f"  {Path(f.filename).name}:{f.lineno} in {f.name}" for f in traceback.extract_tb(e.__traceback__)[-8:]]
        where = "\n".join(frames)
        if not step and has_request_context():
            step = STEPS.get(request.path, "")
        message = f": {e}" if _known_text(str(e)) else " (message left out, it could quote your data)"
        _errors.append({"what": _explain(e, where) + (f" It happened while {step}." if step else ""),
                        "details": f"{datetime.now():%Y-%m-%d %H:%M} {type(e).__name__}{message}\n{where}"})
        if has_request_context():
            g.problem = True
    except Exception:
        pass  # a report must never cause a second problem


def report() -> dict:
    return {"what": _errors[-1]["what"] if _errors else "The dashboard didn't record an error. The person reported this themselves.",
            "details": "\n\n".join(e["details"] for e in reversed(_errors)) or "No errors since the dashboard started.",
            "system": f"Version {updater.installed_version()}, {platform.system()} {platform.release()} ({platform.machine()}), "
                      f"Python {sys.version.split()[0]}, Claude Code: {ai_queue.state()}"}


def _entry_ids(page: str) -> dict:
    """Question title -> the id a submission uses, from the form's own page."""
    m = re.search(r"FB_PUBLIC_LOAD_DATA_\s*=\s*(\[.*?\])\s*;\s*</script>", page, re.S)
    questions = json.loads(m.group(1))[1][1]
    return {str(q[1]).strip().lower(): q[4][0][0] for q in questions if len(q) > 4 and q[4]}


def send(fields: dict):
    """Submits the form. Raises if it didn't arrive."""
    page = requests.get(FORM_URL, timeout=15)
    page.raise_for_status()
    ids = _entry_ids(page.text)
    data = {f"entry.{ids[title.lower()]}": fields.get(key, "")[:MAX_CHARS] for key, title in QUESTIONS.items()}
    sent = requests.post(FORM_URL.split("?")[0].replace("/viewform", "/formResponse"), data=data, timeout=15)
    sent.raise_for_status()
    if "/formResponse" not in sent.url:  # sent somewhere else, such as a sign-in page
        raise RuntimeError("the form didn't take the report")


def crash_page():
    return render_template("report.html", crashed=True)


@bp.app_context_processor
def _for_templates():
    return {"problem_report": report, "can_send": bool(FORM_URL)}


@bp.route("/report")
def page():
    return render_template("report.html", crashed=False)


@bp.route("/report/send", methods=["POST"])
def send_report():
    try:
        send({k: request.form.get(k, "") for k in QUESTIONS})
    except Exception as e:
        print(f"Report not sent: {type(e).__name__}", flush=True)
        return {"ok": False}
    return {"ok": True}
