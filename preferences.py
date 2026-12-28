"""
How this person wants their dashboard: the "Make it yours" setup page. Saved in
preferences.json, which is gitignored, and read fresh each time, so a change
applies right away. Without the file, everything uses DEFAULTS.

Anything these settings don't cover is a change to the app itself, which the
person's own Claude Code makes on their computer (ai_queue.leave_change).
"""

import json
from pathlib import Path

PATH = Path(__file__).resolve().parent / "preferences.json"

SECTIONS = {"summary": "Summary", "skills": "Skills", "education": "Education and certifications",
            "interests": "Projects and interests"}
CHOICES = {
    "pages": {"2": "Up to two pages", "1": "One page"},
    "look": {"classic": "Classic, with centered headings", "modern": "Modern, with headings on the left"},
    "color": {"black": "Black", "navy": "Navy", "green": "Green", "burgundy": "Burgundy"},
    "paper": {"letter": "US Letter", "a4": "A4"},
    "order": {"experience": "Work experience", "skills": "Skills"},
    "voice": {"balanced": "Balanced", "plain": "Plain and modest", "bold": "Confident and direct"},
}
VOICE_RULES = {
    "balanced": "",
    "plain": "Write plainly and modestly: everyday words, short sentences, no superlatives.",
    "bold": "Write with confidence: lead with the result and use strong verbs, without claiming more than the facts show.",
}
DEFAULTS = {**{k: next(iter(v)) for k, v in CHOICES.items()},
            "sections": list(SECTIONS), "job_focus": "", "rules": "", "research": True, "recruiter": True}


def clean(raw) -> dict:
    """Any saved or submitted settings as a complete, valid set."""
    raw = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULTS)
    for k, options in CHOICES.items():
        if str(raw.get(k)) in options:
            out[k] = str(raw[k])
    if isinstance(raw.get("sections"), list):
        out["sections"] = [s for s in SECTIONS if s in raw["sections"]]
    for k in ("job_focus", "rules"):
        if isinstance(raw.get(k), str):
            out[k] = raw[k].strip()[:2000]
    for k in ("research", "recruiter"):
        if isinstance(raw.get(k), bool):
            out[k] = raw[k]
    return out


def load() -> dict:
    try:
        return clean(json.loads(PATH.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return clean({})


def save(raw: dict):
    PATH.write_text(json.dumps(clean(raw), indent=2, ensure_ascii=False), encoding="utf-8")


def from_form(form) -> dict:
    raw = {k: form.get(k, "") for k in (*CHOICES, "job_focus", "rules")}
    raw["sections"] = form.getlist("sections")
    raw["research"], raw["recruiter"] = bool(form.get("research")), bool(form.get("recruiter"))
    return clean(raw)


def max_pages() -> int:
    return int(load()["pages"])


def prompt_block() -> str:
    """The person's standing wishes, for the prompts that write resume text."""
    p = load()
    lines = [VOICE_RULES[p["voice"]]]
    if p["job_focus"]:
        lines.append(f"The kind of work they want next: {p['job_focus']}. Use this for emphasis only.")
    if p["rules"]:
        lines.append(f"Their own rules for every resume: {p['rules']}")
    lines = [f"- {line}" for line in lines if line]
    if not lines:
        return ""
    return ("\nTHE CANDIDATE'S STANDING PREFERENCES (follow them, but an instruction for this draft wins, and so do "
            "the rules on facts. They are never a source of facts and never go in new_facts_to_save):\n"
            + "\n".join(lines) + "\n")
