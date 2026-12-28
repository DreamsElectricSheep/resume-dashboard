"""
First-run setup: connect Claude Code, hand over every old resume, review the master
resume it builds, save it as personal_data.py.

How the master resume is built:
  1. Each resume is read on its own and split into jobs, bullets, skills, and
     so on. Every line is looked up in that resume's own text; a line that
     isn't there word for word is listed for the person, never used.
  2. The same job in several resumes becomes one job. Two stints at one
     employer stay two jobs.
  3. Bullets that describe the same achievement are grouped, and the fullest
     version is kept. For steps 2 and 3 the AI only returns item NUMBERS, so
     it can't reword anything.
  4. Where resumes disagree (dates, titles, figures), the person is asked.
  5. Nothing is saved until the person has reviewed it.
"""

import io
import json
import os
import pprint
import re
import shutil
import subprocess
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from flask import Blueprint, redirect, render_template, request, send_file

import ai_queue
import llm_client
import pdf_builder
import preferences
import problem_report
import resume_loader
from waiting import shows_waiting_page

HERE = Path(__file__).resolve().parent
PROFILE_PATH = HERE / "personal_data.py"
DRAFT_PATH = HERE / "master_draft.json"  # so a restart doesn't lose the build
MAX_RESUME_CHARS = 40000
CURRENT = "Your current master resume"
CONTACT_FIELDS = ("name", "location", "phone", "email", "linkedin", "github")

bp = Blueprint("setup", __name__)
on_saved = lambda: None  # app.py points this at refresh_profile()
_build = {"status": "idle", "step": "", "done": 0, "total": 1, "error": ""}
_lock = threading.Lock()


# ---- Reading files -------------------------------------------------------

def read_resume_file(name: str, data: bytes) -> str:
    """Text of one uploaded resume. Raises ValueError with a message for the person."""
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    try:
        if ext == "docx":
            text = resume_loader.docx_text(io.BytesIO(data), with_headers=True)
        elif ext == "pdf":
            from pypdf import PdfReader
            text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)
        elif ext in ("txt", "md"):
            text = data.decode("utf-8", errors="replace")
        else:
            raise ValueError("this kind of file can't be read. Save it as .docx or .pdf and add it again")
    except ValueError:
        raise
    except Exception as e:
        raise ValueError(f"it couldn't be opened ({type(e).__name__})") from e
    if len(text.strip()) < 100:
        raise ValueError("no text was found in it. If it's a scan, use a Word or text version")
    return text.strip()


# ---- Building the master resume ------------------------------------------

def _norm(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def _strings(value) -> list[str]:
    return [" ".join(v.split()) for v in value if isinstance(v, str) and v.strip()] if isinstance(value, list) else []


def extract_facts(name: str, text: str) -> dict:
    """One resume split into its parts, each line checked against the text."""
    prompt = f"""Split this resume into its parts. Copy every piece of text CHARACTER FOR CHARACTER. Do not
reword, fix, shorten, merge, or add anything. Leave out what isn't there. Return ONLY JSON:
{{
  "contact": {{"name": "", "location": "", "phone": "", "email": "", "linkedin": "", "github": ""}},
  "jobs": [{{"employer": "", "title": "", "dates": "", "bullets": ["every bullet or sentence about this job, one per entry, without the bullet symbol"]}}],
  "skills": ["each single skill, tool, or language on its own"],
  "education": ["each degree, course, or certification on one line, with its school or issuer and date"],
  "projects": ["each personal project, volunteer role, or interest"]
}}
For each employer give the name only, without its city or state. If the text isn't a resume, return the same shape with empty values.

RESUME TEXT:
---
{text[:MAX_RESUME_CHARS]}
---
"""
    raw = llm_client._call_json(prompt)
    raw = raw if isinstance(raw, dict) else {}
    source = _norm(text)
    out = {"file": name, "contact": {}, "jobs": [], "skills": [], "education": [], "projects": [], "unmatched": []}

    def keep(items):
        good = []
        for s in _strings(items):
            (good if _norm(s) in source else out["unmatched"]).append(s)
        return good

    contact = raw.get("contact") if isinstance(raw.get("contact"), dict) else {}
    out["contact"] = {k: contact[k].strip() for k in CONTACT_FIELDS
                      if isinstance(contact.get(k), str) and contact[k].strip() and _norm(contact[k]) in source}
    for job in raw.get("jobs") if isinstance(raw.get("jobs"), list) else []:
        if not isinstance(job, dict):
            continue
        employer, title, dates = (" ".join(str(job.get(k) or "").split()) for k in ("employer", "title", "dates"))
        if not employer or _norm(employer) not in source:
            out["unmatched"] += [employer] if employer else []
            continue
        out["jobs"].append({"employer": employer, "title": title if _norm(title) in source else "",
                            "dates": dates if _norm(dates) in source else "", "bullets": keep(job.get("bullets"))})
    out["skills"] = keep(raw.get("skills"))
    # A school, degree, and date often sit on separate lines, so an entry counts
    # when each of its words is in the resume.
    words = set(re.findall(r"[a-z0-9]+", text.lower()))
    for key in ("education", "projects"):
        for s in _strings(raw.get(key)):
            ok = _norm(s) in source or set(re.findall(r"[a-z0-9]+", s.lower())) <= words
            (out[key] if ok else out["unmatched"]).append(s)
    return out


def _split_skills(line: str) -> list[str]:
    """'Data: SQL, Python (Pandas, NumPy)' -> ['SQL', 'Python (Pandas, NumPy)']"""
    body = line.split(": ", 1)[1] if ": " in line else line
    return [s.strip() for s in re.split(r",\s*(?![^()]*\))", body) if s.strip()]


def current_facts() -> dict:
    """The saved master resume as one more source, so rebuilding keeps it."""
    rl = resume_loader
    bullets = rl.get_master_bullets_by_employer()
    return {"file": CURRENT, "contact": {k: v for k, v in rl.CONTACT.items() if v},
            "jobs": [{**{k: m[k] for k in ("employer", "title", "dates")}, "bullets": bullets.get(m["role_key"], [])}
                     for m in rl.EMPLOYMENT_META],
            "skills": [s for line in rl.get_master_skills() for s in _split_skills(line)],
            "education": rl.get_education_certifications(), "projects": list(rl.INTERESTS), "unmatched": []}


def _unique(items: list[str]) -> list[str]:
    seen = {}
    for s in items:
        seen.setdefault(_norm(s), s)
    return [s for n, s in seen.items() if n]


def _index_groups(raw, count: int) -> list[list[int]]:
    """The AI's groups as a clean split of range(count): each number used
    once, and anything it left out stays on its own."""
    used, groups = set(), []
    for g in raw if isinstance(raw, list) else []:
        g = [i for i in g if isinstance(i, int) and not isinstance(i, bool) and 0 <= i < count] if isinstance(g, list) else []
        g = [i for i in dict.fromkeys(g) if i not in used]
        used.update(g)
        if g:
            groups.append(g)
    groups += [[i] for i in range(count) if i not in used]
    return sorted(groups, key=min)


def _group(items: list[str], rule: str, warnings: list) -> list[list[str]]:
    if len(items) < 2:
        return [[s] for s in items]
    numbered = "\n".join(f"{i}. {s}" for i, s in enumerate(items))
    prompt = f"""These lines come from different versions of one person's resume. {rule}
When you aren't sure, keep them apart. Put the fullest, most specific version first in each group.
Return ONLY JSON, using the line numbers: {{"groups": [[0, 3], [1], [2]]}}

{numbered}
"""
    try:
        res = llm_client._call_json(prompt)
        raw = res.get("groups") if isinstance(res, dict) else res
    except Exception as e:
        warnings.append(f"Some repeated lines couldn't be matched up, so all of them were kept ({e}).")
        raw = []
    return [[items[i] for i in g] for g in _index_groups(raw, len(items))]


_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def _date_key(dates: str) -> tuple:
    """Sorts jobs newest first: by end date, then start date."""
    low = dates.lower()
    points = []
    for m in re.finditer(r"(?:([a-z]{3})[a-z]*\.?\s+|(\d{1,2})/)?((?:19|20)\d{2})|present|current|now", low):
        if not m.group(3):
            points.append((9999, 12))
        else:
            month = _MONTHS.index(m.group(1)) + 1 if m.group(1) in _MONTHS else int(m.group(2) or 0)
            points.append((int(m.group(3)), month))
    return (points[-1], points[0]) if points else ((0, 0), (0, 0))


def _most_common(values: list[str]) -> tuple[str, list[str]]:
    """(the usual version, every different version)"""
    values = [v for v in values if v]
    if not values:
        return "", []
    counts = Counter(_norm(v) for v in values)
    versions = _unique(values)
    return max(versions, key=lambda v: (counts[_norm(v)], len(v))), versions


def merge_facts(sources: list[dict], progress=lambda step: None) -> dict:
    """Every source resume combined into one draft for the review page."""
    warnings = []
    draft = {"contact": {}, "contact_notes": [], "jobs": [], "warnings": warnings,
             "files": [s["file"] for s in sources],
             "unmatched": [{"file": s["file"], "text": t} for s in sources for t in _unique(s["unmatched"])]}
    for k in CONTACT_FIELDS:
        best, versions = _most_common([s["contact"].get(k, "") for s in sources])
        saved = next((s["contact"].get(k) for s in sources if s["file"] == CURRENT), "")
        draft["contact"][k] = saved or best
        if len(versions) > 1:
            draft["contact_notes"].append(f"Your resumes show more than one {k}: {'; '.join(versions)}. Which is current?")

    progress("Matching up your jobs")
    jobs = [{**j, "file": s["file"]} for s in sources for j in s["jobs"]]
    lines = _unique([f"{j['employer']} | {j['title']} | {j['dates']}" for j in jobs])
    groups = _group(lines, "Group the lines that are the SAME job, meaning one period of work for one employer, even if "
                           "the employer, title, or dates are written differently. Two separate periods at one employer, "
                           "or a promotion listed as its own job, are DIFFERENT jobs.", warnings)
    for group in groups:
        members = {_norm(g) for g in group}
        same = [j for j in jobs if _norm(f"{j['employer']} | {j['title']} | {j['dates']}") in members]
        employer, _ = _most_common([j["employer"] for j in same])
        title, titles = _most_common([j["title"] for j in same])
        dates, all_dates = _most_common([j["dates"] for j in same])
        progress(f"Combining what you did at {employer}")
        job = {"employer": employer, "title": title, "dates": dates, "bullets": [], "similar": [], "questions": [],
               "notes": [], "files": list(dict.fromkeys(j["file"] for j in same))}
        if len(titles) > 1:
            job["notes"].append(f"Your resumes use different titles: {'; '.join(titles)}. Which is right?")
        if len(all_dates) > 1:
            job["notes"].append(f"Your resumes give different dates: {'; '.join(all_dates)}. Which is right?")
        if not dates:
            job["notes"].append("No dates were found. When did you work here?")
        if not title:
            job["notes"].append("No job title was found. What was it?")
        bullets = _unique([b for j in same for b in j["bullets"]])
        for versions in _group(bullets, "Group the lines that describe the SAME achievement or duty in different words. "
                                        "Different work, or a different result, is a different group.", warnings):
            figures = {frozenset(llm_client._numbers_in(v)) for v in versions if llm_client._numbers_in(v)}
            if len(figures) > 1:
                job["questions"].append({"options": versions})
            else:
                # Keep a version that has the figure, if any version has one.
                best = next((v for v in versions if llm_client._numbers_in(v)), versions[0])
                job["bullets"].append(best)
                job["similar"] += [v for v in versions if v != best]
        if len(job["bullets"]) + len(job["questions"]) < 3:
            job["notes"].append("There's not much here yet. What else did you do, and what came of it? Use the box below.")
        draft["jobs"].append(job)
    draft["jobs"].sort(key=lambda j: _date_key(j["dates"]), reverse=True)

    progress("Sorting your skills")
    skills = _unique([x for s in sources for x in s["skills"]])
    draft["skills"] = _group_skills(skills, warnings)
    for key, what in (("education", "degree, course, or certification"), ("projects", "project or interest")):
        items = _unique([x for s in sources for x in s[key]])
        draft[key] = [g[0] for g in _group(items, f"Group the lines that are the SAME {what}.", warnings)]
    return draft


def _group_skills(skills: list[str], warnings: list) -> list[str]:
    """Labeled groups. The AI picks the labels and sorts by number; every skill
    it doesn't place goes under Other, so none is lost."""
    if not skills:
        return []
    prompt = f"""Sort these skills into 3 to 7 groups for a resume, each with a short label. Put spoken languages
in a group labeled exactly "Languages". Use every number once. When two lines are the same skill in
different words, put only the fuller one in a group and the other in "repeats". A narrower or
different skill is not a repeat. Return ONLY JSON, using the numbers:
{{"groups": [{{"label": "Data Analysis", "items": [0, 4]}}], "repeats": [2]}}

{chr(10).join(f"{i}. {s}" for i, s in enumerate(skills))}
"""
    try:
        res = llm_client._call_json(prompt)
        raw = [g for g in (res.get("groups") if isinstance(res, dict) else res) or [] if isinstance(g, dict)]
    except Exception as e:
        warnings.append(f"Your skills couldn't be sorted into groups ({e}).")
        raw = []
    repeats = res.get("repeats") if raw and isinstance(res, dict) else []
    used, lines = set(), []
    for g in raw:
        items = [i for i in g.get("items") or [] if isinstance(i, int) and 0 <= i < len(skills) and i not in used]
        items = list(dict.fromkeys(items))
        used.update(items)
        label = str(g.get("label") or "Skills").replace(":", "").strip()
        if items:
            lines.append(f"{label}: {', '.join(skills[i] for i in items)}")
    dropped = [i for i in repeats if isinstance(i, int) and 0 <= i < len(skills) and i not in used] if isinstance(repeats, list) else []
    if dropped:
        warnings.append(f"These skills looked like repeats of others, so they were left out: {', '.join(skills[i] for i in dropped)}.")
    rest = [s for i, s in enumerate(skills) if i not in used and i not in dropped]
    return lines + ([f"{'Other' if lines else 'Skills'}: {', '.join(rest)}"] if rest else [])


def _run_build(texts: list[tuple[str, str]], include_current: bool, problems: list[str]):
    def progress(step, done=None):
        with _lock:
            _build["step"] = step
            _build["done"] = min(_build["total"] - 1, _build["done"] + 1) if done is None else done
    try:
        with _lock:
            _build.update(total=len(texts) + 8, done=0)
        sources, failed = [current_facts()] if include_current else [], []

        def one(item):
            try:
                return extract_facts(*item)
            except Exception as e:
                failed.append(f"{item[0]}: {e}")
            finally:
                progress(f"Read {item[0]}")
        with ThreadPoolExecutor(max_workers=3) as pool:
            read = [r for r in pool.map(one, texts) if r]
        if not read:
            raise RuntimeError("None of the resumes could be read by the AI. " + (failed[0] if failed else ""))
        draft = merge_facts(sources + read, progress)
        draft["warnings"] = [f"Left out {p}" for p in problems + failed] + draft["warnings"]
        _save_draft(draft)
        with _lock:
            _build.update(status="done", step="Done", done=_build["total"])
    except Exception as e:
        problem_report.note(e, "building the master resume")
        with _lock:
            _build.update(status="error", error=str(e))


def _save_draft(draft: dict):
    DRAFT_PATH.write_text(json.dumps(draft, indent=1, ensure_ascii=False), encoding="utf-8")


def _load_draft() -> dict | None:
    try:
        return json.loads(DRAFT_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ---- Saving --------------------------------------------------------------

def write_profile(draft: dict):
    """The reviewed draft as personal_data.py. An existing one is backed up first."""
    names = Counter(j["employer"].upper() for j in draft["jobs"])
    meta, bullets = [], {}
    for j in draft["jobs"]:
        key = j["employer"].upper()
        if names[key] > 1:
            key = f"{key} ({j['title'] or j['dates']})"
        if key in bullets:
            key = f"{key} {j['dates']}"
        while key in bullets:
            key += "+"
        meta.append({"role_key": key, "employer": j["employer"], "title": j["title"], "dates": j["dates"]})
        bullets[key] = j["bullets"]
    values = {"CONTACT": draft["contact"], "MASTER_RESUME_FILENAME": "", "STYLE_REFERENCE_RELATIVE_PATHS": [],
              "EMPLOYMENT_META": meta, "MASTER_BULLETS_BY_EMPLOYER": bullets, "MASTER_SKILLS": draft["skills"],
              "EDUCATION_CERTIFICATIONS": draft["education"],
              "INTERESTS_SECTION_TITLE": draft.get("projects_title") or "Projects & Interests",
              "INTERESTS": draft["projects"]}
    body = '"""\nYour master resume, made by the setup page. Gitignored. You can edit it by hand;\n' \
           'see personal_data.example.py for what each part means, then restart the app.\n"""\n\n'
    body += "\n\n".join(f"{k} = {pprint.pformat(v, width=110, sort_dicts=False)}" for k, v in values.items()) + "\n"
    if PROFILE_PATH.exists():
        backup = PROFILE_PATH.with_name(f"personal_data.py.bak_{datetime.now():%Y%m%d_%H%M%S}")
        backup.write_bytes(PROFILE_PATH.read_bytes())
    tmp = PROFILE_PATH.with_name("personal_data.py.bak_tmp")
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, PROFILE_PATH)


def _lines(field: str) -> list[str]:
    return [l.strip().lstrip("•*-").strip() for l in request.form.get(field, "").splitlines() if l.strip(" •*-\t")]


def _draft_from_form() -> tuple[dict, list[dict]]:
    """The review page as submitted, plus the notes typed into 'add more' boxes."""
    f = request.form
    draft = {"contact": {k: f.get(f"contact_{k}", "").strip() for k in CONTACT_FIELDS}, "contact_notes": [],
             "jobs": [], "warnings": [], "files": [], "unmatched": [],
             "skills": _lines("skills"), "education": _lines("education"), "projects": _lines("projects"),
             "projects_title": f.get("projects_title", "").strip()}
    notes = []
    for i in range(int(f.get("job_count", 0))):
        if f.get(f"job_{i}_remove"):
            continue
        job = {k: f.get(f"job_{i}_{k}", "").strip() for k in ("employer", "title", "dates")}
        job.update(bullets=_lines(f"job_{i}_bullets"), similar=[], questions=[], notes=[], files=[])
        for q in range(int(f.get(f"job_{i}_questions", 0))):
            picked = f.get(f"job_{i}_q{q}", "")
            count = int(f.get(f"job_{i}_q{q}_count", 0))
            options = [f.get(f"job_{i}_q{q}_o{n}", "") for n in range(count)]
            job["bullets"] += options if picked == "all" else [options[int(picked)]] if picked.isdigit() and int(picked) < count else []
        if not (job["employer"] or job["bullets"]):
            continue
        if f.get(f"job_{i}_more", "").strip():
            notes.append({"index": len(draft["jobs"]), "notes": f.get(f"job_{i}_more").strip()})
        draft["jobs"].append(job)
    return draft, notes


# ---- Claude Code ---------------------------------------------------------

def _find_claude() -> str | None:
    home = Path.home()
    for folder in (None, home / ".local" / "bin", home / ".claude" / "local", home / ".npm-global" / "bin",
                   "/usr/local/bin", "/opt/homebrew/bin"):
        found = shutil.which("claude", path=str(folder) if folder else None)
        if found:
            return found
    return None


def claude_status() -> dict:
    """What the first setup page shows. "signed_in" is None when it can't tell.
    Only that yes or no is read: never the account or its sign-in details."""
    status = {"state": ai_queue.state(), "installed": None, "signed_in": None}
    if status["state"] != "away":
        return status
    program = _find_claude()
    status["installed"] = bool(program)
    if program:
        try:
            r = subprocess.run([program, "auth", "status"], capture_output=True, text=True, timeout=20,
                               stdin=subprocess.DEVNULL)
            status["signed_in"] = json.loads(r.stdout).get("loggedIn") is True
        except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
            pass
    return status


def needs_setup() -> bool:
    return resume_loader.USING_SAMPLE_DATA


# ---- Pages ---------------------------------------------------------------

def _page(step: str, **kw):
    return render_template("setup.html", step=step, claude=ai_queue.state(), folder=str(HERE), windows=os.name == "nt",
                           has_profile=not resume_loader.USING_SAMPLE_DATA,
                           resume_root=str(resume_loader.RESUME_ROOT), has_draft=DRAFT_PATH.exists(), **kw)


@bp.route("/setup")
def start():
    return redirect("/setup/claude" if ai_queue.state() == "away" else "/setup/resumes")


@bp.route("/setup/claude")
def claude():
    return _page("claude")


@bp.route("/setup/claude/status")
def claude_status_json():
    return claude_status()


@bp.route("/setup/resumes", methods=["GET", "POST"])
def resumes():
    if request.method == "GET":
        return _page("resumes")
    texts, problems, seen = [], [], set()
    for upload in request.files.getlist("resumes"):
        if not upload.filename:
            continue
        try:
            text = read_resume_file(upload.filename, upload.read())
        except ValueError as e:
            problems.append(f"{upload.filename}: {e}.")
            continue
        if _norm(text) not in seen:  # the same resume saved twice
            seen.add(_norm(text))
            texts.append((upload.filename, text))
    pasted = request.form.get("pasted", "").strip()
    if len(pasted) >= 100:
        texts.append(("Pasted text", pasted))
    if not texts:
        return _page("resumes", error="Add at least one resume. " + " ".join(problems))
    with _lock:
        if _build["status"] == "running":
            return redirect("/setup/building")
        _build.update(status="running", step="Starting", done=0, total=len(texts) + 8, error="")
    include = bool(request.form.get("include_current")) and not resume_loader.USING_SAMPLE_DATA
    threading.Thread(target=_run_build, args=(texts, include, problems), daemon=True).start()
    return redirect("/setup/building")


@bp.route("/setup/building")
def building():
    return _page("building")


@bp.route("/setup/status")
def status():
    with _lock:
        return {**_build, "claude": ai_queue.state()}


@bp.route("/setup/review")
def review():
    draft = _load_draft()
    return _page("review", draft=draft) if draft else redirect("/setup/resumes")


@bp.route("/setup/review", methods=["POST"])
@shows_waiting_page
def save_review():
    draft, notes = _draft_from_form()
    if notes:
        message, error = "", ""
        try:
            made, failed = llm_client.compose_checklist_bullets(
                [{"index": n["index"], "role_key": str(n["index"]), "employer": draft["jobs"][n["index"]]["employer"],
                  "title": draft["jobs"][n["index"]]["title"], "requirement": "anything worth showing from this job",
                  "draft": "", "notes": n["notes"]} for n in notes],
                {"role_title": "a general master resume", "company": "no particular company"})
            for b in made:
                draft["jobs"][b["index"]]["bullets"].append(b["bullet"])
            done = {b["index"] for b in made}
            message = "Your notes were turned into bullets, at the end of each job. Check them, then save." if made else ""
        except Exception as e:
            problem_report.note(e)
            done, error = set(), f"Your notes couldn't be turned into bullets ({e}). Nothing was lost. "
        left = [n for n in notes if n["index"] not in done]
        for n in left:
            draft["jobs"][n["index"]]["more"] = n["notes"]
        if left:
            error += "Some notes are still in their boxes. Reword them, or write the bullet yourself in the list above."
        _save_draft(draft)
        return _page("review", draft=draft, message=message, error=error)
    missing = [what for what, ok in (("your name", draft["contact"]["name"]), ("at least one job", draft["jobs"]),
                                     ("an employer for every job", all(j["employer"] for j in draft["jobs"]))) if not ok]
    if missing:
        _save_draft(draft)
        return _page("review", draft=draft, error=f"Add {' and '.join(missing)}, then save.")
    write_profile(draft)
    DRAFT_PATH.unlink(missing_ok=True)
    on_saved()
    return redirect("/setup/style?first=1")


@bp.route("/setup/style", methods=["GET", "POST"])
def style():
    if request.method == "GET":
        return _page("style", p=preferences.load(), choices=preferences.CHOICES, sections=preferences.SECTIONS,
                     first=request.args.get("first"))
    preferences.save(preferences.from_form(request.form))
    wish = request.form.get("wish", "").strip()[:5000]
    if wish:
        ai_queue.leave_change(wish)
    return redirect("/setup/done?change=1" if wish else "/setup/done")


@bp.route("/setup/style/preview", methods=["POST"])
def preview():
    """The master resume in the chosen style. Not saved in the resume folder."""
    rl = resume_loader
    bullets = rl.get_master_bullets_by_employer()
    state = {"contact": rl.CONTACT, "summary": "Your summary goes here. It's written fresh for each job posting, using only what's in your master resume.",
             "experience": [{**{k: m[k] for k in ("employer", "title", "dates")}, "bullets": bullets.get(m["role_key"], [])[:4]}
                            for m in rl.EMPLOYMENT_META],
             "skills": rl.get_master_skills()[:4], "education": rl.get_education_certifications(),
             "interests_title": rl.INTERESTS_SECTION_TITLE, "interests": list(rl.INTERESTS)[:3]}
    ai_queue.WORK.mkdir(exist_ok=True)
    path = pdf_builder.build_resume_pdf(state, ai_queue.WORK / "preview.pdf", preferences.from_form(request.form))
    return send_file(io.BytesIO(path.read_bytes()), mimetype="application/pdf", download_name="preview.pdf")


@bp.route("/setup/done")
def done():
    return _page("done", change=request.args.get("change"))
