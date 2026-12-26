"""Runs the three agents. Each one is its own project with its own Python environment."""

import base64
import json
import os
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

PROJECTS = Path(os.getenv("AGENTS_DIR", Path(__file__).parent.parent)).resolve()
LOCATOR = PROJECTS / "locator-agent"
FAILURE = PROJECTS / "test-failure-agent"
WRITER = PROJECTS / "test-writer-agent"
DEMO_TESTS = FAILURE / "evals" / "shop"  # a small shop with tests that fail on purpose
MAX_FAILURES = 3
MAX_ELEMENTS = 150  # news sites can have almost 1,000
MAX_WRITER_COST = 1.5  # dollars


class AgentError(Exception):
    """The message is shown to the user."""


def run(command, folder, timeout=180, paid=False, ok=(0,)):
    env = {"BROWSER_CHANNEL": "chrome", **os.environ}
    if not paid:
        env.pop("ANTHROPIC_API_KEY", None)  # a free step cannot spend money
    try:
        done = subprocess.run(
            [str(part) for part in command],
            cwd=folder, env=env, capture_output=True, text=True, timeout=timeout,
        )  # fmt: skip
    except subprocess.TimeoutExpired as error:
        raise AgentError(f"stopped after {timeout} seconds") from error
    except FileNotFoundError as error:
        raise AgentError(f"not found: {error.filename}") from error
    if done.returncode not in ok:
        lines = (done.stderr or done.stdout).strip().splitlines()
        errors = [line for line in lines if "Error: " in line] or lines
        raise AgentError(errors[-1] if errors else f"exit code {done.returncode}")
    return done.stdout


def python(project):
    return project / ".venv" / "bin" / "python"


def find_locators(url, out):
    """Returns a short summary, the elements and the Page Object."""
    command = [python(LOCATOR), "main.py", "find", url, "--out", out, "--images"]
    command += ["--limit", MAX_ELEMENTS]
    run(command, LOCATOR, timeout=300)
    code = next(out.glob("*.py")).read_text(encoding="utf-8")
    page = json.loads(next(out.glob("*.json")).read_text(encoding="utf-8"))
    for number, element in enumerate(page["elements"], start=1):
        element["image"] = read_image(out / "images" / "1" / f"{number}.png")
    elements = page["elements"]
    stable = sum(element["stable"] for element in elements)
    summary = f"Found {len(elements)} elements, {stable} with a stable locator."
    if len(elements) == MAX_ELEMENTS and page["total"] > MAX_ELEMENTS:
        summary += (
            f" This is a big page with {page['total']} elements, so only the first ones are shown."
        )
    return summary, elements, code


def read_image(file):
    if not file.exists():
        return ""  # the element can't be seen on the page
    return "data:image/png;base64," + base64.b64encode(file.read_bytes()).decode()


def run_demo_tests(out):
    """Returns the names of the failed tests. Free."""
    results = out / "results.xml"
    command = [python(FAILURE), "-m", "pytest", "-q", f"--junitxml={results}"]
    run(command, DEMO_TESTS, ok=(0, 1))  # 1 = some tests failed
    return [
        case.get("name")
        for case in ET.parse(results).iter("testcase")
        if case.find("failure") is not None or case.find("error") is not None
    ]


def explain_failures(out):
    """Paid. Returns the report."""
    report = out / "triage.md"
    command = [python(FAILURE), "agent.py", out / "results.xml", "--root", DEMO_TESTS]
    command += ["--out", report, "--max-failures", MAX_FAILURES]
    run(command, FAILURE, timeout=900, paid=True, ok=(0, 1))  # 1 = the report explains the problem
    return read_report(report)


def write_tests(story, out):
    """Paid. Needs Docker. Returns the report and the test code."""
    run(["docker", "compose", "up", "-d", "--wait", "shop", "browser"], WRITER, timeout=600)
    try:
        command = [python(WRITER), "agent.py", f"stories/{story}.md", "--out", out]
        command += ["--max-cost", MAX_WRITER_COST]
        run(command, WRITER, timeout=1800, paid=True, ok=(0, 1))
    finally:
        run(["docker", "compose", "stop", "shop", "browser"], WRITER)
    files = sorted((out / story).glob("*.py"))
    code = "\n\n".join(f"# {file.name}\n{file.read_text(encoding='utf-8')}" for file in files)
    return read_report(out / "report.md"), code


def read_report(file):
    if not file.exists():
        raise AgentError("The agent stopped before writing a report")
    return file.read_text(encoding="utf-8")
