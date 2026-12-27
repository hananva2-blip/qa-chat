import json
import time

import pytest
from fastapi.testclient import TestClient

import agents
import main

BUTTON = {
    "role": "button",
    "label": "Login",
    "locator": "x",
    "stable": True,
    "others": ["y"],
    "image": "",
}


@pytest.fixture
def api(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "RESULTS", tmp_path)
    monkeypatch.setenv("CHAT_MODE", "fake")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-key")
    return TestClient(main.app)


def say(api, message):
    return finish(api, api.post("/chat", json={"message": message}).json())


def finish(api, reply):
    for _ in range(100):
        if not reply["job"]:
            return reply
        time.sleep(0.02)
        reply = api.get(f"/jobs/{reply['job']}").json()
    raise AssertionError("the job did not finish")


def test_url_goes_to_the_locator_agent(api, monkeypatch):
    found = lambda url, out: (url, [BUTTON], "class LoginPage:")  # noqa: E731
    monkeypatch.setattr(agents, "find_locators", found)
    reply = say(api, "example.com")
    assert "https://example.com" in reply["text"]
    assert reply["elements"] == [BUTTON]
    assert reply["code"] == "class LoginPage:"


def test_flaky_tests_of_the_named_project(api, monkeypatch, tmp_path):
    (tmp_path / "my-shop" / "tests").mkdir(parents=True)
    monkeypatch.setattr(agents, "PROJECTS", tmp_path)
    monkeypatch.setattr(agents, "find_flaky", lambda project, out: (str(project), []))
    assert say(api, "Find flaky tests in my-shop")["text"] == str(tmp_path / "my-shop")
    assert say(api, "Find flaky tests in ../../etc")["text"] == "None"  # the demo


def test_api_tests(api, monkeypatch):
    described = {
        "calls": [{"call": "GET /a", "checks": [{"title": "Works", "cases": [], "code": "x"}]}],
        "skipped": [{"call": "GET /b", "reason": "why"}],
    }
    files = [{"name": "test_orders.py", "code": "def test_order(): ..."}]
    monkeypatch.setattr(agents, "write_api_tests", lambda url, out: (url, described, files))
    address = "http://localhost:8000/openapi.json"
    reply = say(api, address)
    assert (reply["text"], reply["files"], reply["tool"]) == (address, files, "write_api_tests")
    assert (reply["calls"], reply["skipped"]) == (described["calls"], described["skipped"])
    assert api.get("/history").json()[0]["tool"] == "write_api_tests"


@pytest.mark.parametrize(
    ("tool", "value", "status"),
    [
        ("locators", "", 422),
        ("locators", "no address", 422),
        ("write_api_tests", "no address", 422),
        ("find_flaky", "../../etc", 404),
        ("pick_tests", "../../etc", 404),
        ("report_bugs", "no-such-project", 404),
        ("explore_site", "no address", 422),
        ("repair_locators", "../..", 404),
        ("repair_locators", "0000beef", 404),
        ("write_cases", "  ", 422),
        ("write_cases", "a" * 20_001, 422),
        ("delete_everything", "", 422),
    ],
)
def test_run_with_a_bad_value(api, tool, value, status):
    assert api.post("/run", json={"tool": tool, "value": value}).status_code == status


@pytest.mark.parametrize(
    ("tool", "value"), [("write_tests", "cart"), ("write_cases", "As a user I want to log in")]
)
def test_paid_tool_from_the_page_is_only_offered(api, monkeypatch, tool, value):
    monkeypatch.setattr(agents, tool, lambda *args: pytest.fail("it ran"))
    reply = api.post("/run", json={"tool": tool, "value": value}).json()
    assert reply["offer"] and not reply["job"]


def test_whole_story_goes_to_the_tool(api, monkeypatch):
    story = "As a user\n- rule one\n- rule two"
    card = {"title": "TC1", "steps": ["Type 1"], "facts": [{"name": "Expected", "value": "ok"}]}
    got = []
    monkeypatch.setattr(
        agents, "write_cases", lambda text, out: got.append(text) or ("1 case", [card], [], [])
    )
    offer = api.post("/run", json={"tool": "write_cases", "value": story}).json()["offer"]
    reply = finish(api, api.post(f"/confirm/{offer}").json())
    assert got == [story]
    assert reply["cards"][0]["steps"] == ["Type 1"]
    assert api.get("/history").json()[0]["title"] == "As a user"


def test_repair_uses_the_file_of_the_earlier_scan(api, monkeypatch):
    def scan(url, out):
        (out / "1_LoginPage.json").write_text("{}")
        return "", [BUTTON], ""

    monkeypatch.setattr(agents, "find_locators", scan)
    say(api, "example.com")
    [answer] = api.get("/history").json()
    got = []
    monkeypatch.setattr(
        agents, "repair_locators", lambda saved, out: got.extend(saved) or ("all work", [])
    )
    finish(api, api.post("/run", json={"tool": "repair_locators", "value": answer["id"]}).json())
    assert [file.name for file in got] == ["1_LoginPage.json"]


def test_tests_are_learned_once_and_then_picked(monkeypatch, tmp_path):
    commands = []

    def run(command, folder, **options):
        commands.append(command[2])
        if command[2] == "learn":
            command[-1].write_text("{}")
            return "Learned 2 tests"
        tests = [{"name": "t::x", "reason": "y"}]
        picked = {"total": 2, "changes": ["a() changed"], "tests": tests}
        command[-1].write_text(json.dumps(picked))

    monkeypatch.setattr(agents, "run", run)
    project, maps = tmp_path / "shop", tmp_path / "maps"
    assert "Learned 2 tests in shop" in agents.pick_tests(project, False, maps, tmp_path)[0]
    text, _, code = agents.pick_tests(project, False, maps, tmp_path)
    assert (text, code) == ("Run 1 of 2 tests.", "pytest t::x")
    agents.pick_tests(project, True, maps, tmp_path)
    agents.pick_tests(None, False, maps, tmp_path)
    assert commands == ["learn", "pick", "learn", "demo"]


def test_old_answer_without_a_tool_still_opens(api, tmp_path):
    (tmp_path / "0000beef").mkdir()
    old = {"title": "a.com", "time": "2026-12-26T10:00:00"}
    old["reply"] = {"text": "one", "elements": [BUTTON], "code": "x"}
    (tmp_path / "0000beef" / "answer.json").write_text(json.dumps(old))
    assert api.get("/history").json()[0]["tool"] == "locators"
    assert api.get("/history/0000beef").json()["tool"] == "locators"


def test_agent_error_is_shown(api, monkeypatch):
    def broken(url, out):
        raise agents.AgentError("ERR_NAME_NOT_RESOLVED")

    monkeypatch.setattr(agents, "find_locators", broken)
    assert "ERR_NAME_NOT_RESOLVED" in say(api, "example.com")["text"]


def test_paid_step_waits_for_a_click_and_runs_once(api, monkeypatch):
    runs = []
    monkeypatch.setattr(agents, "run_demo_tests", lambda out: ["test_price"])
    monkeypatch.setattr(agents, "explain_failures", lambda out: runs.append(out) or "Product bug")

    reply = say(api, "למה הטסטים נכשלו?")
    assert "test_price" in reply["text"]
    assert runs == []

    confirm = f"/confirm/{reply['offer']}"
    assert finish(api, api.post(confirm).json())["code"] == "Product bug"
    assert api.post(confirm).status_code == 404
    assert len(runs) == 1


def test_paid_step_without_a_key_does_not_run(api, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.setattr(agents, "write_tests", lambda *args: pytest.fail("it ran"))
    reply = say(api, "תכתוב טסטים לסל")
    assert api.post(f"/confirm/{reply['offer']}").json()["job"] == ""


def test_free_step_does_not_get_the_key(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-key")
    command = ["sh", "-c", "echo key=$ANTHROPIC_API_KEY"]
    assert agents.run(command, tmp_path).strip() == "key="
    assert agents.run(command, tmp_path, paid=True).strip() == "key=fake-key"


@pytest.mark.parametrize("message", ["", "a" * 1001])
def test_bad_message(api, message):
    assert api.post("/chat", json={"message": message}).status_code == 422


def test_other_host_is_refused(api):
    assert api.get("/hello", headers={"host": "evil.com"}).status_code == 400


def test_history_is_saved_opened_and_deleted(api, monkeypatch, tmp_path):
    monkeypatch.setattr(agents, "find_locators", lambda url, out: ("one", [BUTTON], "class X:"))
    first = say(api, "first.com")
    say(api, "second.com")
    (tmp_path / "0000dead").mkdir()
    (tmp_path / "0000dead" / "answer.json").write_text("{ damaged")

    answers = api.get("/history").json()
    assert {answer["title"] for answer in answers} == {"https://first.com", "https://second.com"}
    [saved] = [answer for answer in answers if "first" in answer["title"]]
    assert saved["count"] == 1
    assert api.get(f"/history/{saved['id']}").json() == first

    assert api.delete(f"/history/{saved['id']}").status_code == 200
    assert api.get(f"/history/{saved['id']}").status_code == 404
    assert len(api.get("/history").json()) == 1


@pytest.mark.parametrize("key", ["..", "%2e%2e", "..%2f..", "0000", "zzzzzzzz"])
def test_history_stays_inside_its_folder(api, key):
    assert api.delete(f"/history/{key}").status_code in (404, 405, 422)
