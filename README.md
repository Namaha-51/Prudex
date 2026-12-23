![Prudex: market and competitor analysis for your idea](docs/prudex-banner.jpg)

<h1 align="center">Prudex: Test any business idea for India</h1>

<p align="center"><strong>Validate your business idea before you spend time and money on it,<br>with 50 Indian consumer profiles and a knowledge graph of your idea.</strong></p>

<p align="center">
  <img alt="Next.js 16" src="https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs">
  <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI backend" src="https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white">
  <img alt="Built for India" src="https://img.shields.io/badge/built%20for-India-3E6B2A">
  <a href="LICENSE"><img alt="Licence: PolyForm Strict 1.0.0" src="https://img.shields.io/badge/licence-PolyForm%20Strict-D9482B"></a>
</p>

<p align="center">
  <a href="#the-easy-way"><b>Run it</b></a> ·
  <a href="#why-prudex">Why Prudex</a> ·
  <a href="#what-you-get">What you get</a> ·
  <a href="#what-is-real-and-what-is-simulated">What is real</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#questions">Questions</a> ·
  <a href="#licence">Licence</a>
</p>

Prudex is an AI business idea validator that runs on your own computer. It works for any business idea for India, from a neighbourhood milk shop to a startup. Give it five short answers about your idea. It shows you how Indian buyers might react, and maps the whole idea as a graph you can explore.

![Prudex demo: describe an idea, get a decision board, compare competitors and read objections from simulated buyers](docs/prudex-demo.gif)

*The demo uses a saved sample board. A real board usually takes a minute or more to build.*

If Prudex helps you, a star helps other founders find it.

## Why Prudex

**We built Prudex to save founders time and money.** Building the wrong thing can cost months of work and a lot of savings. Prudex helps you validate a business idea first: find the weak points early, fix or drop them, and go to real buyers with better questions. Two things make it different.

### 1. Indian consumer profiles

Not every Indian buyer thinks the same way. Prudex builds **50 simulated Indian buyers for your idea**: five types of buyer, each with ten personalities, such as the price hawk who counts every rupee, the habit loyalist who trusts what already works, and the community connector who decides with family and friends.

Each profile has:

- what they use today and what they spend on it
- their spending power, from value-focused to affluent
- their main objection, in their own words
- what would make them switch, and what would make them say no

You can filter the profiles and chat with any of them. If your brief names an Indian city, the buyers come from there.

### 2. A knowledge graph of your idea

You get a connected graph instead of a long report. It links each big question to what must be true, what helps and what could go wrong. Risks show how many of the 50 buyers raised them, and every risk comes with steps to fix it. When a chat gives you something useful, you can add it to the graph as a new card.

*The profiles are simulated by a language model, not taken from real people. See [what is real and what is simulated](#what-is-real-and-what-is-simulated).*

## What you get

![A Prudex decision board: grey cards for what must be true, green for what helps, red for what could go wrong](docs/screenshot-board.jpg)

- **A decision board.** The knowledge graph of your idea, with steps to fix each risk.
- **50 Indian consumer profiles.** Simulated buyers you can filter, read and chat with.
- **Competitor analysis.** Big companies, local businesses, newer companies and the habits people already have, with a score for how crowded the market is. You can download it as a file.
- **Companies that tried this.** Similar real companies, with their outcome and a link to the source.
- **A founder playbook.** Steps, numbers to track and targets to test, tied to the risks on your board.
- **Notes from real talks.** Add what real buyers told you. Each note is linked to the closest risk and updates the evidence score.
- **Questions and export.** Ask about the whole board, or export a short investor brief as Markdown.

If a brief is too vague, Prudex asks for more detail instead of guessing.

![Simulated buyers on the left, competitor analysis in the middle and a buyer chat on the right](docs/screenshot-buyers-competitors.jpg)

*The screenshots show a sample idea: an attendance and salary app for small restaurants. The buyers are simulated.*

## What is real and what is simulated

| Part of the board | Where it comes from |
| --- | --- |
| Buyers and their quotes | **Simulated** by a language model. They are not real people or survey results. |
| Risks, steps and playbook | Written by a language model from your brief, then checked for structure, repeats and made-up citations. |
| Similar companies | Real records from the public Y Combinator directory and Wikidata, with links where the record has one. The lists are not complete. |
| Competitors | A hand-made list for India, similar companies and AI suggestions. AI suggestions are labelled as unchecked. |
| "Found online" labels | An optional web check, decided by code and not by the language model. |
| Evidence score | Calculated by code. It measures how much evidence you have, **not** the chance that the idea will succeed. |

Use the board to decide what to ask real buyers. It is not financial, legal or investment advice.

## How it works

[![Prudex architecture: browser, Next.js server, FastAPI backend, and the data and services it uses](docs/architecture.svg)](docs/architecture.svg)

1. **You describe the idea.** The browser sends your five answers to the Next.js server, which passes them to the backend.
2. **The backend checks the brief.** If it is too vague, or the type of business is unclear, Prudex asks you before it goes on.
3. **Three jobs run at the same time:** how the idea works, 50 simulated buyers, and competitors with similar real companies.
4. **The results become a board.** Similar objections are grouped, then the decision board is written, then the founder playbook.
5. **Code checks the result.** A board that fails is repaired and tried again, up to 3 times.

### The language model is only the engine

Prudex does not have its own language model. It calls an outside API that you choose. We tested it with Groq, a US company. The model writes the text, but it works inside Prudex's own rulebook, and that part is ours and runs in this code:

- **What it is asked:** our prompts set the job, the format and the limits for each step.
- **What gets through:** our code checks the board and playbook for structure, repeats and generic advice, and removes company citations that are not in our records.
- **What it cannot decide:** the evidence score, the market crowding score and the "found online" labels are worked out by code, never by the model.

You can switch to another provider without changing these rules.

The browser talks only to the Next.js server. A server-side proxy passes requests to the FastAPI backend and adds the API key, so the key never reaches the browser.

| Layer | Built with |
| --- | --- |
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS 4, D3 |
| Backend | Python 3.12, FastAPI, Pydantic |
| Search over companies | ChromaDB with MiniLM embeddings, run locally |
| Saved boards | SQLite for local use, Postgres in production |
| Language model | Any OpenAI-compatible API, with your own key. Tested with Groq. |

## Run it locally

You need Python 3.12, Node.js 20.9 or newer, and an API key for a language model. You do not need a GPU, because the model runs online.

**Choose any model that suits you.** It needs an OpenAI-compatible API and should have at least:

| Minimum | Why |
| --- | --- |
| **16,000-token context window** | Leaves room for the brief, the buyers and the answer in one request |
| **4,000-token answers** | The longest step, the decision board, asks for up to 4,000 tokens |

We set these figures from the limits in the code. Our own testing used `openai/gpt-oss-120b`, a 120-billion-parameter model, on [Groq](https://console.groq.com). Smaller models may work but can write weaker boards.

### The easy way

1. Install [Python 3.12](https://www.python.org/downloads/release/python-31210/) and [Node.js](https://nodejs.org) (the LTS version). On the Python page, scroll down to **Files**. Most Windows computers need the **Windows installer (64-bit)**.
2. Get an API key from your model provider and copy it. If you do not have one, you can create a key on [Groq](https://console.groq.com/keys), which the start file is already set up for.
3. [Download Prudex](https://github.com/Namaha-51/prudex/archive/refs/heads/master.zip) and extract the whole ZIP file.
4. Open the extracted folder and start it:
   - **Windows:** double-click `start-windows.bat`. If Windows shows a warning because the file came from the internet, choose **More info**, then **Run anyway**.
   - **macOS or Linux:** open a terminal in the folder and run `bash start-mac-linux.sh`.
5. Paste your API key when it asks, then press Enter. Nothing shows on screen while you paste, which is normal. The key is saved only in `backend/.env` on your computer.

The first start installs everything inside the Prudex folder and can take 20 minutes or more. Prudex then opens in your browser. Later starts are much quicker. Keep the window open while you use Prudex, and close it to stop.

These start files are new. If one does not work on your computer, use the steps below and tell us in an [issue](https://github.com/Namaha-51/prudex/issues).

### Step by step

Use these steps if you prefer to run each part yourself.

**1. Get the code**

```bash
git clone https://github.com/Namaha-51/prudex.git
cd prudex
```

**2. Start the backend**

macOS or Linux:

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cp .env.example .env
```

Windows (PowerShell):

```powershell
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Open `backend/.env` and set `PRUDEX_LLM_API_KEY` to your own key. The file comes filled in with the Groq address and model we tested with. For another provider, change `PRUDEX_LLM_BASE_URL` and `PRUDEX_MODEL` too. Then build the search index and start the API:

```bash
# macOS or Linux
.venv/bin/python scripts/build_index.py
.venv/bin/uvicorn main:app --reload
```

```powershell
# Windows
.venv\Scripts\python scripts\build_index.py
.venv\Scripts\uvicorn main:app --reload
```

The index is built once and takes several minutes on a normal CPU.

**3. Start the frontend** in a second terminal, from the project folder:

```bash
npm ci
npm run dev
```

Open [http://localhost:3000](http://localhost:3000).

## Settings

Never commit a `.env` file. Git ignores them all except the `.env.example` templates.

**Backend: `backend/.env`** (copy from [`backend/.env.example`](backend/.env.example))

| Setting | Needed | Purpose |
| --- | --- | --- |
| `PRUDEX_LLM_API_KEY` | Yes | Your key for the language model |
| `PRUDEX_LLM_BASE_URL`, `PRUDEX_MODEL` | For other providers | Address and model name of the provider you choose |
| `PRUDEX_SEARCH_API_KEY` | No | [Tavily](https://tavily.com) key for the online competitor check. Without it, search is off and the board says so. |
| `PRUDEX_ENV` | In production | Set to `production` to make the next two settings required |
| `PRUDEX_API_KEY` | In production | Secret shared by the frontend server and the backend |
| `DATABASE_URL` | In production | Postgres address. Empty means a local SQLite file. |
| `ALLOWED_ORIGINS` | No | Browser origins allowed to call the backend directly, separated by commas |

**Frontend: `.env.local`** (copy from [`.env.example`](.env.example); not needed for local use)

| Setting | Needed | Purpose |
| --- | --- | --- |
| `PRUDEX_API_URL` | In production | Address of the backend. The default is `http://localhost:8000`. |
| `PRUDEX_API_KEY` | In production | The same value as in the backend |

Do not add a `NEXT_PUBLIC_` prefix to these names. Next.js would then send the values to the browser.

## Deploy

There is no hosted version yet. The [licence](LICENSE) does not allow you to host Prudex for other people without written permission, so these steps are for the owners and anyone they approve. You need a container host for the backend, a Postgres database and a Next.js host for the frontend.

1. **Make a shared secret**, for example with `openssl rand -hex 32`. Use it as `PRUDEX_API_KEY` on both sides.
2. **Backend:** build the image with `docker build -t prudex-api backend/`. The build creates the search index, so the first one is slow. On the host, set `PRUDEX_ENV=production`, `PRUDEX_API_KEY`, `DATABASE_URL` and `PRUDEX_LLM_API_KEY`. The container listens on port 8000. Use `/health` to check that it is running and `/health/ready` to check the database.
3. **Frontend:** set `PRUDEX_API_URL` and `PRUDEX_API_KEY` as server-side variables, then run `npm run build` and `npm run start`, or use a Next.js host. A full board can take a few minutes, so allow requests of up to 300 seconds.

To try the backend with Postgres on your own computer, run `docker compose up --build` after creating `backend/.env`. The database password in `docker-compose.yml` is for local use only.

### Before you open it to the public

- **Add a login or rate limits.** Prudex has neither yet. The proxy adds the API key for every visitor, so anyone who can open the site can use up your model quota. Set a spending limit with your model provider too.
- Serve both parts over HTTPS and keep the backend and database off the open internet where you can.
- Keep secrets in your host's secret settings and use different ones for local and production.
- Run `npm audit` and install security updates.

## Security and privacy

- **Keys stay on the server.** In production the backend will not start without an API key and a database, and it refuses a wildcard in `ALLOWED_ORIGINS`.
- **Your brief goes to the language model provider you choose.** Chat messages and board content are sent there too, so do not enter anything confidential unless you trust that provider.
- **The online check never sends your brief.** It searches with company names, general trade words and a place name.
- **Boards are saved** in your browser and in the backend database. They belong to a random ID kept in the browser, because there are no user accounts yet. A board cannot follow you to another device.
- **Notes from real talks** should hold only a person's role, never a name. Prudex rejects notes that contain an Indian mobile number or an email address.

If you find a real key or a security problem in this repository, please tell the maintainers privately and do not post the details in a public issue.

## Tests and checks

From `backend/` (on Windows, use `.venv\Scripts\python`):

```bash
.venv/bin/python -m pytest -q tests                          # unit and API tests
.venv/bin/python scripts/stage_check.py domain --strict      # type of business on the 30 test briefs
.venv/bin/python scripts/stage_check.py competitor --strict  # no made-up company citations
.venv/bin/python scripts/eval_grounding.py                   # offline checks, no model calls
.venv/bin/python scripts/eval_grounding.py --llm --judge     # full boards, uses your model quota
```

From the project folder:

```bash
npm run lint
npm run build
```

The 30 test briefs are in [`backend/evals/eval_dataset.json`](backend/evals/eval_dataset.json): 10 ideas that have worked, 10 that have failed or are known traps, and 10 unclear ones.

## Project layout

```text
app/                  Next.js pages and the server-side API proxy
components/           board, panels, chat and forms
lib/                  API client, saved boards, competitor report
start.py              one-step setup, run by start-windows.bat and start-mac-linux.sh
backend/
  api/                HTTP routes and request checks
  stages/             one module for each step of the analysis
  prompts/            the language model prompt for each step
  engines/            company search, competitor check and scoring
  knowledge_base/     company records and reference data
  storage/            saved boards (SQLite or Postgres)
  evals/, tests/      quality checks and tests
```

## Current limits

- India only. For an idea aimed at another country, Prudex shows a warning and treats it as an Indian version of the idea.
- No user accounts, rate limits or hosted version yet.
- Language models make mistakes. Check anything important with real buyers and the linked sources.

## Questions

**How do I validate a startup idea with Prudex?** Describe the idea, the buyer, the problem, the price and how buyers will find you. Then use the risks on the board as a list of questions for real buyers, and add their answers as notes.

**Are the buyers real people?** No. All 50 are simulated by a language model. They help you prepare for real talks and do not replace them.

**Does it work for ideas outside India?** Not properly yet. The competitors, buyers and prices are for India, and Prudex warns you when a brief is about another market.

**Which AI models can I use?** Any that suits you, as long as it has an OpenAI-compatible API, a context window of at least 16,000 tokens and answers of at least 4,000 tokens. We tested with Groq.

**Is it free?** Prudex is free to download and run for non-commercial use and to assess your own business ideas. Your model provider may charge for its API.

**Is it open source?** No. You can read, download and run the code, but the [licence](LICENSE) does not allow you to change, share or host it.

## Licence

Prudex is **not open source**. The code is public under the [PolyForm Strict License 1.0.0](https://polyformproject.org/licenses/strict/1.0.0), with one extra permission for founders. Copyright belongs to [@Namaha-51](https://github.com/Namaha-51) and [@shamikspeare](https://github.com/shamikspeare).

| You may | You may not, without written permission |
| --- | --- |
| Download the code | Change it or build other works from it |
| Run it for non-commercial use, or to assess your own business ideas | Share, publish or sell it |
| Fill in settings files such as `.env` | Host it for other people or use it in another product |

The [LICENSE](LICENSE) file has the full terms. This repository does not accept outside code, so please do not open pull requests.

## Credits

Built by [@Namaha-51](https://github.com/Namaha-51) and [@shamikspeare](https://github.com/shamikspeare).

Company data comes from [yc-oss](https://github.com/yc-oss/api), based on the public Y Combinator directory, and [Wikidata](https://www.wikidata.org) (CC0). Prudex is not affiliated with Y Combinator or with any company shown on a board.
