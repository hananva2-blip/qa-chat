# QA chat

Ten QA tools on one page. Each one has its own field and button, and its result opens right under it. Or write what you need in words, and the right tool runs.

![Problems that were found in a site, each with the steps to see it](docs/screenshot.png)

**Write tests**

| Tool | What it does | Cost |
|---|---|---|
| [locator-agent](https://github.com/hananva2-blip/locator-agent) | Shows a picture of every element on a page with all its locators, the most stable first, and writes a Page Object | Free |
| [api-test-generator](https://github.com/hananva2-blip/api-test-generator) | Writes pytest files from OpenAPI (Swagger) documentation, and explains every test in words | Free |
| [test-case-writer](https://github.com/hananva2-blip/test-case-writer) | Turns a user story into test cases, and checks that every rule has one | Paid |
| test-writer-agent (not published yet) | Writes Playwright tests for its demo shop | Paid |

**Find problems**

| Tool | What it does | Cost |
|---|---|---|
| [site-explorer](https://github.com/hananva2-blip/site-explorer) | Opens the pages of a site, clicks the buttons and reports broken links, images and errors | Free |
| [test-picker](https://github.com/hananva2-blip/test-picker) | Says which tests a code change can affect, and why | Free |
| [flaky-test-finder](https://github.com/hananva2-blip/flaky-test-finder) | Runs the tests of a project 20 times, and proves why some fail only sometimes | Free |

**Fix and explain**

| Tool | What it does | Cost |
|---|---|---|
| [locator-agent](https://github.com/hananva2-blip/locator-agent) | Checks the locators of an earlier scan, and repairs the ones that broke | Free |
| [bug-reporter](https://github.com/hananva2-blip/bug-reporter) | Runs Playwright tests, and writes a bug report with steps and a screenshot for every failure | Free |
| [test-failure-agent](https://github.com/hananva2-blip/test-failure-agent) | Explains the failures of its demo tests | Running the tests is free, the explanation is paid |

The tools that work on a project find it by name, in the folders next to this one. Every tool also has a small demo.

## Run it

Put the tools' folders next to this one, each with its own `.venv`. test-writer-agent also needs Docker.

```bash
pip install -r requirements.txt
uvicorn main:app --port 8010
```

Open http://localhost:8010. On a Mac, double-click `start.command` instead: it starts the server and opens the page.

Without an API key only the free steps run. To allow the paid ones, put `ANTHROPIC_API_KEY=...` in `.env`:

```bash
uvicorn main:app --port 8010 --env-file .env
```

## How it works

1. The page asks for a tool directly. For a request in words, `bot.py` decides which tool fits. By default it matches keywords, which is free. With `CHAT_MODE=real` it asks Claude, which costs a little for every message.
2. `agents.py` runs the tool as a separate process, in the tool's own environment.
3. `main.py` is the FastAPI server. A paid step never starts by itself: the page shows the price, and it runs only after a click on the button.

Every finished answer is saved in `results/` on your computer. The history on the right opens it again without running it again.

Free steps don't get the API key at all, so they cannot spend money. The server is for your own computer, not for the internet.

## Tests

`pytest` is free: the agents and the AI are replaced by fakes. The page is tested in a real browser with Playwright. Run `playwright install chromium` first, or set `BROWSER_CHANNEL=chrome`.
