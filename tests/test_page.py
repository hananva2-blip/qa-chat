"""The page itself, in a real browser. The agents are fakes."""

import os
import socket
import threading
import time

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

import agents
import main

LOGIN = {
    "role": "button",
    "label": "Login",
    "locator": 'locator("[data-test=\\"login\\"]")',
    "stable": True,
    "others": ['get_by_role("button", name="Login", exact=True)', 'locator("#login")'],
    "image": "",
}
EVIL = {
    "role": "link",
    "label": "<img src=x onerror=\"document.title='hacked'\">",
    "locator": 'get_by_role("link").nth(3)',
    "stable": False,
    "others": [],
    "image": "",
}


@pytest.fixture(scope="module")
def address():
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(main.app, port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=os.getenv("BROWSER_CHANNEL"))
        yield browser
        browser.close()


@pytest.fixture
def page(browser, address, monkeypatch, tmp_path):
    monkeypatch.setattr(main, "RESULTS", tmp_path)
    monkeypatch.setenv("CHAT_MODE", "fake")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(
        agents, "find_locators", lambda url, out: ("2 locators", [LOGIN, EVIL], "class LoginPage:")
    )
    context = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
    page = context.new_page()
    page.set_default_timeout(10_000)
    errors = []
    page.on("pageerror", errors.append)
    page.goto(address)
    yield page
    context.close()
    assert errors == []


def send(page, message):
    page.get_by_role("textbox", name="Message").fill(message)
    page.get_by_role("button", name="Send").click()


def test_best_locator_first_and_the_rest_on_click(page):
    send(page, "example.com")
    item = page.locator(".item").first
    expect(item.locator(".best code")).to_have_text("page." + LOGIN["locator"])
    expect(item.locator(".badge")).to_have_text("Most stable")
    expect(item.locator(".others")).to_be_hidden()

    item.get_by_role("button", name="2 more").click()
    expect(item.locator(".others code")).to_have_text(["page." + code for code in LOGIN["others"]])
    expect(item.locator(".others .number")).to_have_text(["2", "3"])
    expect(item.locator(".others .kind")).to_have_text(["Role + name", "id"])
    item.get_by_role("button", name="Hide").click()
    expect(item.locator(".others")).to_be_hidden()


def test_click_on_a_picture_enlarges_it(page, monkeypatch):
    picture = "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg'/>"
    found = [LOGIN | {"image": picture}]
    monkeypatch.setattr(agents, "find_locators", lambda url, out: ("", found, "class X:"))
    send(page, "example.com")
    page.get_by_role("button", name="Enlarge picture").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("Login")
    dialog.get_by_role("button", name="Close").click()
    expect(dialog).to_be_hidden()


def test_history(page):
    past = page.get_by_role("list", name="History")
    expect(past).to_have_text("Finished results are saved here.")
    send(page, "example.com")
    expect(past.locator("bdi")).to_have_text(["example.com"])
    page.reload()
    expect(page.locator(".item")).to_have_count(0)

    past.locator(".open").click()
    expect(page.locator(".item")).to_have_count(2)
    past.get_by_role("button", name="Delete").click()
    past.get_by_role("button", name="Sure?").click()
    expect(past).to_have_text("Finished results are saved here.")


def test_history_on_a_phone(page):
    page.set_viewport_size({"width": 375, "height": 800})
    past = page.get_by_role("list", name="History")
    expect(past).to_be_hidden()
    page.get_by_role("button", name="History").click()
    expect(past).to_be_visible()


def test_first_screen_example(page):
    page.get_by_role("button", name="Try saucedemo.com").click()
    expect(page.locator(".item")).to_have_count(2)
    expect(page.locator("#welcome")).to_have_count(0)


def test_groups_by_type(page):
    send(page, "example.com")
    expect(page.locator(".group > summary")).to_have_text(["Buttons 1", "Links 1"])


def test_every_type_has_a_group(page):
    """An element of a type without a group would disappear. The list is from locator-agent."""
    roles = "button link textbox searchbox combobox listbox option checkbox radio switch slider"
    roles += " spinbutton tab menuitem heading"
    grouped = page.evaluate("GROUPS.flatMap(([title, roles]) => roles)")
    assert sorted(grouped) == sorted(roles.split())


def test_unstable_locator_is_marked(page):
    send(page, "example.com")
    item = page.locator(".item").nth(1)
    expect(item.locator(".badge")).to_have_text("Unstable")
    expect(item.locator(".picture")).to_have_text("Not visible")
    expect(item).to_contain_text("No others")


def test_text_from_the_site_cannot_run_code(page):
    send(page, "example.com")
    expect(page.locator(".name").nth(1)).to_have_text(EVIL["label"])
    expect(page).to_have_title("QA chat")


def test_search_and_only_stable(page):
    send(page, "example.com")
    search = page.get_by_role("searchbox", name="Search by name")
    search.fill("LOGIN")
    expect(page.locator(".item:visible .name")).to_have_text(["Login"])
    search.fill("nothing like this")
    expect(page.get_by_text("No matching elements")).to_be_visible()
    search.fill("")
    expect(page.locator(".item:visible")).to_have_count(2)
    page.get_by_label("Stable only").check()
    expect(page.locator(".item:visible .name")).to_have_text(["Login"])


def test_copy(page):
    send(page, "example.com")
    page.locator(".item").first.get_by_role("button", name="Copy").first.click()
    expect(page.get_by_role("button", name="Copied")).to_be_visible()
    assert page.evaluate("navigator.clipboard.readText()") == "page." + LOGIN["locator"]


def test_seconds_are_counted_while_waiting(page, monkeypatch):
    def slow(url, out):
        time.sleep(2.5)
        return "done", [LOGIN], "class LoginPage:"

    monkeypatch.setattr(agents, "find_locators", slow)
    send(page, "example.com")
    expect(page.get_by_text("2 seconds")).to_be_visible()
    expect(page.locator(".item")).to_have_count(1)


def test_no_elements(page, monkeypatch):
    monkeypatch.setattr(agents, "find_locators", lambda url, out: ("0 locators", [], "class X:"))
    send(page, "example.com")
    expect(page.get_by_text("No buttons, links or fields")).to_be_visible()


def test_agent_error(page, monkeypatch):
    def broken(url, out):
        raise agents.AgentError("ERR_NAME_NOT_RESOLVED")

    monkeypatch.setattr(agents, "find_locators", broken)
    send(page, "example.com")
    expect(page.get_by_text("ERR_NAME_NOT_RESOLVED")).to_be_visible()


def test_paid_button_without_a_key(page):
    send(page, "תכתוב טסטים לסל")
    button = page.get_by_role("button", name="Yes, run it (paid)")
    button.click()
    expect(button).to_be_disabled()
    expect(page.get_by_text("has no API key")).to_be_visible()


def test_small_screen_does_not_scroll_sideways(page):
    page.set_viewport_size({"width": 360, "height": 740})
    send(page, "example.com")
    page.get_by_role("button", name="2 more").click()
    assert page.evaluate("chat.scrollWidth <= chat.clientWidth")


def test_flaky_tests_are_shown_with_their_cause(page, monkeypatch):
    test = {
        "name": "test_<b>cart</b>",
        "status": "flaky",
        "cause": "order",
        "proof": "It fails after test_login.",
        "fix": "Clean the cart.",
        "fail_rate": 0.25,
        "history": [True, True, False, None, True],
        "errors": ["AssertionError"],
    }
    broken = test | {"status": "broken", "cause": "", "proof": "", "fix": "", "errors": []}
    monkeypatch.setattr(agents, "find_flaky", lambda project, out: ("1 of 9", [test, broken]))
    page.get_by_role("button", name="Check the demo project").click()
    first, second = page.locator(".test").nth(0), page.locator(".test").nth(1)
    expect(first).to_contain_text("Depends on another test")
    expect(first).to_contain_text("test_<b>cart</b>")
    expect(first).to_contain_text("Failed 25% of the runs")
    expect(first.locator(".runs .fail")).to_have_count(1)
    expect(second).to_contain_text("Fails every time, so not flaky")


def test_api_test_files_can_be_opened_and_copied(page, monkeypatch):
    files = [{"name": "test_a.py", "code": "a = 1"}, {"name": "test_b.py", "code": "b = 2"}]
    monkeypatch.setattr(agents, "write_api_tests", lambda url, out: ("Wrote 2 tests", files))
    page.get_by_role("button", name="Try the demo API").click()
    expect(page.get_by_text("a = 1")).to_be_visible()
    expect(page.get_by_text("b = 2")).to_be_hidden()
    page.get_by_text("test_b.py").click()
    page.locator(".file").nth(1).get_by_role("button", name="Copy").click()
    assert page.evaluate("navigator.clipboard.readText()") == "b = 2"
