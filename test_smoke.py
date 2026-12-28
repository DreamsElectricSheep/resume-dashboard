"""Offline checks on the sample resume. The AI is replaced with canned replies. Run: python -m unittest"""
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

_tmp = tempfile.TemporaryDirectory()
os.environ.update(RESUME_ROOT=_tmp.name, NO_BROWSER="1")

import ai_queue
import app as dashboard
import llm_client
import pdf_builder
import resume_loader
import waiting
import web_research
from web_research import TeamResearch

waiting.QUICK_SECONDS = 30  # canned replies are fast, so no waiting page
ai_queue.WORK = Path(_tmp.name) / "ai_work"

FIELDS = {"company": "Example Co", "team": None, "role_title": "Product Manager",
          "minimum_requirements": ["SQL"], "preferred_qualifications": [], "responsibilities": ["Run A/B tests"]}
FIT = {"overall_pct": 80, "dimensions": [], "gaps": [{"text": "Minimum requirement: SQL", "section": "skills"}]}


def fake_call_json(prompt, max_attempts=3):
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
        for p in (mock.patch.object(llm_client, "_call_json", fake_call_json),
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


class ClaudeCodeTest(unittest.TestCase):
    """The hand-off between the app and Claude Code, with this test playing Claude Code."""
    def answer_next(self, *answers):
        """Answers one request; every answer but the last is one ai_queue should refuse."""
        def work():
            while not ai_queue._open_requests():
                time.sleep(0.02)
            request = ai_queue._open_requests()[0]
            self.request_text = request.read_text(encoding="utf-8")
            rid = request.name.split(".")[0]
            for a in answers:
                (ai_queue.WORK / f"{rid}.answer.json").write_text(a, encoding="utf-8")
                self.codes.append(ai_queue.main(["done", rid]))
        self.codes = []
        for p in (mock.patch.object(ai_queue, "NEXT_REQUEST_SECONDS", 0), mock.patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)
        t = threading.Thread(target=work, daemon=True)
        t.start()
        self.addCleanup(t.join, 5)
        return t

    def test_round_trip(self):
        t = self.answer_next('{"company": oops}', '{"company": "Caf\u00e9 Co"}')
        self.assertEqual(llm_client.extract_job_posting("a posting"), {"company": "Caf\u00e9 Co"})
        t.join(5)
        self.assertEqual(self.codes, [1, 0])  # the broken answer was sent back
        self.assertIn("a posting", self.request_text)
        self.assertEqual(list(ai_queue.WORK.glob("*.json")) + list(ai_queue.WORK.glob("*.md")), [])

    def test_state(self):
        ai_queue.reset("http://127.0.0.1:1")
        self.assertEqual(ai_queue.state(), "away")
        ai_queue._touch("waiting")
        self.assertEqual(ai_queue.state(), "ready")

    def test_waiting_page(self):
        client = dashboard.app.test_client()
        with mock.patch.object(waiting, "QUICK_SECONDS", 0.05), \
             mock.patch.object(llm_client, "_call_json", lambda *a, **k: time.sleep(0.5) or {}):
            r = client.post("/analyze", data={"job_text": "x"})
            self.assertEqual(r.status_code, 303)
            self.assertIn("Claude Code is working", client.get(r.location).get_data(as_text=True))
            while not client.get(r.location + "/status").get_json()["done"]:
                time.sleep(0.05)
            self.assertIn("no job requirements were found", client.get(r.location).get_data(as_text=True))
            # The small JSON calls hold the line open instead.
            r = client.post("/suggest_options", data={"role_key": dashboard.ROLE_KEYS[0], "requirement": "x"})
            self.assertEqual(r.get_json(), {"options": []})
        self.assertEqual(client.get("/working/unknown").location, "/")

    def test_research_needs_sources(self):
        reply = {"statements": [{"text": "No link", "sources": []},
                                {"text": "Bad link", "sources": [{"title": "x", "url": "javascript:alert(1)"}]},
                                {"text": "Launched it", "sources": [{"title": "Blog", "url": "https://example.com/a"}]}]}
        with mock.patch.object(llm_client, "_call_json", lambda *a: reply):
            self.assertEqual([s["text"] for s in web_research.research_team("Example Co", None).statements], ["Launched it"])
        with mock.patch.object(llm_client, "_call_json", lambda *a: {"statements": [], "note": "Nothing found."}):
            self.assertEqual(web_research.research_team("Example Co", None).unavailable_reason, "Nothing found.")


if __name__ == "__main__":
    unittest.main()
