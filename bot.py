"""Understands what the user wants: which tool to run, and on what.

CHAT_MODE=fake (default) matches keywords and is free. CHAT_MODE=real asks Claude (paid).
"""

import os
import re
from typing import Literal

import anthropic
from pydantic import BaseModel

MODEL = "claude-opus-5-6"
HELP = """I can help with ten things:
1. Find locators: type a website address, for example saucedemo.com
2. Write API tests from OpenAPI (Swagger) documentation: type the address of openapi.json
3. Write test cases from a user story: paste the story under "Write test cases"
4. Write UI tests for the demo store: "Write tests for the cart" (or login, or checkout)
5. Explore a site: "Find broken links in example.com"
6. Find flaky tests: "Find flaky tests in <project folder>"
7. Pick tests after a code change: "What should I run in <project folder>?"
8. Repair locators: "Repair the locators"
9. Write bug reports: "Write bug reports for <project folder>"
10. Explain failed tests: "Why did the tests fail?"
Without a project folder, a small demo runs."""

URL = re.compile(
    r"https?://[^\s\"'<>]+|(?<![a-z0-9@.])(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,}\b(?:/[^\s\"'<>]*)?",
    re.I,
)
CASES = ("test case", "user story", "מקרי בדיקה", "מקרה בדיקה")
EXPLORE = ("explore", "broken", "problem", "error", "שבור", "תקלות", "בעיות")
REPAIR = ("repair", "heal", "fix", "תקן")
BUGS = ("bug", "באג")
PICK = ("should i run", "what to run", "which tests", "pick", "להריץ")
FLAKY = ("flaky", "פלייקי", "לא יציב", "לפעמים")
API = re.compile(r"\b(api|openapi|swagger)\b|סוואגר", re.I | re.A)
FAILED = ("נכשל", "נפל", "fail")
WRITE = ("תכתוב", "כתוב", "לכתוב", "write")
STORIES = {
    "cart": ("סל", "עגלה", "cart"),
    "login": ("התחברות", "לוגין", "login", "log in"),
    "checkout": ("תשלום", "קופה", "checkout"),
}

SYSTEM = f"""You are the chat in front of ten QA tools. Choose what the user wants:
- locators: find locators on a web page. Put the address in `url`.
- write_api_tests: write tests from OpenAPI (Swagger) documentation. Put its address in `url`,
  or leave it empty for the demo API.
- write_cases: write test cases from a user story.
- write_tests: write Playwright tests for the demo shop. Put cart, login or checkout in `story`.
- explore_site: look for broken links and errors in a site. Put the address in `url`, or leave it
  empty for the demo site.
- find_flaky: find tests that sometimes pass and sometimes fail.
- pick_tests: which tests to run after a code change.
- repair_locators: repair locators that broke because the page changed.
- report_bugs: run the tests of a project and write a bug report for every failed one.
- explain_failures: run the demo tests and explain why they failed.
- help: anything else, or when the address or story is missing. Reply shortly in `answer`,
  in the user's language.
What the chat can do:
{HELP}"""


class Request(BaseModel):
    action: Literal[
        "locators", "write_api_tests", "write_cases", "write_tests",
        "explore_site", "find_flaky", "pick_tests",
        "repair_locators", "report_bugs", "explain_failures", "help",
    ]  # fmt: skip
    url: str = ""
    story: Literal["cart", "login", "checkout", ""] = ""
    answer: str = ""


def understand(message: str) -> Request:
    if os.getenv("CHAT_MODE") == "real":
        return ask_ai(message, anthropic.Anthropic())
    return match_words(message)


def address(text: str) -> str:
    """The first website address in the text, or an empty string."""
    found = URL.search(text)
    if not found:
        return ""
    url = found.group().rstrip(".,?!")
    return url if "://" in url else f"https://{url}"


def match_words(message: str) -> Request:
    text = message.lower()
    url = address(message)
    if url.endswith(".json") or API.search(URL.sub("", message)):
        return Request(action="write_api_tests", url=url)
    if url:
        words = URL.sub("", text)
        explore = any(word in words for word in EXPLORE)
        return Request(action="explore_site" if explore else "locators", url=url)
    for action, words in (
        ("write_cases", CASES),
        ("find_flaky", FLAKY),
        ("repair_locators", REPAIR),
        ("report_bugs", BUGS),
        ("pick_tests", PICK),
        ("explain_failures", FAILED),
        ("explore_site", EXPLORE),
    ):
        if any(word in text for word in words):
            return Request(action=action)
    if any(word in text for word in WRITE):
        for story, words in STORIES.items():
            if any(word in text for word in words):
                return Request(action="write_tests", story=story)
    return Request(action="help", answer=HELP)


def ask_ai(message: str, client) -> Request:
    response = client.beta.messages.parse(
        model=MODEL,
        max_tokens=4000,
        system=SYSTEM,
        messages=[{"role": "user", "content": message}],
        output_format=Request,
        output_config={"effort": "low"},
        fallbacks="default",  # another model answers if this one declines
        betas=["server-side-fallback-2026-07-01"],
    )
    if response.stop_reason != "end_turn" or not response.parsed_output:
        return Request(action="help", answer=HELP)
    return response.parsed_output
