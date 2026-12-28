"""
Web research for the "current state of the team" brief. Claude Code does it with
its own web search.

  - Every statement must come with a link to the page it came from. One without
    a link is dropped here, in code.
  - The app can't confirm that a page says what the statement claims, so
    review.html tells the person to open the link before relying on it.
  - No news, or a failed search, comes back with unavailable_reason set and the
    page says so. Never an unexplained empty brief.
  - None of this is fed into score_fit() or draft_resume_content(): they get
    RESEARCH_NOT_INCLUDED instead, so text from the web can't end up in a resume.
    The candidate carries across whatever is useful through the notes box.
"""

import logging
from dataclasses import dataclass, field
from datetime import date

import llm_client
from llm_client import NO_EM_DASH_RULE, _strip_em_dashes

logger = logging.getLogger(__name__)

RESEARCH_NOT_INCLUDED = (
    "Team research is shown to the candidate on the review page and is not included here. "
    "Make no claims about the team's current state unless the candidate's own instructions "
    "supply them."
)


@dataclass
class TeamResearch:
    # Each statement: {"text": str, "sources": [{"title": str, "url": str}, ...]}
    statements: list[dict] = field(default_factory=list)
    unavailable_reason: str = ""


def _with_sources(raw) -> list[dict]:
    out = []
    for s in raw if isinstance(raw, list) else []:
        if not isinstance(s, dict) or not isinstance(s.get("text"), str) or not s["text"].strip():
            continue
        urls = {}
        for src in s.get("sources") if isinstance(s.get("sources"), list) else []:
            url = src.get("url") if isinstance(src, dict) else None
            if isinstance(url, str) and url.startswith(("https://", "http://")):
                urls.setdefault(url, str(src.get("title") or "source"))
        if urls:
            out.append({"text": _strip_em_dashes(s["text"]).strip(),
                        "sources": [{"title": t, "url": u} for u, t in urls.items()]})
    return out


def research_team(company: str, team: str | None) -> TeamResearch:
    """Never raises -- /analyze should still produce a fit score when research
    is down, just with the outage stated plainly on the review page."""
    subject = f"{team} at {company}" if team else company
    prompt = f"""This request asks for web research. Today is {date.today().isoformat()}. Use web search to find recent,
specific information about {subject}: product launches, org changes, public statements, incidents, or
engineering blog posts from the last 12 months.

- Report only what the search results say, never what you remember. If you can't search, return an
  empty list and say so in "note".
- Prefer items specific to {subject} over generic "About the company" facts. Watch for a different
  organization with a similar name. Include dates where the results give them.
- At most 6 statements, each one sentence that stands on its own, in your own words.
- Give each statement the title and address of the page it came from, copied from the results.

{NO_EM_DASH_RULE}

Return ONLY JSON:
{{"statements": [{{"text": "...", "sources": [{{"title": "...", "url": "https://..."}}]}}], "note": "empty unless nothing useful was found"}}
"""
    try:
        res = llm_client._call_json(prompt)
    except Exception as e:
        logger.warning("Team research unavailable for %s: %s", subject, e)
        return TeamResearch(unavailable_reason=f"The search didn't finish ({e}).")
    res = res if isinstance(res, dict) else {}
    statements = _with_sources(res.get("statements"))
    if not statements:
        return TeamResearch(unavailable_reason=str(res.get("note") or "") or "No recent, specific news with a source was found.")
    return TeamResearch(statements=statements)
