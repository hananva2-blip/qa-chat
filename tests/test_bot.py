from types import SimpleNamespace

import pytest

import bot


@pytest.mark.parametrize(
    ("message", "action", "value"),
    [
        ("https://example.com/login", "locators", "https://example.com/login"),
        ("תמצא לוקייטורים ב-saucedemo.com.", "locators", "https://saucedemo.com"),
        ("תסרוק את האתר בexample.com", "locators", "https://example.com"),
        ("למה הטסטים נכשלו?", "explain_failures", ""),
        ("תכתוב טסטים לסל", "write_tests", "cart"),
        ("write tests for login", "write_tests", "login"),
        ("תכתוב טסטים", "help", ""),
        ("שלום", "help", ""),
        ("Find flaky tests in qa-chat", "find_flaky", ""),
        ("איזה טסטים נכשלים לפעמים?", "find_flaky", ""),
        ("Write API tests", "write_api_tests", ""),
        (
            "http://localhost:8000/openapi.json",
            "write_api_tests",
            "http://localhost:8000/openapi.json",
        ),
        ("write api tests for shop.com/docs", "write_api_tests", "https://shop.com/docs"),
        ("Find broken links in example.com", "explore_site", "https://example.com"),
        ("Write test cases for this user story", "write_cases", ""),
        ("Write bug reports for my-project", "report_bugs", ""),
        ("Repair the locators", "repair_locators", ""),
        ("What should I run in my-project?", "pick_tests", ""),
        ("אילו טסטים להריץ אחרי השינוי?", "pick_tests", ""),
        ("https://api.example.com", "locators", "https://api.example.com"),
    ],
)
def test_match_words(message, action, value):
    request = bot.match_words(message)
    assert request.action == action
    assert request.url + request.story == value


def fake_client(stop_reason, parsed):
    response = SimpleNamespace(stop_reason=stop_reason, parsed_output=parsed)
    messages = SimpleNamespace(parse=lambda **kwargs: response)
    return SimpleNamespace(beta=SimpleNamespace(messages=messages))


def test_ai_answer_is_used():
    wanted = bot.Request(action="write_tests", story="cart")
    assert bot.ask_ai("tests for the basket", fake_client("end_turn", wanted)) == wanted


def test_ai_refusal_shows_help():
    assert bot.ask_ai("...", fake_client("refusal", None)).answer == bot.HELP
