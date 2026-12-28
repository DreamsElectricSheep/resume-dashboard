"""Offline checks on updates and problem reports. Run: python -m unittest"""
import io
import json
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import test_smoke  # noqa: F401  sets a throwaway environment before the app loads
import ai_queue
import app as dashboard
import problem_report
import updater

OLD = {"app.py": "x = 1\n", "version.json": '{"version": 1}', "requirements.txt": "flask\n", "gone.py": "old\n",
       "templates/a.html": "old\n", "start_dashboard.sh": "#!/bin/sh\n"}
NEW = {**OLD, "app.py": "x = 2\n", "version.json": '{"version": 2}', "templates/a.html": "new\n", "added.py": "new\n"}
del NEW["gone.py"]
MINE = {"personal_data.py": "mine", ".env": "PORT=1", "preferences.json": "{}", "learned_facts.json": "[]"}


def zipped(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            z.writestr("resume-dashboard-x/" + name, text)
    return buf.getvalue()


class UpdateTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        for name, text in {**OLD, **MINE}.items():
            (self.root / name).parent.mkdir(exist_ok=True)
            (self.root / name).write_bytes(text.encode())
        self.zips = {1: OLD, 2: NEW}
        self.runs = []

        def get(url, timeout):
            v = int(url.rsplit("/v", 1)[1])
            return mock.Mock(content=zipped(self.zips[v]), raise_for_status=lambda: None)

        def python(args, cwd):
            self.runs.append((args[0:2], cwd.name))
            return subprocess.CompletedProcess(args, 1 if args[-1] in self.failing else 0, "", "")
        self.failing = ()
        for target, name, new in ((updater, "ROOT", self.root), (updater.requests, "get", get), (updater, "_python", python),
                                  (ai_queue, "WORK", self.root / "ai_work"), (updater.time, "sleep", lambda s: None)):
            p = mock.patch.object(target, name, new)
            p.start()
            self.addCleanup(p.stop)
        updater._status.update(state="idle", message="")

    def files(self):
        return {p.relative_to(self.root).as_posix(): p.read_text() for p in self.root.rglob("*")
                if p.is_file() and p.relative_to(self.root).parts[0] not in ("before_update", "update_files", "ai_work")}

    def test_update(self):
        updater._run(2)
        self.assertEqual(updater._status["state"], "restarting", updater._status)
        self.assertEqual(self.files(), {**NEW, **MINE})
        self.assertEqual((self.root / "before_update/app.py").read_text(), "x = 1\n")
        self.assertTrue((self.root / "ai_work/restart").exists())

    def test_failed_updates_keep_the_old_version(self):
        for failing, words in ((("unittest",), "own tests"), (("import app",), "is back")):
            self.failing = failing
            updater._run(2)
            self.assertEqual(updater._status["state"], "failed")
            self.assertIn(words, updater._status["message"])
            self.assertEqual(self.files(), {**OLD, **MINE})
        with mock.patch.object(updater.requests, "get", side_effect=updater.requests.ConnectionError):
            updater._run(2)
        self.assertIn("internet", updater._status["message"])
        self.assertFalse((self.root / "ai_work/restart").exists())

    def test_bad_downloads(self):
        for bad in ("../evil.py", "personal_data.py", ".env", "ai_work/x.change.md", "C:/x.py", ".git/config"):
            self.zips[2] = {**NEW, bad: "x"}
            updater._run(2)
            self.assertEqual(updater._status["state"], "failed", bad)
            self.assertEqual(self.files(), {**OLD, **MINE})

    def test_own_changes_go_to_claude_code(self):
        (self.root / "templates/a.html").write_text("my colors\n")
        updater._run(2)
        self.assertEqual((updater._status["state"], updater._status["message"]), ("merge", "templates/a.html"))
        self.assertEqual(self.files()["app.py"], "x = 1\n")
        self.assertIn("templates/a.html", next((self.root / "ai_work").glob("*.change.md")).read_text())
        (self.root / "update_files/templates/a.html").write_text("new, my colors\n")
        updater.install()
        self.assertEqual(self.files(), {**NEW, **MINE, "templates/a.html": "new, my colors\n"})

    def test_check(self):
        with mock.patch.object(updater, "available", None):
            reply = mock.Mock(json=lambda: {"version": 99999, "notes": "<b>Faster"})
            with mock.patch.object(updater.requests, "get", return_value=reply):
                updater.check()
            home = dashboard.app.test_client().get("/")
            self.assertIn("A new version is ready", home.get_data(as_text=True))
            self.assertIn("&lt;b&gt;Faster", dashboard.app.test_client().get("/update").get_data(as_text=True))


FORM = 'x<script>var FB_PUBLIC_LOAD_DATA_ = [null,[null,[[1,"What went wrong",null,1,[[11,null,0]]],[2,"Error details",null,1,[[22,null,0]]],' \
       '[3,"App version and computer",null,1,[[33,null,0]]],[4,"Anything to add",null,1,[[44,null,0]]]]]];</script>'
FORM_URL = "https://docs.google.com/forms/d/e/abc/viewform"


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.client = dashboard.app.test_client()
        problem_report._errors.clear()

    def test_error_writes_a_report_without_data(self):
        with mock.patch.object(dashboard, "extract_job_posting", side_effect=ValueError("SECRET resume text")), \
             mock.patch.object(problem_report, "FORM_URL", FORM_URL):
            page = self.client.post("/analyze", data={"job_text": "PRIVATE posting"}).get_data(as_text=True)
        self.assertIn("Send report", page)
        r = problem_report.report()
        self.assertIn("while checking a job posting", r["what"])
        self.assertIn("ValueError", r["details"])
        self.assertIn("app.py:", r["details"])
        for private in ("SECRET", "PRIVATE", str(Path.home())):
            self.assertNotIn(private, json.dumps(r))

    def test_own_resume_never_counts_as_app_text(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        (root / "personal_data.py").write_text("x = 'Cut waste by 10% at the bakery'")
        (root / "app.py").write_text("x = 'The app said this sentence'")
        with mock.patch.object(problem_report, "ROOT", root):
            self.assertFalse(problem_report._known_text("Cut waste by 10% at the bakery"))
            self.assertTrue(problem_report._known_text("The app said this sentence"))

    def test_send(self):
        with mock.patch.object(problem_report, "FORM_URL", ""):
            self.assertNotIn("Send report", self.client.get("/report").get_data(as_text=True))  # copy only
        fields = {"what": "It broke", "details": "KeyError", "system": "Version 1", "extra": ""}
        with mock.patch.object(problem_report, "FORM_URL", FORM_URL), \
             mock.patch.object(problem_report.requests, "get", return_value=mock.Mock(text=FORM)), \
             mock.patch.object(problem_report.requests, "post",
                               return_value=mock.Mock(url=FORM_URL.replace("viewform", "formResponse"))) as post:
            self.assertEqual(self.client.post("/report/send", data=fields).get_json(), {"ok": True})
            self.assertEqual(post.call_args.args[0], "https://docs.google.com/forms/d/e/abc/formResponse")
            self.assertEqual(post.call_args.kwargs["data"], {"entry.11": "It broke", "entry.22": "KeyError",
                                                             "entry.33": "Version 1", "entry.44": ""})
            post.return_value = mock.Mock(url="https://accounts.google.com/signin")
            self.assertEqual(self.client.post("/report/send", data=fields).get_json(), {"ok": False})
        self.assertEqual(self.client.post("/report/send", data=fields, headers={"Origin": "https://evil.example"}).status_code, 403)


if __name__ == "__main__":
    unittest.main()
