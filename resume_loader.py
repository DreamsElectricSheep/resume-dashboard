"""
Loads the master resume (personal_data.py, plus an optional Word file) and any
past tailored examples, for use as ground-truth facts and style reference.
With no personal_data.py yet, the sample resume in personal_data.example.py is
used, so the app runs before anything is filled in.

Ground-truth rule: the master resume is the ONLY source of facts (employers,
dates, achievements, metrics). Past tailored resumes and cover letters are
used purely as STYLE/VOICE reference -- never as a source of new facts, since
they already contain company-specific phrasing that shouldn't leak into a
different application.
"""

import copy
import html
import json
import os
import re
import runpy
import zipfile
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
PROFILE_PATH = HERE / "personal_data.py"
RESUME_ROOT = Path(os.environ.get("RESUME_ROOT") or Path.home() / "Resume").expanduser()

# Living-document store: real facts the candidate has explicitly confirmed via
# an instruction on some past application (a targeting cert, a new bullet,
# etc.) that weren't yet in the master resume docx. These are NOT
# LLM-invented -- they're user-asserted, so they're trusted immediately and
# folded into every subsequent scoring/drafting call without needing to
# touch the Word file (which is slow to edit and prone to Word-lock issues).
# Periodically worth hand-merging into the actual docx as a cleanup pass, but
# that's a manual "consolidate" step, not something every application needs.
LEARNED_FACTS_PATH = HERE / "learned_facts.json"


def load_profile():
    """(Re)loads the person's resume facts into this module. Runs at import, and
    again when the setup page saves a new personal_data.py.

    Structural facts are kept OUTSIDE the LLM's control: employer names, titles,
    and dates are never something it is asked to reproduce from scratch. They're
    spliced in from here, so a made-up date or title is structurally impossible,
    not just prompted against."""
    global USING_SAMPLE_DATA, LEARNED_FACTS_PATH, personal_data, CONTACT, EMPLOYMENT_META
    global MASTER_BULLETS_BY_EMPLOYER, MASTER_SKILLS, EDUCATION_CERTIFICATIONS
    global INTERESTS_SECTION_TITLE, INTERESTS, STYLE_REFERENCE_PATHS
    USING_SAMPLE_DATA = not PROFILE_PATH.exists()
    personal_data = SimpleNamespace(**runpy.run_path(
        str(HERE / "personal_data.example.py" if USING_SAMPLE_DATA else PROFILE_PATH)))
    # Kept apart while on the sample, so trying the app never mixes sample facts
    # into your own resume later.
    LEARNED_FACTS_PATH = HERE / ("learned_facts.sample.json" if USING_SAMPLE_DATA else "learned_facts.json")
    CONTACT = personal_data.CONTACT
    EMPLOYMENT_META = personal_data.EMPLOYMENT_META
    MASTER_BULLETS_BY_EMPLOYER = personal_data.MASTER_BULLETS_BY_EMPLOYER
    MASTER_SKILLS = personal_data.MASTER_SKILLS
    EDUCATION_CERTIFICATIONS = personal_data.EDUCATION_CERTIFICATIONS
    INTERESTS_SECTION_TITLE = personal_data.INTERESTS_SECTION_TITLE
    INTERESTS = personal_data.INTERESTS
    # Past tailored resumes / cover letters, used only for tone/voice reference
    # during drafting -- never as a source of facts.
    STYLE_REFERENCE_PATHS = [RESUME_ROOT.joinpath(*parts) for parts in personal_data.STYLE_REFERENCE_RELATIVE_PATHS]


load_profile()


def docx_text(source, with_headers: bool = False) -> str:
    """Minimal docx text extraction via zipfile + regex (no external deps).
    source is a path or an open file. Contact details often sit in the page
    header, which with_headers puts first."""
    with zipfile.ZipFile(source) as z:
        parts = sorted(n for n in z.namelist() if with_headers and re.fullmatch(r"word/header\d*\.xml", n))
        xml = "</w:p>".join(z.read(n).decode("utf-8", errors="replace") for n in parts + ["word/document.xml"])
    xml = re.sub(r"</w:p>|<w:br/>", "\n", xml)
    xml = re.sub(r"<w:tab/>", "\t", xml)
    text = re.sub(r"<[^>]+>", "", xml)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return html.unescape(text).strip()  # &amp; -> &, &#8217; -> ’, etc.


def _extract_docx_text(path: Path) -> str:
    """docx_text(), or "" when the file is missing, locked (e.g. open in Word),
    or otherwise unreadable, so it's skipped rather than failing the pipeline."""
    try:
        return docx_text(path)
    except (OSError, KeyError, zipfile.BadZipFile):
        return ""


def load_learned_facts() -> list[dict]:
    """Reads the living-document store fresh every call (no caching) so a
    fact learned during one application is visible to the very next one in
    the same running process, with no restart needed."""
    if not LEARNED_FACTS_PATH.exists():
        return []
    try:
        with open(LEARNED_FACTS_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return []


def save_learned_facts(new_facts: list[dict], source_company: str, source_role: str) -> list[dict]:
    """Appends newly-confirmed facts to the living-document store. Each fact
    dict from the AI has {category, employer, text} -- date/source are added
    here for an audit trail. Returns the saved entries (with dates/source)
    for a confirmation banner.

    Dedup key is (category, text), not text alone -- a "retired_bullet" entry
    must never be silently dropped just because some OTHER category (e.g. a
    still-active "bullet" fact) happens to already contain identical text.
    Those are different kinds of record even when the text coincides."""
    if not new_facts:
        return []
    existing = load_learned_facts()
    existing_keys = {(f.get("category"), f["text"]) for f in existing}
    saved = []
    for fact in new_facts:
        text = (fact.get("text") or "").strip()
        category = fact.get("category", "summary_fact")
        if not text or (category, text) in existing_keys:
            continue  # skip empty or exact-duplicate (same category + text) facts
        entry = {
            "date": date.today().isoformat(),
            "category": category,
            "employer": fact.get("employer"),
            "text": text,
            "source_company": source_company,
            "source_role": source_role,
        }
        existing.append(entry)
        existing_keys.add((category, text))
        saved.append(entry)
    if saved:
        with open(LEARNED_FACTS_PATH, "w", encoding="utf-8") as f:
            json.dump(existing, f, indent=2, ensure_ascii=False)
    return saved


def _dedupe(items: list[str]) -> list[str]:
    """First-occurrence-wins dedup, order preserved. Needed because a fact
    can legitimately end up in BOTH personal_data.py's static list AND
    learned_facts.json (e.g. a candidate correction that happens to land on
    exactly the same wording personal_data.py was already updated to use) --
    without this, the same line would render twice with no visual indication
    it's one fact, not two. Exact-text only, deliberately not fuzzy: a
    reworded near-duplicate is a judgment call for a human or an LLM
    (see apply_resume_edit()'s OVERLAP CHECK), not something safe to collapse
    mechanically -- this only catches the case where the text is identical."""
    seen = set()
    out = []
    for item in items:
        if item not in seen:
            out.append(item)
            seen.add(item)
    return out


def get_master_skills() -> list[str]:
    """MASTER_SKILLS plus any learned 'skill' facts, minus anything the
    candidate explicitly retired via an Apply Edit removal (see
    apply_resume_edit() in llm_client.py) -- retirement is a suppression
    entry, never a mutation of MASTER_SKILLS or an already-saved fact, so
    it's always reversible by deleting that one learned_facts.json entry."""
    learned = load_learned_facts()
    added = [f["text"] for f in learned if f.get("category") == "skill"]
    retired = {f["text"] for f in learned if f.get("category") == "retired_skill"}
    return _dedupe([s for s in MASTER_SKILLS + added if s not in retired])


def _cert_sort_key(entry: str) -> datetime:
    """Every entry ends in '..., Month Year' -- parse that tail for sorting.
    Unparseable entries sort to the end rather than crashing (defensive only;
    every current entry follows the format)."""
    tail = entry.strip().rstrip(".").split(",")[-1].strip()
    try:
        return datetime.strptime(tail, "%B %Y")
    except ValueError:
        return datetime.min


def get_education_certifications() -> list[str]:
    """EDUCATION_CERTIFICATIONS plus any learned 'certification' facts, minus
    anything explicitly retired (see get_master_skills()), sorted
    most-recent-first by the trailing 'Month Year' in each entry. The base
    list was never actually in date order (each new cert got hand-inserted
    wherever was convenient at the time), so this sorts the whole combined
    list rather than just appending learned entries at the end."""
    learned = load_learned_facts()
    added = [f["text"] for f in learned if f.get("category") in ("certification", "education")]
    retired = {f["text"] for f in learned if f.get("category") == "retired_certification"}
    combined = _dedupe([c for c in EDUCATION_CERTIFICATIONS + added if c not in retired])
    return sorted(combined, key=_cert_sort_key, reverse=True)


def get_master_bullets_by_employer() -> dict:
    """MASTER_BULLETS_BY_EMPLOYER (fallback safety net) plus any learned
    'bullet' facts appended under their employer, minus anything explicitly
    retired for that employer (see get_master_skills()). A "retired_bullet"
    fact suppresses a bullet by exact (employer, text) match regardless of
    whether that bullet originated from MASTER_BULLETS_BY_EMPLOYER itself or
    from an earlier learned 'bullet' fact -- either way it's real, existing
    content being turned off, not a personal_data.py edit."""
    merged = copy.deepcopy(MASTER_BULLETS_BY_EMPLOYER)
    learned = load_learned_facts()
    for f in learned:
        if f.get("category") == "bullet" and f.get("employer") in merged:
            merged[f["employer"]].append(f["text"])
    retired = {(f.get("employer"), f["text"]) for f in learned if f.get("category") == "retired_bullet"}
    for employer in merged:
        merged[employer] = _dedupe([b for b in merged[employer] if (employer, b) not in retired])
    return merged


def _personal_data_text() -> str:
    """personal_data.py as plain resume text, one fact per line."""
    lines = [CONTACT["name"]]
    for m in EMPLOYMENT_META:
        lines += ["", f"{m['employer']} | {m['title']} | {m['dates']}", f"(role key: {m['role_key']})"]
        lines += MASTER_BULLETS_BY_EMPLOYER.get(m["role_key"], [])
    lines += ["", "SKILLS", *MASTER_SKILLS, "", "EDUCATION & CERTIFICATIONS", *EDUCATION_CERTIFICATIONS,
              "", INTERESTS_SECTION_TITLE, *INTERESTS]
    return "\n".join(lines)


def _master_docx_text() -> str:
    """Text of the optional Word resume: looked for in RESUME_ROOT, then in
    its year folders, newest first."""
    name = personal_data.MASTER_RESUME_FILENAME
    found = [p for p in [RESUME_ROOT / name, *sorted(RESUME_ROOT.glob(f"20*/{name}"), reverse=True)] if p.is_file()]
    if not found:
        raise FileNotFoundError(
            f"Word resume '{name}' not found in {RESUME_ROOT}. Fix RESUME_ROOT in .env, or set "
            f"MASTER_RESUME_FILENAME = \"\" in personal_data.py to use personal_data.py alone."
        )
    text = _extract_docx_text(found[0])
    if not text:
        raise PermissionError(
            f"Word resume at {found[0]} exists but couldn't be read "
            f"-- it's likely open in Word (or another program) right now. Close it and retry."
        )
    return text


def load_master_resume() -> str:
    text = _master_docx_text() if personal_data.MASTER_RESUME_FILENAME else _personal_data_text()
    # Retired entries (and any active fact whose text was later retired) must
    # not reach the model at all. They used to be appended here like any other
    # fact, under "treat these as equally authoritative ground truth", so
    # retiring a bullet ADDED another copy of it to what the drafter read --
    # retirement was only honored by the fallback list in
    # get_master_bullets_by_employer().
    all_learned = load_learned_facts()
    retired_texts = {f["text"] for f in all_learned
                     if str(f.get("category", "")).startswith("retired_")}
    learned = [f for f in all_learned
               if not str(f.get("category", "")).startswith("retired_")
               and f["text"] not in retired_texts]

    # A retired line also has to leave the docx text, or "replace the old
    # wording everywhere" on the review checklist would leave the old version
    # in front of the drafter. Exact matches only (ignoring punctuation and
    # the "Label: " prefix docx lines don't have) -- never fuzzy.
    def _n(s: str) -> str:
        return re.sub(r"[^a-z0-9]", "", s.lower())
    retired_norms = set()
    for t in retired_texts:
        retired_norms.add(_n(t))
        if ": " in t:
            retired_norms.add(_n(t.split(": ", 1)[1]))
    retired_norms.discard("")
    if retired_norms:
        text = "\n".join(line for line in text.split("\n") if _n(line) not in retired_norms)

    if learned:
        # Bullets carry their employer: without it the drafter had to guess
        # which job a learned bullet belonged to.
        learned_block = "\n".join(
            f"- ({f['category']}, {f['employer']}) {f['text']}" if f.get("employer")
            else f"- ({f['category']}) {f['text']}"
            for f in learned
        )
        text += (
            "\n\nADDITIONALLY CONFIRMED FACTS (candidate-asserted via a past application review, "
            "not yet merged into the master resume file -- treat these as equally authoritative "
            "ground truth):\n" + learned_block
        )
    return text


def load_style_references() -> list[str]:
    """Best-effort -- returns whatever past examples are actually present."""
    out = []
    for p in STYLE_REFERENCE_PATHS:
        text = _extract_docx_text(p)
        if text:
            out.append(text)
    return out


def existing_application_folders() -> list[str]:
    """List company/role folders already under Resume/<year>/ for context
    (e.g. to avoid re-drafting an application that already exists)."""
    out = []
    for year_dir in RESUME_ROOT.glob("20*"):
        if not year_dir.is_dir():
            continue
        for company_dir in year_dir.iterdir():
            if not company_dir.is_dir():
                continue
            for role_dir in company_dir.iterdir():
                if role_dir.is_dir():
                    out.append(f"{company_dir.name}/{role_dir.name}")
    return out


if __name__ == "__main__":
    print("=== Master resume (first 500 chars) ===")
    print(load_master_resume()[:500])
    print("\n=== Style references found ===")
    print(len(load_style_references()))
    print("\n=== Existing application folders ===")
    print(existing_application_folders())
