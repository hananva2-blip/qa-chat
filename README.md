# QA chat

Five QA tools on one page. Each one has its own field and button, and its result opens right under it. Or write what you need in words, and the right tool runs.

![API tests explained in words: every call, what is checked and with which values](docs/screenshot.png)

| Example | Tool | Cost |
|---|---|---|
| An address, such as `saucedemo.com` | [locator-agent](https://github.com/hananva2-blip/locator-agent) shows a picture of every element with all its locators, the most stable first, and writes a Page Object | Free |
| "Find flaky tests in my-project" | [flaky-test-finder](https://github.com/hananva2-blip/flaky-test-finder) runs the tests of the project in the folder `my-project`, next to this one, 20 times and proves why some fail only sometimes. Without a name it checks its demo | Free |
| "Write API tests for http://localhost:8000/openapi.json" | [api-test-generator](https://github.com/hananva2-blip/api-test-generator) writes pytest files from OpenAPI (Swagger) documentation, and the page explains every test in words | Free |
| "Why did the tests fail?" | [test-failure-agent](https://github.com/hananva2-blip/test-failure-agent) explains the failures of its demo tests | Running the tests is free, the explanation is paid |
| "Write tests for the cart" (or login, checkout) | test-writer-agent (not published yet) writes Playwright tests for its demo shop | Paid |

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
