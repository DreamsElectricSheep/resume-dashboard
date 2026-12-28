"""
One-click updates. No GitHub account or git needed.

At start, and then twice a day, the app reads version.json from the public repo.
When there is a newer version, pages show a link to /update, and nothing changes
until the person clicks the button there. The update then:

  1. downloads the new version, and the one they have, to see what they changed
  2. runs the new version's own tests in a separate folder (update_files)
  3. copies the current files to before_update, then puts the new ones in place
  4. checks that the app loads with their data, and puts the old files back if not

If they changed the app themselves, step 2 stops first and their own Claude Code
moves their changes into update_files. "python updater.py finish" does the rest.

The person's own files (PRIVATE) are never touched. UPDATE_CHECK=off in .env
turns the check off.
"""

import fnmatch
import io
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path, PurePosixPath

import requests
from flask import Blueprint, redirect, render_template

import ai_queue

REPO = "DreamsElectricSheep/resume-dashboard"
LATEST_URL = f"https://raw.githubusercontent.com/{REPO}/main/version.json"
ZIP_URL = f"https://codeload.github.com/{REPO}/zip/refs/tags/v{{version}}"
CHECK_HOURS = 12
MAX_BYTES = 50_000_000

ROOT = Path(__file__).resolve().parent
PRIVATE = ("personal_data.py*", "learned_facts*", "master_draft.json*", "preferences.json", ".env", "ai_work", "venv",
           ".git", "before_update", "before_my_changes", "update_files", "dashboard.log")

bp = Blueprint("updater", __name__)
available = None  # {"version": 3, "notes": "..."} once a newer version is known
_status = {"state": "idle", "message": ""}
_lock = threading.Lock()


class UpdateError(Exception):
    """The message is shown to the person."""


def installed_version() -> int:
    try:
        return int(json.loads((ROOT / "version.json").read_text(encoding="utf-8"))["version"])
    except (OSError, ValueError, KeyError, TypeError):
        return 0


# ---- Checking ------------------------------------------------------------

def check():
    global available
    latest = requests.get(LATEST_URL, timeout=10)
    latest.raise_for_status()
    latest = latest.json()
    version = int(latest["version"])
    available = {"version": version, "notes": str(latest.get("notes", ""))[:1000]} if version > installed_version() else None


def start_checking():
    if os.environ.get("UPDATE_CHECK", "").lower() == "off":
        return

    def loop():
        while True:
            try:
                check()
            except Exception:
                pass  # offline, or GitHub is down: try again later
            time.sleep(CHECK_HOURS * 3600)
    threading.Thread(target=loop, daemon=True).start()


# ---- Updating ------------------------------------------------------------

def _is_private(name: str) -> bool:
    return any(fnmatch.fnmatch(name.split("/")[0].lower(), p) for p in PRIVATE)


def _download(version: int) -> dict[str, bytes]:
    """The app's files in one version, by path."""
    try:
        r = requests.get(ZIP_URL.format(version=version), timeout=60)
        r.raise_for_status()
    except requests.RequestException:
        raise UpdateError(f"Couldn't download version {version}. Check your internet connection and try again later.")
    files = {}
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_BYTES:
            raise UpdateError("The download looks wrong, so nothing was changed.")
        for i in z.infolist():
            name = i.filename.partition("/")[2]  # inside one top folder
            if i.is_dir() or not name:
                continue
            if "\\" in name or ":" in name or ".." in PurePosixPath(name).parts or name.startswith("/") or _is_private(name):
                print(f"Update refused because of this file in it: {name}", flush=True)
                raise UpdateError("The download looks wrong, so nothing was changed.")
            files[name] = z.read(i)
    if "app.py" not in files or "version.json" not in files:
        raise UpdateError("The download looks wrong, so nothing was changed.")
    return files


def _same(a: bytes | None, b: bytes | None) -> bool:
    return a is not None and b is not None and a.replace(b"\r\n", b"\n") == b.replace(b"\r\n", b"\n")


def _write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".new")
    tmp.write_bytes(data)
    if path.suffix in (".sh", ".command"):
        tmp.chmod(0o755)
    os.replace(tmp, path)


def prepare(version: int) -> list[str]:
    """Puts the new version in update_files. Returns the files the person
    changed themselves, which the new version would overwrite."""
    new, old = _download(version), _download(installed_version())
    stage = ROOT / "update_files"
    shutil.rmtree(stage, ignore_errors=True)
    for name, data in new.items():
        _write(stage / name, data)
    changed = []
    for name in sorted({*new, *old}):
        path = ROOT / name
        if path.is_file():
            mine = path.read_bytes()
            if not _same(mine, old.get(name)) and not _same(mine, new.get(name)):
                changed.append(name)
    removed = [n for n in old if n not in new and n not in changed]
    (stage / "update_plan.json").write_text(json.dumps({"removed": removed}), encoding="utf-8")
    return changed


def _python(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([sys.executable, *args], cwd=cwd, env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=600)


def install():
    """Tests what's in update_files, then swaps it in. On any problem the
    version they had stays, or is put back."""
    stage = ROOT / "update_files"
    try:
        removed = json.loads((stage / "update_plan.json").read_text(encoding="utf-8"))["removed"]
    except (OSError, ValueError, KeyError):
        raise UpdateError("There is no update ready to install.")
    new_files = {p.relative_to(stage).as_posix(): p.read_bytes() for p in stage.rglob("*")
                 if p.is_file() and p.name != "update_plan.json" and "__pycache__" not in p.parts}
    if any(_is_private(n) for n in [*new_files, *removed]):
        raise UpdateError("The update would touch your own files, so nothing was changed.")
    old_needs = ROOT / "requirements.txt"
    new_needs = not _same(old_needs.read_bytes(), new_files.get("requirements.txt"))

    def pip(folder):
        return _python(["-m", "pip", "install", "-q", "-r", "requirements.txt"], folder).returncode == 0

    if new_needs and not pip(stage):
        pip(ROOT)
        raise UpdateError("Couldn't install what the new version needs. You still have the version you had.")
    test = _python(["-m", "unittest"], stage)
    if test.returncode:
        if new_needs:
            pip(ROOT)
        print(test.stderr[-3000:], flush=True)
        raise UpdateError("The new version didn't pass its own tests on this computer. You still have the version you had.")

    backup = ROOT / "before_update"
    shutil.rmtree(backup, ignore_errors=True)
    had = {}
    for name in [*new_files, *removed]:
        if (ROOT / name).is_file():
            had[name] = (ROOT / name).read_bytes()
            _write(backup / name, had[name])
    try:
        for name, data in new_files.items():
            _write(ROOT / name, data)
        for name in removed:
            (ROOT / name).unlink(missing_ok=True)
        loads = _python(["-c", "import app"], ROOT)
        if loads.returncode:
            raise RuntimeError(loads.stderr[-3000:])
    except Exception as e:
        print(f"Update failed: {e}", flush=True)
        for name in new_files:
            if name not in had:
                (ROOT / name).unlink(missing_ok=True)
        for name, data in had.items():
            _write(ROOT / name, data)
        if new_needs:
            pip(ROOT)
        raise UpdateError("The new version didn't start with your data, so the version you had is back.")
    if (ROOT / "venv").is_dir():
        shutil.copyfile(ROOT / "requirements.txt", ROOT / "venv" / "installed.txt")
    shutil.rmtree(stage, ignore_errors=True)


def _merge_request(version: int, changed: list[str]) -> str:
    return (f"Update Resume Dashboard to version {version}. I changed these files myself, so the update button can't "
            f"replace them: {', '.join(changed)}.\n\nThe new version is in update_files/. In plain words, tell me what "
            "will change. Then edit only the copies in update_files/, so they have everything new and also keep my "
            "changes. When that's done, run `updater.py finish` with the same Python. It tests the result, keeps a copy of my current "
            "files in before_update/, installs it, and restarts the dashboard.")


def _run(version: int):
    try:
        changed = prepare(version)
        if changed:
            ai_queue.leave_change(_merge_request(version, changed))
            _status.update(state="merge", message=", ".join(changed))
            return
        install()
        _status.update(state="restarting", message="")
        time.sleep(1)  # lets the page see that
        ai_queue.request_restart()
    except UpdateError as e:
        _status.update(state="failed", message=str(e))
    except Exception as e:
        print(f"Update failed: {type(e).__name__}: {e}", flush=True)
        _status.update(state="failed", message="Something went wrong with the update. You still have the version you had.")


# ---- Pages ---------------------------------------------------------------

@bp.route("/update")
def page():
    return render_template("update.html", installed=installed_version(), status=_status)


@bp.route("/update/status")
def status():
    return {**_status, "installed": installed_version()}


@bp.route("/update", methods=["POST"])
def start():
    with _lock:
        if available and _status["state"] not in ("working", "restarting"):
            if any(ai_queue.WORK.glob("*.request.md")):
                _status.update(state="failed", message="Claude Code is still working on something. Wait for it to finish, then try again.")
            else:
                _status.update(state="working", message="")
                threading.Thread(target=_run, args=(available["version"],), daemon=True).start()
    return redirect("/update", 303)


if __name__ == "__main__":
    if sys.argv[1:] != ["finish"]:
        sys.exit(__doc__)
    try:
        install()
    except UpdateError as e:
        sys.exit(str(e))
    print("Installed.")
    sys.exit(ai_queue.main(["restart"]))
