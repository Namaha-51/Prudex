"""Set up and open Prudex on this computer with one command.

Windows: double-click start-windows.bat. macOS and Linux: bash start-mac-linux.sh.
The first run installs everything inside this folder and takes a while. Later runs skip the finished steps.
"""
from __future__ import annotations

import getpass
import hashlib
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
ENV_FILE = BACKEND / ".env"
VENV = BACKEND / ".venv"
WINDOWS = os.name == "nt"
VENV_PYTHON = VENV / ("Scripts/python.exe" if WINDOWS else "bin/python")
INDEX_DIR = BACKEND / ".prudex_chroma"
HOST = "127.0.0.1"
MIN_PYTHON = (3, 12)
MIN_NODE = (20, 9)
FRONTEND_SOURCES = ("app", "components", "lib", "public", "types", "package-lock.json", "next.config.ts",
                    "postcss.config.mjs", "tsconfig.json")
KEY_LINE = re.compile(r"^PRUDEX_LLM_API_KEY=.*$", re.MULTILINE)


class SetupError(Exception):
    """A problem the person can fix, explained in plain words."""


def say(text: str) -> None:
    print(f"\n>> {text}", flush=True)


def run(command: list, cwd: Path, problem: str) -> None:
    if subprocess.run([str(part) for part in command], cwd=cwd).returncode != 0:
        raise SetupError(problem)


def fingerprint(*paths: Path) -> str:
    """One hash for the contents of these files and folders."""
    digest = hashlib.sha256()
    for path in paths:
        files = sorted(p for p in path.rglob("*") if p.is_file()) if path.is_dir() else [path]
        for file in files:
            if file.is_file():
                digest.update(file.relative_to(ROOT).as_posix().encode())
                digest.update(file.read_bytes())
    return digest.hexdigest()


def is_done(marker: Path, value: str) -> bool:
    return marker.is_file() and marker.read_text(encoding="utf-8") == value


def mark_done(marker: Path, value: str) -> None:
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(value, encoding="utf-8")


def find_node() -> tuple[str, str]:
    node, npm = shutil.which("node"), shutil.which("npm")
    help_text = "Install the LTS version from https://nodejs.org, then start Prudex again."
    if not node or not npm:
        raise SetupError(f"Node.js is not installed. {help_text}")
    version = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip()
    numbers = tuple(int(part) for part in re.findall(r"\d+", version)[:2])
    if numbers < MIN_NODE:
        raise SetupError(f"Node.js {version} is too old. {help_text}")
    return node, npm


def set_up_backend() -> None:
    requirements = BACKEND / "requirements.txt"
    marker, value = VENV / ".prudex-installed", fingerprint(requirements)
    if VENV_PYTHON.is_file() and is_done(marker, value):
        return
    say("Installing the backend (a few minutes, first time only)")
    if not VENV_PYTHON.is_file():
        run([sys.executable, "-m", "venv", VENV], BACKEND,
            "Python could not create its environment. On Ubuntu or Debian, install the python3-venv package first.")
    run([VENV_PYTHON, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r", requirements], BACKEND,
        "The backend packages did not install. Check your internet connection and try again.")
    mark_done(marker, value)


def set_up_key() -> None:
    if not ENV_FILE.is_file():
        shutil.copyfile(BACKEND / ".env.example", ENV_FILE)
    text = ENV_FILE.read_text(encoding="utf-8")
    current = KEY_LINE.search(text)
    if os.environ.get("PRUDEX_LLM_API_KEY") or (current and current.group().split("=", 1)[1].strip().strip("\"'")):
        return
    say("Prudex needs an API key for a language model")
    print("The settings are filled in for Groq. You can create a key at https://console.groq.com/keys")
    print("To use another provider, close this window and edit backend/.env first (see the README).")
    print("Your key is saved only in backend/.env on this computer. Prudex sends it only to the model provider.")
    key = getpass.getpass("Paste your key and press Enter (nothing will show while you paste): ").strip()
    if not key or re.search(r"\s", key):
        raise SetupError("That does not look like a key. Start Prudex again and paste it once more.")
    line = f"PRUDEX_LLM_API_KEY={key}"
    text = KEY_LINE.sub(lambda _: line, text, count=1) if current else f"{text.rstrip()}\n{line}\n"
    ENV_FILE.write_text(text, encoding="utf-8")
    if not WINDOWS:
        ENV_FILE.chmod(0o600)


def set_up_index() -> None:
    marker = INDEX_DIR / ".prudex-indexed"
    value = fingerprint(BACKEND / "knowledge_base", BACKEND / "engines")
    if is_done(marker, value):
        return
    say("Building the company search index (often 10 minutes or more, first time only)")
    print("You can use your computer meanwhile. If it stops, start Prudex again and it carries on from there.")
    run([VENV_PYTHON, BACKEND / "scripts" / "build_index.py"], BACKEND,
        "The search index did not finish. Start Prudex again to carry on from where it stopped.")
    mark_done(marker, value)


def set_up_frontend(node: str, npm: str) -> None:
    modules = ROOT / "node_modules"
    marker, value = modules / ".prudex-installed", fingerprint(ROOT / "package-lock.json")
    if not is_done(marker, value):
        say("Installing the website (a few minutes, first time only)")
        run([npm, "ci", "--no-audit", "--no-fund"], ROOT,
            "The website packages did not install. Check your internet connection and try again.")
        mark_done(marker, value)
    marker, value = ROOT / ".next" / ".prudex-built", fingerprint(*(ROOT / name for name in FRONTEND_SOURCES))
    if not is_done(marker, value):
        say("Preparing the website (about a minute)")
        run([node, ROOT / "node_modules/next/dist/bin/next", "build", "--webpack"], ROOT,
            "The website could not be prepared. The messages above say why.")
        mark_done(marker, value)


def free_port(preferred: int) -> int:
    for port in range(preferred, preferred + 20):
        with socket.socket() as probe:
            if probe.connect_ex((HOST, port)) == 0:
                continue
        with socket.socket() as probe:
            try:
                probe.bind((HOST, port))
                return port
            except OSError:
                continue
    raise SetupError(f"Ports {preferred} to {preferred + 19} are all in use. Close some programs and try again.")


def wait_until_ready(name: str, url: str, process: subprocess.Popen, seconds: int = 180) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if process.poll() is not None:
            raise SetupError(f"The {name} stopped while starting. The messages above say why.")
        try:
            with urllib.request.urlopen(url, timeout=3) as reply:
                if reply.status == 200:
                    return
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(1)
    raise SetupError(f"The {name} did not start in time. Close this window and try again.")


def saved_setting(name: str) -> str:
    match = re.search(rf"^{name}=(.*)$", ENV_FILE.read_text(encoding="utf-8"), re.MULTILINE)
    return match.group(1).strip().strip("\"'") if match else ""


def open_prudex(node: str) -> None:
    api_port, site_port = free_port(8000), free_port(3000)
    api_url, site_url = f"http://{HOST}:{api_port}", f"http://localhost:{site_port}"
    site_env = {**os.environ, "PRUDEX_API_URL": api_url}
    shared_secret = os.environ.get("PRUDEX_API_KEY") or saved_setting("PRUDEX_API_KEY")
    if shared_secret:
        site_env["PRUDEX_API_KEY"] = shared_secret
    say("Starting Prudex")
    processes: list[subprocess.Popen] = []
    try:
        # Both parts listen on this computer only, so nobody else on the network can use the key.
        processes.append(subprocess.Popen(
            [str(VENV_PYTHON), "-m", "uvicorn", "main:app", "--host", HOST, "--port", str(api_port),
             "--log-level", "warning"], cwd=BACKEND))
        processes.append(subprocess.Popen(
            [node, str(ROOT / "node_modules/next/dist/bin/next"), "start", "-H", "localhost", "-p", str(site_port)],
            cwd=ROOT, env=site_env))
        wait_until_ready("backend", f"{api_url}/health", processes[0])
        wait_until_ready("website", site_url, processes[1])
        say(f"Prudex is ready at {site_url}")
        print("Keep this window open while you use it. To stop Prudex, press Ctrl+C or close this window.", flush=True)
        if not os.environ.get("PRUDEX_NO_BROWSER"):
            webbrowser.open(site_url)
        while all(process.poll() is None for process in processes):
            time.sleep(1)
        raise SetupError("Part of Prudex stopped. The messages above say why. Start it again to carry on.")
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()


def main() -> int:
    if sys.version_info < MIN_PYTHON:
        print("Prudex needs Python 3.12 or newer. Install it from https://www.python.org/downloads/ and try again.")
        return 1
    print("Prudex setup. The first run downloads what it needs into this folder and can take 20 minutes or more.")
    try:
        node, npm = find_node()
        set_up_key()
        set_up_backend()
        set_up_frontend(node, npm)
        set_up_index()
        open_prudex(node)
    except SetupError as problem:
        print(f"\nPrudex could not start: {problem}")
        return 1
    except KeyboardInterrupt:
        print("\nPrudex has stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
