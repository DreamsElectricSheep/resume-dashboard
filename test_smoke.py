"""Offline checks on the sample resume. The AI is replaced with canned replies. Run: python -m unittest"""
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

_tmp = tempfile.TemporaryDirectory()
os.environ.update(RESUME_ROOT=_tmp.name, GEMINI_API_KEY="", LLM_BASE_URL="", HUNTER_API_KEY="")

import app as dashboard
import llm_client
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


class ProviderTest(unittest.TestCase):
    """The LLM_BASE_URL path, against a stand-in server on this computer."""
    def test_openai_compatible(self):
        seen = {}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                seen.update(path=self.path, auth=self.headers.get("Authorization"),
                            body=json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                reply = json.dumps({"choices": [{"finish_reason": "stop", "message": {
                    "content": "<think>hmm</think>```json\n{\"company\": \"Example Co\"}\n```"}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with mock.patch.multiple(llm_client, LLM_BASE_URL=f"http://127.0.0.1:{server.server_port}/v1",
                                 LLM_MODEL="test-model", LLM_API_KEY="k"):
            self.assertEqual(llm_client.extract_job_posting("a posting"), {"company": "Example Co"})
        self.assertEqual((seen["path"], seen["auth"], seen["body"]["model"]),
                         ("/v1/chat/completions", "Bearer k", "test-model"))

    def test_nothing_set_up(self):
        with self.assertRaisesRegex(RuntimeError, "No AI is set up"):
            llm_client._call("hi", "any")


if __name__ == "__main__":
    unittest.main()
