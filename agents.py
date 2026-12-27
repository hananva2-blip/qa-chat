"""Runs the tools. Each one is its own project with its own Python environment."""

import base64
import json
import os
import re
import shlex
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

PROJECTS = Path(os.getenv("AGENTS_DIR", Path(__file__).parent.parent)).resolve()
LOCATOR = PROJECTS / "locator-agent"
FAILURE = PROJECTS / "test-failure-agent"
WRITER = PROJECTS / "test-writer-agent"
FLAKY = PROJECTS / "flaky-test-finder"
API = PROJECTS / "api-test-generator"
PICKER = PROJECTS / "test-picker"
EXPLORER = PROJECTS / "site-explorer"
BUGS = PROJECTS / "bug-reporter"
CASES = PROJECTS / "test-case-writer"
DEMO_TESTS = FAILURE / "evals" / "shop"  # a small shop with tests that fail on purpose
MAX_FAILURES = 3
MAX_ELEMENTS = 150  # news sites can have almost 1,000
MAX_WRITER_COST = 1.5  # dollars
CASES_COST = 0.1  # dollars, a guess: a story of one page and about 15 test cases
FLAKY_RUNS = 20
MAX_PAGES = 10  # of a site that is explored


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


def projects():
    """The projects that have tests, next to this one."""
    return sorted(folder.parent.name for folder in PROJECTS.glob("[!.]*/tests"))


def project_in(message):
    """The project that the message names, or None for the demo."""
    words = re.findall(r"[\w-]+", message)
    named = [name for name in projects() if name in words]
    return PROJECTS / named[0] if named else None


def find_flaky(project, out):
    """Runs the project's tests many times. Returns a short summary and the unstable tests."""
    project = project or FLAKY / "demo"
    results = out / "results.json"
    command = [python(FLAKY), "main.py", project, "--runs", FLAKY_RUNS]
    command += ["--report", out / "report.html", "--json", results]
    run(command, FLAKY, timeout=1800, ok=(0, 1))  # 1 = something is flaky
    if not results.exists():
        raise AgentError("The flaky test finder stopped before it had results")
    tests = json.loads(results.read_text(encoding="utf-8"))
    flaky = [test for test in tests if test["status"] == "flaky"]
    broken = [test for test in tests if test["status"] == "broken"]
    summary = f"{len(flaky)} of {len(tests)} tests in {project.name} are flaky."
    if broken:
        summary += f" {len(broken)} more fail every time, so they are broken and not flaky."
    if not flaky:
        summary += f" {FLAKY_RUNS} runs can still miss a test that fails rarely."
    return summary, sorted(flaky, key=lambda test: -test["fail_rate"]) + broken


def write_api_tests(url, out):
    """Returns a short summary, the API calls with their checks, and the test files."""
    tests, described = out / "tests", out / "described.json"
    source = url or API / "demo" / "openapi.json"
    run([python(API), "main.py", source, "--out", tests, "--json", described], API)
    api = json.loads(described.read_text(encoding="utf-8"))
    files = [
        {"name": file.name, "code": file.read_text(encoding="utf-8")}
        for file in [*sorted(tests.glob("test_*.py")), tests / "conftest.py", tests / "helpers.py"]
    ]
    # A check with several cases is several tests
    checks = [check for call in api["calls"] for check in call["checks"]]
    count = sum(len(check["cases"]) or 1 for check in checks)
    summary = f"Wrote {count} tests for {len(api['calls'])} API calls."
    return summary, api, files


def card(title, group="", label="", good=None, steps=(), image="", **facts):
    """One line of a result. The page shows the cards of all the tools in the same way."""
    facts = [
        {"name": name.replace("_", " ").capitalize(), "value": value}
        for name, value in facts.items()
        if value
    ]
    return {
        "title": title, "group": group, "label": label, "good": good,
        "steps": list(steps), "facts": facts, "image": image,
    }  # fmt: skip


def repair_locators(saved, out):
    """Checks the locators of an earlier scan, or of a demo page that changed."""
    results = out / "repair.json"
    run([python(LOCATOR), "main.py", "repair", *saved, "--json", results], LOCATOR, timeout=300)
    results = json.loads(results.read_text(encoding="utf-8"))
    cards = []
    for status, group in (("repaired", "Repaired"), ("not found", "Not found")):
        for result in results:
            old, new = result["old"], result["new"]
            if result["status"] == status:
                name = old["label"] or old["role"]
                how = "found by its " + result["found_by"] if new else "the element is gone"
                now = f"page.{new['locator']}" if new else ""
                was = f"page.{old['locator']}"
                cards.append(card(name, group, how, bool(new), before=was, now=now))
    good = sum(result["status"] == "works" for result in results)
    fixed = sum(result["status"] == "repaired" for result in results)
    summary = f"{good} of {len(results)} locators still work."
    if cards:
        summary += f" {fixed} of the {len(cards)} broken ones were repaired."
    return summary, cards


def explore_site(url, out):
    """Returns a short summary and the problems."""
    results = out / "report.json"
    command = [python(EXPLORER), "main.py", *([url] if url else [])]
    command += ["--pages", MAX_PAGES, "--json", results]
    run(command, EXPLORER, timeout=600, ok=(0, 1, 2))  # 2 = the site did not open
    if not results.exists():
        raise AgentError("The explorer stopped before it had results")
    report = json.loads(results.read_text(encoding="utf-8"))
    cards = [
        card(
            problem["text"], problem["kind"].capitalize(), steps=problem["steps"],
            also_on=", ".join(problem["pages"][1:]),
        )
        for problem in sorted(report["problems"], key=lambda problem: problem["kind"])
    ]  # fmt: skip
    summary = f"{count(cards, 'problem')} in {count(report['pages'], 'page')}."
    summary += f" {report['clicks']} clicks, {report['links']} links checked."
    return summary, cards


def count(things, name):
    return f"{len(things)} {name}" if len(things) == 1 else f"{len(things)} {name}s"


def pick_tests(project, learn, maps, out):
    """The first time it runs all the tests to learn them. After that it only compares the code."""
    results, saved = out / "picks.json", maps / f"{project.name}.json" if project else None
    command = [python(PICKER), "main.py"]
    if project and (learn or not saved.exists()):
        maps.mkdir(parents=True, exist_ok=True)
        done = run([*command, "learn", project, "--map", saved], PICKER, timeout=900)
        text = f"{done.strip()} in {project.name}. Change the code, and click the button again."
        return text, [], ""
    where = ["pick", project, "--map", saved] if project else ["demo"]
    run([*command, *where, "--json", results], PICKER, timeout=300)
    picked = json.loads(results.read_text(encoding="utf-8"))
    tests, total = picked["tests"], picked["total"]
    if not picked["changes"]:
        return "Nothing changed, so there is nothing to run.", [], ""
    cards = [card(change, "What changed") for change in picked["changes"]]
    cards += [card(test["name"], "What to run", why=test["reason"]) for test in tests]
    names = [] if len(tests) >= total else [test["name"] for test in tests]
    code = shlex.join(["pytest", *names]) if tests else ""
    return f"Run {len(tests)} of {total} tests.", cards, code


def report_bugs(project, out):
    """Runs the tests once. Returns a short summary, the bugs and their reports."""
    folder, results = out / "reports", out / "bugs.json"
    command = [python(BUGS), "main.py", *([project] if project else [])]
    run([*command, "--out", folder, "--json", results], BUGS, timeout=900, ok=(0, 1))
    bugs = json.loads(results.read_text(encoding="utf-8"))
    cards = [
        card(
            bug["title"], steps=bug["steps"],
            image=read_image(Path(bug["screenshot"])) if bug["screenshot"] else "",
            expected=bug["expected"], actual=bug["actual"], look_first=bug["cause"],
            errors="\n".join(bug["errors"] + bug["requests"]), test=bug["test"],
        )
        for bug in bugs
    ]  # fmt: skip
    files = [
        {"name": f"{file.parent.name}.md", "code": file.read_text(encoding="utf-8")}
        for file in sorted(folder.glob("*/report.md"))
    ]
    where = project.name if project else "the demo shop"
    return f"{count(bugs, 'failed test')} in {where}.", cards, files


def write_cases(story, out):
    """Paid. Returns a short summary, the test cases, notes about them and the files."""
    source, results = out / "story.txt", out / "cases.json"
    source.write_text(story, encoding="utf-8")
    command = [python(CASES), "main.py", source, "--out", out, "--json", results]
    run(command, CASES, timeout=600, paid=True, ok=(0, 1))  # 1 = something needs a look
    plan = json.loads(results.read_text(encoding="utf-8"))
    cards = [
        card(
            f"TC{number}: {case['title']}", "Test cases", f"{case['kind']}, {case['priority']}",
            steps=case["steps"], before=case["before"], expected=case["expected"],
            checks="\n".join(
                rule for n, rule in enumerate(plan["criteria"], start=1) if n in case["criteria"]
            ),
        )
        for number, case in enumerate(plan["cases"], start=1)
    ]  # fmt: skip
    notes = [
        {"title": "Check these", "items": plan["problems"]},
        {"title": "Questions about the story", "items": plan["questions"]},
    ]
    files = [
        {"name": name, "code": (out / name).read_text(encoding="utf-8-sig")}
        for name in ("cases.md", "cases.csv")
    ]
    summary = f"{count(cards, 'test case')}, about ${plan['cost']:.2f}."
    return summary, cards, [note for note in notes if note["items"]], files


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
