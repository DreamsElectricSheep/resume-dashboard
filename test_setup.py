"""Offline checks on the setup pages, with made-up resumes and canned AI replies. Run: python -m unittest"""
import io
import json
import re
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import test_smoke  # noqa: F401  sets a throwaway environment before the app loads
import ai_queue
import app as dashboard
import llm_client
import preferences
import resume_loader
import setup_wizard as wizard

OLD = """Sam Rivera
Denver, CO | 555-555-0101 | sam@example.com
Northwind Bakery
Shift Lead, Jan 2015 - Mar 2018
Ran the morning shift for a team of 6
Cut waste by 10% with a new ordering sheet
Skills: Excel, Scheduling
Certified Food Manager, ServSafe, May 2016
"""
NEW = """Sam Rivera
Denver, CO | 555-555-0102 | sam@example.com
Contoso Foods
Operations Manager, Apr 2018 - Present
Opened 3 new kitchens on schedule
Northwind Bakery
Shift Lead, Jan 2015 - Apr 2018
Ran the morning shift for a team of 8
Trained new hires
Skills: Excel, SQL
"""
FACTS = {
    "old": {"contact": {"name": "Sam Rivera", "phone": "555-555-0101"},
            "jobs": [{"employer": "Northwind Bakery", "title": "Shift Lead", "dates": "Jan 2015 - Mar 2018",
                      "bullets": ["Ran the morning shift for a team of 6", "Cut waste by 10% with a new ordering sheet",
                                  "Won Employee of the Year"]}],  # not in the resume
            "skills": ["Excel", "Scheduling"], "education": ["Certified Food Manager, ServSafe, May 2016"], "projects": []},
    "new": {"contact": {"name": "Sam Rivera", "phone": "555-555-0102"},
            "jobs": [{"employer": "Northwind Bakery", "title": "Shift Lead", "dates": "Jan 2015 - Apr 2018",
                      "bullets": ["Ran the morning shift for a team of 8", "Trained new hires"]},
                     {"employer": "Contoso Foods", "title": "Operations Manager", "dates": "Apr 2018 - Present",
                      "bullets": ["Opened 3 new kitchens on schedule"]}],
            "skills": ["Excel", "SQL"], "education": [], "projects": []},
}


def fake_call_json(prompt, max_attempts=3):
    if prompt.startswith("Split this resume"):
        return FACTS["old" if "Mar 2018" in prompt else "new"]
    if "Sort these skills" in prompt:
        return {"groups": [{"label": "Tools", "items": [0, 99]}], "repeats": [0, 1]}  # one bad number, one skill left out, one repeat
    lines = dict(re.findall(r"^(\d+)\. (.*)$", prompt, flags=re.M))
    word = "Northwind" if "SAME job" in prompt else "morning shift"
    return {"groups": [[int(i) for i, s in lines.items() if word in s]]}


def docx(text):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", "".join(f"<w:p><w:t>{l}</w:t></w:p>" for l in text.splitlines()))
    return buf.getvalue()


class SetupTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.client = dashboard.app.test_client()
        for p in (mock.patch.object(wizard, "PROFILE_PATH", self.dir / "personal_data.py"),
                  mock.patch.object(wizard, "DRAFT_PATH", self.dir / "draft.json"),
                  mock.patch.object(resume_loader, "PROFILE_PATH", self.dir / "personal_data.py"),
                  mock.patch.object(llm_client, "_call_json", fake_call_json)):
            p.start()
            self.addCleanup(p.stop)
        dashboard.refresh_profile()

    def doCleanups(self):
        ok = super().doCleanups()
        dashboard.refresh_profile()
        return ok

    def build(self):
        r = self.client.post("/setup/resumes", data={"resumes": [(io.BytesIO(docx(OLD)), "old.docx"),
                                                                 (io.BytesIO(NEW.encode()), "new.txt"),
                                                                 (io.BytesIO(b"x"), "photo.jpg")]})
        self.assertEqual(r.location, "/setup/building")
        for _ in range(100):
            s = self.client.get("/setup/status").get_json()
            if s["status"] != "running":
                break
            time.sleep(0.05)
        self.assertEqual(s["status"], "done", s)
        return json.loads((self.dir / "draft.json").read_text(encoding="utf-8"))

    def test_master_resume(self):
        draft = self.build()
        self.assertEqual([j["employer"] for j in draft["jobs"]], ["Contoso Foods", "Northwind Bakery"])
        bakery = draft["jobs"][1]
        self.assertEqual(bakery["questions"], [{"options": ["Ran the morning shift for a team of 6",
                                                            "Ran the morning shift for a team of 8"]}])
        self.assertEqual(bakery["bullets"], ["Cut waste by 10% with a new ordering sheet", "Trained new hires"])
        self.assertTrue(any("different dates" in n for n in bakery["notes"]))
        self.assertEqual([u["text"] for u in draft["unmatched"]], ["Won Employee of the Year"])
        self.assertEqual(draft["skills"], ["Tools: Excel", "Other: SQL"])
        self.assertTrue(any("left out: Scheduling." in w for w in draft["warnings"]))
        self.assertTrue(any("photo.jpg" in w for w in draft["warnings"]))
        self.assertIn("555-555-0102", draft["contact_notes"][0])

    def test_review_and_save(self):
        self.build()
        page = self.client.get("/setup/review").get_data(as_text=True)
        self.assertIn("Which is right?", page)
        form = {"job_count": "2", "contact_name": "Sam Rivera", "skills": "Tools: Excel", "education": "", "projects": "",
                "job_0_employer": "Northwind Bakery", "job_0_title": "Shift Lead", "job_0_dates": "2015 - 2018",
                "job_0_bullets": "• Trained new hires", "job_0_questions": "1", "job_0_q0": "1", "job_0_q0_count": "2",
                "job_0_q0_o0": "team of 6", "job_0_q0_o1": 'team of "8"',
                "job_1_employer": "Northwind Bakery", "job_1_title": "Baker", "job_1_dates": "2012 - 2014",
                "job_1_bullets": "Baked", "job_1_questions": "0"}
        self.assertEqual(self.client.post("/setup/review", data=form).location, "/setup/style?first=1")
        self.assertFalse(resume_loader.USING_SAMPLE_DATA)
        self.assertEqual(dashboard.ROLE_KEYS, ["NORTHWIND BAKERY (Shift Lead)", "NORTHWIND BAKERY (Baker)"])
        self.assertEqual(resume_loader.MASTER_BULLETS_BY_EMPLOYER[dashboard.ROLE_KEYS[0]], ["Trained new hires", 'team of "8"'])
        self.assertNotIn("sample resume", self.client.get("/").get_data(as_text=True))
        self.client.post("/setup/review", data=form)
        self.assertEqual(len(list(self.dir.glob("personal_data.py.bak_*"))), 1)

    def test_notes_become_bullets_to_check(self):
        with mock.patch.object(llm_client, "compose_checklist_bullets",
                               lambda a, j: ([{"index": a[0]["index"], "bullet": "Training: Trained 12 hires a year."}], [])):
            page = self.client.post("/setup/review", data={"job_count": "1", "contact_name": "Sam", "job_0_employer": "X",
                                                           "job_0_bullets": "Baked", "job_0_more": "trained 12 a year"}).get_data(as_text=True)
        self.assertIn("Trained 12 hires a year", page)
        self.assertFalse((self.dir / "personal_data.py").exists())

    def test_claude_code_connection(self):
        with mock.patch.object(ai_queue, "state", lambda: "away"):
            self.assertEqual(self.client.get("/setup").location, "/setup/claude")
            self.assertIn("/dashboard", self.client.get("/setup/claude").get_data(as_text=True))
            with mock.patch.object(wizard, "_find_claude", lambda: None):
                self.assertEqual(self.client.get("/setup/claude/status").get_json(),
                                 {"state": "away", "installed": False, "signed_in": None})
            reply = mock.Mock(stdout='{"loggedIn": true, "email": "someone@example.com"}')
            with mock.patch.object(wizard, "_find_claude", lambda: "claude"), \
                 mock.patch.object(wizard.subprocess, "run", return_value=reply):
                self.assertEqual(self.client.get("/setup/claude/status").get_json(),
                                 {"state": "away", "installed": True, "signed_in": True})
        with mock.patch.object(ai_queue, "state", lambda: "ready"):
            self.assertEqual(self.client.get("/setup").location, "/setup/resumes")

    def test_other_websites_are_refused(self):
        self.assertEqual(self.client.post("/setup/resumes", headers={"Origin": "https://evil.example"}).status_code, 403)
        self.assertEqual(self.client.get("/", headers={"Host": "evil.example"}).status_code, 403)

    def test_make_it_yours(self):
        from pypdf import PdfReader
        with mock.patch.object(preferences, "PATH", self.dir / "preferences.json"), \
             mock.patch.object(ai_queue, "WORK", self.dir / "ai_work"):
            self.assertIn("What kinds of jobs", self.client.get("/setup/style").get_data(as_text=True))
            self.assertEqual(preferences.prompt_block(), "")
            form = {"pages": "1", "look": "modern", "color": "navy", "paper": "a4", "order": "skills", "voice": "plain",
                    "sections": ["skills", "nonsense"], "job_focus": "bakery jobs", "rules": "Never say passionate"}
            shown = self.client.post("/setup/style/preview", data=form)
            page = PdfReader(io.BytesIO(shown.data)).pages[0]
            text = page.extract_text()
            self.assertEqual(round(float(page.mediabox.width)), 595)
            self.assertLess(text.index("SKILLS"), text.index("PROFESSIONAL EXPERIENCE"))
            self.assertNotIn("EDUCATION", text)
            self.assertFalse(preferences.PATH.exists())  # a preview saves nothing

            self.assertEqual(self.client.post("/setup/style", data=form).location, "/setup/done")
            p = preferences.load()
            self.assertEqual((p["sections"], p["research"], preferences.max_pages()), (["skills"], False, 1))
            self.assertIn("bakery jobs", preferences.prompt_block())
            self.assertIn("Never say passionate", preferences.prompt_block())
            preferences.PATH.write_text('{"pages": "9", "sections": 3}', encoding="utf-8")
            self.assertEqual(preferences.load(), preferences.DEFAULTS)

            self.assertEqual(self.client.post("/setup/style", data={**form, "wish": "Add a cover letter"}).location,
                             "/setup/done?change=1")
            self.assertTrue(ai_queue._wait(0))
            self.assertFalse(ai_queue._wait(0))  # listed once, so other requests can go on
            seen = next(ai_queue.WORK.glob("*.seen.md"))
            self.assertEqual(seen.read_text(encoding="utf-8"), "Add a cover letter")
            ai_queue.reset("http://127.0.0.1:1")
            self.assertTrue(ai_queue._wait(0))  # not lost when the dashboard is closed
            with mock.patch.object(ai_queue, "NEXT_REQUEST_SECONDS", 0):
                self.assertEqual(ai_queue.main(["done", seen.name[:8]]), 0)
            self.assertFalse(list(ai_queue.WORK.glob("*.seen.md")))

    def test_pdf_resume(self):
        from reportlab.pdfgen import canvas
        buf = io.BytesIO()
        c = canvas.Canvas(buf)
        for i, line in enumerate(OLD.splitlines()):
            c.drawString(50, 780 - 16 * i, line)
        c.save()
        self.assertIn("Cut waste by 10%", wizard.read_resume_file("a.PDF", buf.getvalue()))

    def test_dates_sort(self):
        dates = ["2012 - 2014", "Apr 2018 – Present", "03/2016 - 01/2018", "", "Jan 2015 - Mar 2018"]
        self.assertEqual(sorted(dates, key=wizard._date_key, reverse=True),
                         ["Apr 2018 – Present", "Jan 2015 - Mar 2018", "03/2016 - 01/2018", "2012 - 2014", ""])


if __name__ == "__main__":
    unittest.main()
