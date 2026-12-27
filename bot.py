"""Understands what the user wants: which tool to run, and on what.

CHAT_MODE=fake (default) matches keywords and is free. CHAT_MODE=real asks Claude (paid).
"""

import os
import re
from typing import Literal

import anthropic
from pydantic import BaseModel

MODEL = "claude-opus-5-6"
HELP = """I can help with five things:
1. Find locators: type a website address, for example saucedemo.com
2. Explain failed tests: "Why did the tests fail?"
3. Write tests for the demo store: "Write tests for the cart" (or login, or checkout)
4. Find flaky tests: "Find flaky tests", or "Find flaky tests in <project folder>"
5. Write API tests from OpenAPI (Swagger) documentation: type the address of openapi.json"""

URL = re.compile(
    r"https?://[^\s\"'<>]+|(?<![a-z0-9@.])(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,}\b(?:/[^\s\"'<>]*)?",
    re.I,
)
FLAKY = ("flaky", "פלייקי", "לא יציב", "לפעמים")
API = re.compile(r"\b(api|openapi|swagger)\b|סוואגר", re.I | re.A)
FAILED = ("נכשל", "נפל", "fail")
WRITE = ("תכתוב", "כתוב", "לכתוב", "write")
STORIES = {
    "cart": ("סל", "עגלה", "cart"),
    "login": ("התחברות", "לוגין", "login", "log in"),
    "checkout": ("תשלום", "קופה", "checkout"),
}

SYSTEM = f"""You are the chat in front of five QA tools. Choose what the user wants:
- locators: find locators on a web page. Put the address in `url`.
- explain_failures: run the demo tests and explain why they failed.
- write_tests: write Playwright tests for the demo shop. Put cart, login or checkout in `story`.
- find_flaky: find tests that sometimes pass and sometimes fail.
- write_api_tests: write tests from OpenAPI (Swagger) documentation. Put its address in `url`,
  or leave it empty for the demo API.
- help: anything else, or when the address or story is missing. Reply shortly in `answer`,
  in the user's language.
What the chat can do:
{HELP}"""


class Request(BaseModel):
    action: Literal[
        "locators", "explain_failures", "write_tests", "find_flaky", "write_api_tests", "help"
    ]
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
        return Request(action="locators", url=url)
    if any(word in text for word in FLAKY):
        return Request(action="find_flaky")
    if any(word in text for word in FAILED):
        return Request(action="explain_failures")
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
