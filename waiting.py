"""
Keeps the browser informed while Claude Code works, which can take minutes.
Browsers give up on a page that stays silent for that long, so the work runs in
a background thread:

  @shows_waiting_page   for full pages: sends the browser to /working/<id>,
                        which shows progress and then the finished page
  @keeps_connection     for the small JSON calls: sends a space every few
                        seconds until the answer is ready
"""

import threading
import time
import traceback
import uuid
from functools import wraps

from flask import Blueprint, Response, current_app, redirect, render_template, request

import ai_queue
import problem_report

QUICK_SECONDS = 1.0   # done this fast: no waiting page
KEEP = 30             # finished pages kept, so Refresh and Back still work

bp = Blueprint("waiting", __name__)
_jobs = {}


def _start(view) -> dict:
    app = current_app._get_current_object()
    ctx = app.test_request_context(request.path, method="POST", base_url=request.host_url,
                                   data=request.form.to_dict(flat=False))
    job = {"id": uuid.uuid4().hex[:12], "response": None, "finished": threading.Event(), "started": time.time()}

    def work():
        with ctx:
            try:
                job["response"] = app.make_response(view())
            except Exception as e:
                traceback.print_exc()
                problem_report.note(e)
                job["response"] = app.make_response((problem_report.crash_page(), 500))
        job["finished"].set()

    threading.Thread(target=work, daemon=True).start()
    job["finished"].wait(QUICK_SECONDS)
    return job


def shows_waiting_page(view):
    @wraps(view)
    def run():
        job = _start(view)
        if job["finished"].is_set():
            return job["response"]
        for old in [k for k, j in _jobs.items() if j["finished"].is_set()][:-KEEP]:
            del _jobs[old]
        _jobs[job["id"]] = job
        return redirect(f"/working/{job['id']}", 303)
    return run


def keeps_connection(view):
    @wraps(view)
    def run():
        job = _start(view)
        if job["finished"].is_set():
            return job["response"]

        def body():
            while not job["finished"].wait(10):
                yield b" "  # JSON allows leading spaces
            yield job["response"].get_data()
        return Response(body(), mimetype="application/json")
    return run


@bp.route("/working/<job_id>")
def working(job_id):
    job = _jobs.get(job_id)
    if not job:
        return redirect("/")
    if job["finished"].is_set():
        r = job["response"]
        return Response(r.get_data(), status=r.status_code, mimetype=r.mimetype,
                        headers={"Location": r.location} if r.location else None)
    return render_template("waiting.html", job_id=job_id)


@bp.route("/working/<job_id>/status")
def working_status(job_id):
    job = _jobs.get(job_id)
    return {"done": not job or job["finished"].is_set(), "claude": ai_queue.state(),
            "seconds": int(time.time() - job["started"]) if job else 0}
