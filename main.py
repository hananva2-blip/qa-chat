"""The chat server. Run: uvicorn main:app --port 8010"""

import os
import re
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Annotated, Literal

import anthropic
from fastapi import FastAPI, HTTPException
from fastapi import Path as PathPart
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

import agents
import bot
import history

HERE = Path(__file__).parent
RESULTS = HERE / "results"

app = FastAPI(title="QA chat")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])

worker = ThreadPoolExecutor(max_workers=1)  # one agent at a time
jobs: dict[str, Future] = {}
offers: dict[str, tuple] = {}  # paid steps that wait for the user's click


Tool = Literal[
    "locators", "write_api_tests", "write_cases", "write_tests",
    "explore_site", "find_flaky", "pick_tests",
    "repair_locators", "report_bugs", "explain_failures",
]  # fmt: skip
DEMO_TOOLS = ("find_flaky", "pick_tests", "report_bugs")  # work on a project, or on a demo


class Message(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


class Run(BaseModel):
    tool: Tool
    # An address, a project, a story or an earlier scan, as the tool needs
    value: str = Field(default="", max_length=20_000)
    learn: bool = False  # only for pick_tests: run all the tests again


class Element(BaseModel):
    role: str
    label: str
    locator: str
    stable: bool
    others: list[str]
    image: str


class UnstableTest(BaseModel):
    name: str
    status: str  # flaky, or broken when it always fails
    cause: str
    proof: str
    fix: str
    fail_rate: float
    history: list[bool | None]  # one for each run, None = did not run
    errors: list[str]


class Check(BaseModel):
    title: str
    cases: list[str]
    code: str


class ApiCall(BaseModel):
    call: str  # POST /orders
    checks: list[Check]


class Skipped(BaseModel):
    call: str
    reason: str


class File(BaseModel):
    name: str
    code: str


class Fact(BaseModel):
    name: str
    value: str


class Card(BaseModel):
    title: str
    group: str = ""  # the heading above it
    label: str = ""
    good: bool | None = None  # the color of the label
    steps: list[str] = []
    facts: list[Fact] = []
    image: str = ""


class Note(BaseModel):
    title: str
    items: list[str]


class Reply(BaseModel):
    text: str
    tool: Tool | Literal[""] = ""  # which part of the page shows it
    elements: list[Element] = []
    tests: list[UnstableTest] = []
    calls: list[ApiCall] = []
    skipped: list[Skipped] = []
    cards: list[Card] = []
    notes: list[Note] = []
    files: list[File] = []
    code: str = ""
    job: str = ""  # still running: ask /jobs/{job}
    offer: str = ""  # a paid step: runs only after /confirm/{offer}


def start(text, step, *args) -> Reply:
    job = uuid.uuid4().hex
    jobs[job] = worker.submit(step, *args)
    return Reply(text=text, job=job)


def offer(text, step, *args) -> Reply:
    key = uuid.uuid4().hex
    offers[key] = (step, *args)
    return Reply(text=text, offer=key)


def new_folder() -> Path:
    folder = RESULTS / uuid.uuid4().hex[:8]
    folder.mkdir(parents=True)
    return folder


def keep(folder, title, tool, reply) -> Reply:
    reply.tool = tool
    history.save(folder, title, reply.model_dump())
    return reply


def find_locators(url) -> Reply:
    out = new_folder()
    summary, elements, code = agents.find_locators(url, out)
    if not elements:
        return Reply(text="No buttons, links or fields were found. The page may need a login.")
    return keep(out, url, "locators", Reply(text=summary, elements=elements, code=code))


def run_demo_tests() -> Reply:
    out = new_folder()
    failed = agents.run_demo_tests(out)
    if not failed:
        return Reply(text="All tests passed.")
    count = min(len(failed), agents.MAX_FAILURES)
    text = f"Failed tests: {len(failed)}\n" + "\n".join(failed)
    text += f"\n\nExplain the first {count}? This costs about ${count * 0.04:.2f}."
    return offer(text, explain_failures, out)


def explain_failures(out) -> Reply:
    reply = Reply(text="Here is what the agent found:", code=agents.explain_failures(out))
    return keep(out, "Why the demo tests failed", "explain_failures", reply)


def write_tests(story) -> Reply:
    out = new_folder()
    report, code = agents.write_tests(story, out)
    text = "The agent is done. The report comes first, then the tests:"
    return keep(
        out, f"Tests for {story}", "write_tests", Reply(text=text, code=f"{report}\n{code}")
    )


def find_flaky(project) -> Reply:
    out = new_folder()
    summary, tests = agents.find_flaky(project, out)
    reply = Reply(text=summary, tests=tests)
    return keep(out, f"Flaky tests in {name_of(project)}", "find_flaky", reply)


def write_api_tests(url) -> Reply:
    out = new_folder()
    summary, api, files = agents.write_api_tests(url, out)
    title = f"API tests for {url or 'the demo shop'}"
    reply = Reply(text=summary, files=files, **api)
    return keep(out, title, "write_api_tests", reply)


def repair_locators(key) -> Reply:
    saved = sorted((RESULTS / key).glob("1_*.json")) if key else []
    title = history.read(RESULTS / key)["title"] if key else "a demo page"
    out = new_folder()
    summary, cards = agents.repair_locators(saved, out)
    reply = Reply(text=summary, cards=cards)
    return keep(out, f"Repair of {title}", "repair_locators", reply)


def explore_site(url) -> Reply:
    out = new_folder()
    summary, cards = agents.explore_site(url, out)
    return keep(out, url or "The demo site", "explore_site", Reply(text=summary, cards=cards))


def pick_tests(project, learn) -> Reply:
    out = new_folder()
    summary, cards, code = agents.pick_tests(project, learn, RESULTS / "maps", out)
    reply = Reply(text=summary, cards=cards, code=code)
    return keep(out, f"What to run in {name_of(project)}", "pick_tests", reply)


def report_bugs(project) -> Reply:
    out = new_folder()
    summary, cards, files = agents.report_bugs(project, out)
    reply = Reply(text=summary, cards=cards, files=files)
    return keep(out, f"Bugs in {name_of(project)}", "report_bugs", reply)


def write_cases(story) -> Reply:
    out = new_folder()
    summary, cards, notes, files = agents.write_cases(story, out)
    reply = Reply(text=summary, cards=cards, notes=notes, files=files)
    return keep(out, story.strip().splitlines()[0][:80], "write_cases", reply)


def name_of(project) -> str:
    return project.name if project else "the demo"


@app.get("/")
def page():
    return FileResponse(HERE / "page.html")


@app.get("/hello")
def hello() -> Reply:
    return Reply(text=bot.HELP)


@app.post("/chat")
def chat(body: Message) -> Reply:
    try:
        request = bot.understand(body.message)
    except anthropic.AnthropicError as error:
        raise HTTPException(503, "The model is not available right now") from error

    if request.action == "help":
        return Reply(text=request.answer or bot.HELP)
    return run(request.action, request.url, agents.project_in(body.message), request.story)


@app.post("/run")
def run_tool(body: Run) -> Reply:
    """The same tools without a message: the page says exactly what to run."""
    value, url = body.value.strip(), bot.address(body.value)
    if body.tool in DEMO_TOOLS and value and value not in agents.projects():
        raise HTTPException(404, f"No project with tests in the folder {value[:100]}")
    if body.tool in ("write_api_tests", "explore_site") and value and not url:
        raise HTTPException(422, "Type a full address, such as http://localhost:8000")
    if body.tool == "repair_locators" and value and not is_scan(value):
        raise HTTPException(404, "This scan no longer exists")
    if body.tool == "write_cases" and not value:
        raise HTTPException(422, "Paste a user story first")
    return run(body.tool, url, agents.project_in(value), value, body.learn)


def is_scan(key: str) -> bool:
    answer = history.read(RESULTS / key) if re.fullmatch("[0-9a-f]{8}", key) else None
    return bool(answer) and answer["reply"]["tool"] == "locators"


def run(tool: str, url: str, project: Path | None, value: str, learn: bool = False) -> Reply:
    """Starts a free tool, or offers a paid one."""
    reply = Reply(text=bot.HELP)
    where = name_of(project)
    if tool == "locators":
        if not re.match("https?://", url):
            raise HTTPException(422, "Type a website address, such as example.com")
        reply = start(f"Scanning {url}", find_locators, url)
    elif tool == "find_flaky":
        text = f"Running the tests in {where} {agents.FLAKY_RUNS} times"
        reply = start(text, find_flaky, project)
    elif tool == "write_api_tests" and re.match("https?://|$", url):
        reply = start(f"Writing API tests for {url or 'the demo shop'}", write_api_tests, url)
    elif tool == "explore_site" and re.match("https?://|$", url):
        reply = start(f"Exploring {url or 'the demo site'}", explore_site, url)
    elif tool == "repair_locators":
        reply = start("Checking the saved locators", repair_locators, value)
    elif tool == "pick_tests":
        reply = start(f"Checking {where}", pick_tests, project, learn)
    elif tool == "report_bugs":
        reply = start(f"Running the tests in {where}", report_bugs, project)
    elif tool == "explain_failures":
        reply = start("Running the demo tests", run_demo_tests)
    elif tool == "write_cases":
        text = f"Write test cases for this story? This costs about ${agents.CASES_COST:.2f}."
        reply = Reply(text="Paste the user story in the field, and click the button.")
        reply = offer(text, write_cases, value) if value else reply
    elif tool == "write_tests" and value in bot.STORIES:
        text = f"Write tests for {value}? This costs up to about ${agents.MAX_WRITER_COST}."
        reply = offer(text, write_tests, value)
    return reply.model_copy(update={"tool": tool})


@app.get("/projects")
def get_projects() -> list[str]:
    return agents.projects()


@app.post("/confirm/{key}")
def confirm(key: str) -> Reply:
    if key not in offers:
        raise HTTPException(404, "This offer has expired")
    if not os.getenv("ANTHROPIC_API_KEY"):
        return Reply(text="The server has no API key, so nothing ran. See the README to add one.")
    return start("Working on it. This can take a few minutes", *offers.pop(key))


@app.get("/jobs/{job}")
def get_job(job: str) -> Reply:
    if job not in jobs:
        raise HTTPException(404, "No such job")
    if not jobs[job].done():
        return Reply(text="", job=job)
    try:
        return jobs[job].result()
    except agents.AgentError as error:
        return Reply(text=f"Something went wrong: {error}")


Id = Annotated[str, PathPart(pattern="^[0-9a-f]{8}$")]


@app.get("/history")
def get_history() -> list[dict]:
    return history.list_answers(RESULTS)


@app.get("/history/{key}")
def get_answer(key: Id) -> Reply:
    answer = history.read(RESULTS / key)
    if not answer:
        raise HTTPException(404, "This result no longer exists")
    return Reply(**answer["reply"])


@app.delete("/history/{key}")
def delete_answer(key: Id) -> None:
    if not history.read(RESULTS / key):
        raise HTTPException(404, "This result no longer exists")
    history.delete(RESULTS / key)
