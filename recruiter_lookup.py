"""
Who to send a direct note to after applying, for the "Reach the recruiter"
card on edit.html.

Names of real people never come from the AI: asked who recruits for a company,
a model can answer with confident, wrong names. So this only builds LinkedIn
people-search links. The candidate opens them while logged in and picks the
person themselves. Nothing here reads LinkedIn.
"""

from urllib.parse import quote


def linkedin_search_links(company: str, function_keyword: str = "",
                          hiring_manager_title: str = "") -> list[dict]:
    """People-search URLs, opened by the candidate in their own logged-in
    browser. Keyword search can't pin "current company" without LinkedIn's
    internal company ID, so the card tells them to apply that filter."""
    def link(label, keywords):
        return {"label": label,
                "url": "https://www.linkedin.com/search/results/people/?keywords=" + quote(keywords)}

    links = [link(f"{company} recruiters", f"{company} recruiter"),
             link(f"{company} talent acquisition", f"{company} talent acquisition")]
    if function_keyword:
        links.append(link(f"Recruiters who cover {function_keyword}",
                          f"{company} {function_keyword} recruiter"))
    if hiring_manager_title:
        links.append(link(f"Likely hiring manager ({hiring_manager_title})",
                          f"{company} {hiring_manager_title}"))
    return links
