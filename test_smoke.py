"""Offline checks on the sample resume. Gemini is replaced with canned replies. Run: python -m unittest"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_tmp = tempfile.TemporaryDirectory()
os.environ.update(RESUME_ROOT=_tmp.name, GEMINI_API_KEY="", HUNTER_API_KEY="")

import app as dashboard
import gemini_client
import pdf_builder
import resume_loader
from web_research import TeamResearch

FIELDS = {"company": "Example Co", "team": None, "role_title": "Product Manager",
          "minimum_requirements": ["SQL"], "preferred_qualifications": [], "responsibilities": ["Run A/B tests"]}
FIT = {"overall_pct": 80, "dimensions": [], "gaps": [{"text": "Minimum requirement: SQL", "section": "skills"}]}


def fake_call_json(prompt, model, temperature=0.3, max_attempts=3):
    if prompt.startswith("Extract structured fields"):
        return dict(FIELDS)
    if prompt.startswith("Score how well"):
        return {"fit_score": FIT}
    if prompt.startswith("You are tailoring a resume"):
        return {"tailored_summary": "Product manager.", "experience_bullets": {}, "skills_section": []}
    raise RuntimeError("no canned reply")


class SmokeTest(unittest.TestCase):
    def setUp(self):
        self.client = dashboard.app.test_client()
        facts = Path(_tmp.name) / "facts.json"
        for p in (mock.patch.object(gemini_client, "_call_json", fake_call_json),
                  mock.patch.object(dashboard, "research_team", lambda *a: TeamResearch(unavailable_reason="test")),
                  mock.patch.object(resume_loader, "LEARNED_FACTS_PATH", facts)):
            p.start()
            self.addCleanup(p.stop)

    def test_home_page(self):
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_analyze_and_generate(self):
        page = self.client.post("/analyze", data={"job_text": "Product Manager at Example Co"}).get_data(as_text=True)
        self.assertIn("overall fit", page)
        carry = json.dumps({"job_fields": FIELDS, "research_brief": "", "fit": FIT, "coverage": []})
        page = self.client.post("/generate", data={"carry_state": carry}).get_data(as_text=True)
        self.assertIn("Recruiter screen", page)
        self.assertIn(dashboard.EMPLOYMENT_META[0]["employer"], page)

    def test_pdf_with_and_without_calibri(self):
        for folders in (pdf_builder._FONT_DIR_CANDIDATES, []):
            with mock.patch.object(pdf_builder, "_FONT_DIR_CANDIDATES", folders), \
                 mock.patch.object(pdf_builder, "_FONT_REGISTERED", False):
                page = self.client.post("/generate-pdf", data={
                    "company": "Example Co", "role_title": "PM", "summary": "Hi", "employer_0": "Acme Corp",
                    "bullets_0": "Label: did a thing."}).get_data(as_text=True)
                self.assertIn("has been rebuilt", page)
        pdf_builder._FONT_REGISTERED = False
        pdfs = list(Path(_tmp.name).rglob("*.pdf"))
        self.assertEqual(len(pdfs), 1)
        self.assertTrue(pdfs[0].read_bytes().startswith(b"%PDF"))

    def test_every_job_has_bullets(self):
        for m in resume_loader.EMPLOYMENT_META:
            self.assertTrue(resume_loader.MASTER_BULLETS_BY_EMPLOYER.get(m["role_key"]), m["role_key"])


if __name__ == "__main__":
    unittest.main()
