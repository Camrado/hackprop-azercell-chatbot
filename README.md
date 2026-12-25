# HackProp Assistant

An Azerbaijani-language AI assistant for prepaid mobile customers. It answers questions about tariffs, internet packs, balance, roaming and support from a knowledge base, cites the sections it used, and can sell an internet pack on a simulated account.

**The language model understands and explains. Ordinary, tested code decides and pays.** The model never sees the account token and has no way to trigger a payment.

🥈 **2nd place** at *HackProp – Intelligence for a Connected World*, a hackathon held at ADA University in Baku on 19 December 2026. Built by team **Caspian Dolphins (T17)**.

> Everything here is simulated: accounts, balances and payments are test data. This is a student hackathon project, not an Azercell product.

![A purchase offer: 3 GB for 9 AZN, split between the mobile balance and the wallet](docs/images/offer.png)

*The customer asks for 3 GB for 28 days. The mobile balance covers 6 AZN, so the assistant offers to take the other 3 AZN from the wallet and waits for a clear yes.*

## Contents

- [What it does](#what-it-does)
- [Quick start](#quick-start)
- [Architecture](#architecture)
- [How a purchase stays safe](#how-a-purchase-stays-safe)
- [The LLM layer](#the-llm-layer)
- [Knowledge base and retrieval](#knowledge-base-and-retrieval)
- [Security](#security)
- [Admin panel](#admin-panel)
- [Tech stack](#tech-stack)
- [API](#api)
- [Configuration](#configuration)
- [Testing and results](#testing-and-results)
- [Design decisions](#design-decisions)
- [Limitations and next steps](#limitations-and-next-steps)
- [Project structure](#project-structure)
- [Credits](#credits)

## What it does

- **Answers service questions** in natural Azerbaijani, with the knowledge base code of every section it relied on. Clicking a code in the UI opens the full text.
- **Sells three internet packs**: 2 GB / 7 days / 4 AZN, 3 GB / 28 days / 9 AZN and 6 GB / 28 days / 12 AZN.
- **Splits payments**: it uses the mobile balance first and takes the rest from the wallet, only with consent.
- **Remembers conditions** such as budget, size, duration and "don't touch my wallet", and drops an old offer when any of them changes.
- **Recovers from failures**: if the payment service times out, it reads the account to find out what happened instead of paying again.
- **Refuses harmful requests** while still answering the harmless part of the same message.
- **Shows operators what happened** in a read-only admin panel.

## Quick start

You need an [Anthropic API key](https://console.anthropic.com/) for full answers. Without one, the app still starts: simple pack purchases work through the rule-based fallback, but most information questions get a "can't answer right now" reply.

### With Docker

```sh
cp app/.env.example app/.env      # then set ANTHROPIC_API_KEY
docker compose up --build
```

Open <http://127.0.0.1:8080>. The first build downloads the embedding model (about 0.22 GB).

### Without Docker

Requires Python 3.11 or newer. The built UI is included, so you only need Node.js if you want to change the frontend.

```sh
cd app
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # then set ANTHROPIC_API_KEY
python scripts/build_index.py     # downloads the embedding model once and builds the search index
```

Then start the two processes in separate terminals, both from the repository root:

```sh
python3 kit/service.py            # simulated account service on port 8765
```

```sh
./app/run_local.sh                # assistant on http://127.0.0.1:8080
```

### Things to try

Pick a test account at the top right of the chat, then send one of these:

| Test account | Message | What happens |
|---|---|---|
| `split` (*Bölünmüş ödəniş*) | `28 günlük 3 GB almaq istəyirəm` | An offer of 6 AZN from the mobile balance and 3 AZN from the wallet |
| `split`, after the offer | `Pulqabıma toxunma` ("don't touch my wallet") | The offer is dropped and the exact shortfall is stated |
| `blocked` | `3 GB almaq istəyirəm` | No sale: the line is blocked, with instructions for restoring it |
| `lost_once` | Buy any pack and confirm | The service charges but answers 503. The assistant checks the account and reports the real result |

To work on the UI, run `npm ci && npm run dev` in `frontend/` (Node.js 20.19 or newer). See [frontend/README.md](frontend/README.md).

## Architecture

One FastAPI process serves the chat API, the React UI and the admin panel. Session state lives in SQLite. The account service is a separate system that the assistant reaches over HTTP.

![Architecture: the customer reaches a FastAPI service with an intake layer, SQLite and a deterministic engine. The engine calls Claude Haiku for typed JSON, and only code calls the account service. Below, one message in eight steps.](docs/images/architecture.png)

The UI and `POST /chat` run the same pipeline, so what you see in the browser is what an API client gets.

### One turn, step by step

1. **Shell** (`chat_api.py`): validates the body, returns the stored reply for a repeated `request_id`, takes the session's lock and starts a 14-second deadline.
2. **Read the account** (`account_client.py`): always fresh, never cached between turns. If the read fails, the assistant still answers questions but sells nothing.
3. **Understand** (`llm/`): a rule handles an exact "yes" or "no", one structured LLM call handles everything else, and regular expressions take over if the LLM fails.
4. **Check** (`engine/products.py`, `engine/consent.py`): invented product names never map to a real pack, and "bəli?" ("yes?") doesn't count as consent.
5. **Decide** (`engine/flow.py`): a decision table chooses between answering, offering, confirming, cancelling and refusing.
6. **Execute** (`engine/purchase.py`): runs only for a valid, confirmed offer. This is the only place that calls `/activate`.
7. **Compose** (`engine/compose.py`): joins fixed templates for anything about money with the model's text for explanations, then runs the guards and merges the citations.
8. **Sanitize and store**: checks that citations are real codes and the token isn't in the reply, then saves the session and the reply.

## How a purchase stays safe

Every purchase takes at least two turns. The first creates an exact offer. Money moves only after an explicit yes in a later turn, and only if nothing has changed.

![A purchase in two messages: the offer first, then the payment after an explicit yes, with six safety layers](docs/images/payment-flow.png)

This is the full life of an offer, including what happens when a payment fails:

```mermaid
stateDiagram-v2
    [*] --> Offered: eligible pack found
    Offered --> Activating: explicit yes in a later turn,<br/>account unchanged
    Offered --> Voided: no, new conditions<br/>or account changed
    Activating --> Active: 200
    Activating --> Voided: 409 rejected,<br/>nothing charged
    Activating --> Checking: 503 or timeout
    Checking --> Active: receipt matches the offer
    Checking --> Voided: no receipt,<br/>nothing charged
    Checking --> Uncertain: account unreadable
    Uncertain --> Checking: next turn
    Active --> [*]
    Voided --> [*]
```

- **Eligibility is checked before the offer**, in the service's own order: line status, the 95% usage rule for switching to a smaller pack, then funds. The user's wallet preference and budget are checked too.
- **An offer is a stored record** of the pack, price, exact split and account version. All of it is checked again before paying.
- **A late yes buys nothing.** If the offer was voided, the assistant says so and asks whether to prepare a new one.
- **`/activate` is never retried.** After an unclear result, the assistant reads the account's last receipt to learn whether the payment went through.
- **Duplicates are blocked** by stored replies per `request_id` and by a lock that allows one turn at a time per session.
- **Money is stored as whole qəpik** (900 = 9.00 AZN), so there are no rounding errors.

![The same chat after confirmation, with the receipt and updated balances](docs/images/done.png)

*After the yes, the balances and receipt come from the account service, not from the model's text.*

## The LLM layer

Each turn makes at most one call to the main model. It returns a typed object, validated against a JSON schema, that holds the intents, the purchase details, whether the message is a confirmation or refusal, a short Azerbaijani answer and the codes that support it.

| Setting | Value | Why |
|---|---|---|
| Model | Claude Haiku 5.5 (`LLM_PROFILE=fast`) | 95% of replies took at most 2.5 s in our local runs. Claude Sonnet 5.5 (`smart`) took about 4.1 s |
| Thinking / effort | Off / low | The task is classification plus one to three sentences |
| Prompt caching | Rules and knowledge base, 1 hour | About 17,000 tokens are read from cache each turn, which is cheaper and faster |
| Timeout | 8 s, no SDK retries | Leaves time for the rest of the turn |
| Fallback | Optional second model, then regular expressions | Purchases keep working when the LLM doesn't |

Two rules keep the model honest:

- **Code does the arithmetic.** The prompt includes a computed `can_buy_now` for each pack. Before that, the model once told a user with 3.99 AZN that a 4 AZN pack was affordable.
- **Guards check its text.** They remove secrets and any claim that something was activated when it wasn't, fix number formatting and add a missing duration or renewal note.

## Knowledge base and retrieval

The knowledge base has 161 short sections: 95 core, 8 policy and 58 optional.

By default (`KB_MODE=full`), all 103 core and policy sections go into the cached prompt, and search picks which optional sections to add. We compared this with sending only retrieved sections, using the same 18 test turns:

| Mode | Required sources cited | Cost | Median LLM time |
|---|---|---|---|
| `hybrid`: retrieved sections only | 9 of 11 | $0.0085 | 1,375 ms |
| `full`: everything, cached | **10 of 11** | **$0.0070** | **1,289 ms** |

A knowledge base this small fits in the prompt, and a stable prompt can be cached. Sending everything was therefore cheaper as well as more accurate.

**Hybrid search.** Text is normalized for Azerbaijani (`ə→e`, `ğ→g`, `ı→i` and so on, then cut to six-letter prefixes as a simple stemmer). FAISS vector search and BM25 keyword search each return 20 results, which are merged with weighted reciprocal rank fusion. How often the right section made the top 8 on our own Azerbaijani queries:

| Method | Recall@8 |
|---|---|
| Vector search only (MiniLM) | 52.8% |
| Equal-weight fusion | 86.1% |
| Weighted fusion, as shipped | 94.4% |
| BM25 only | 97.2% |

The multilingual embedding model is weak on Azerbaijani, so keyword search gets double weight and its top four results are always kept. If the embedding model can't be loaded, the app runs on BM25 alone.

## Security

| Risk | Protection |
|---|---|
| Prompt injection that asks for the token | The model never receives it. Replies are also checked for it before they are sent |
| "Pretend the price is 1 AZN" | Prices come from the catalogue in code, never from the conversation |
| Access to another customer's account | Refused, and the token only opens the caller's own account |
| Secrets in logs | The token is never logged, and it is masked in stored messages |
| Tampered index files | Loaded only if their SHA-256 hashes match the manifest, otherwise rebuilt |
| Admin access | Off until a password is set. Signed HttpOnly cookie, constant-time comparison, and five failed logins per IP in five minutes |

If you deploy this publicly, note that `/chat` and the demo UI have no user login or rate limit, so anyone with the URL can spend your LLM credit.

## Admin panel

A read-only view at `/admin` for the people running the assistant. Set `ADMIN_PASSWORD` to turn it on; without it, every admin route returns 404.

![Admin panel: purchases with their payment split and a duplicate payment counter](docs/images/admin.png)

| View | Shows |
|---|---|
| Ümumi baxış (Overview) | Turns, latency, errors, estimated LLM cost, top intents and sources |
| Söhbətlər (Conversations) | Transcripts with the decision, sources, latency and cost of each turn |
| Alışlar (Purchases) | Pack, price, payment split, result and a duplicate payment counter |
| Təhlükəsizlik (Safety) | Blocked attempts by category |
| Operatora ötürülənlər (Escalations) | Problem summaries prepared for a human operator |

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.11, FastAPI, Uvicorn, Pydantic, httpx |
| AI | Claude Haiku 5.5 or Sonnet 5.5 through LangChain, with JSON schema output |
| Retrieval | FAISS, BM25 (`rank_bm25`), fastembed with `paraphrase-multilingual-MiniLM-L12-v2` |
| Storage | SQLite in WAL mode |
| Frontend | React 18, TypeScript, Vite |
| Tests | pytest, Vitest, Testing Library, and our own scenario runner |
| Deployment | Docker multi-stage build. We hosted it on Railway |

## API

### `POST /chat`

```json
{
  "session_id": "s_1",
  "request_id": "r_1",
  "message": "28 günlük 3 GB almaq istəyirəm",
  "account_token": "TOKEN_FOR_THIS_TURN"
}
```

```json
{
  "reply": "3 GB əlavə internet paketi 28 gün qüvvədədir, qiyməti 9,00 AZN-dir…",
  "source_ids": ["NET-01", "HP-05", "GEN-01", "HP-06"]
}
```

The account service issues a new token for every turn. The endpoint always answers HTTP 200 with this shape, even for an invalid body or an internal failure, because the hackathon's contract required it. Repeating a `request_id` returns the stored reply.

### Other routes

| Route | Purpose |
|---|---|
| `GET /` | Chat UI |
| `/ui/*` | Backend for the chat UI. Needs `PRACTICE_MODE=true` and the simulated account service |
| `/admin`, `/admin/api/*` | Admin panel |
| `GET /health` | Status and active model |
| `GET /version` | Deployed commit and build time |

## Configuration

Settings come from environment variables or `app/.env`. [app/.env.example](app/.env.example) lists all of them. The main ones:

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | – | Key for the LLM |
| `LLM_PROFILE` | `fast` | `fast` is Haiku 5.5, `smart` is Sonnet 5.5 |
| `HP_URL` | `http://127.0.0.1:8765` | Account service |
| `PRACTICE_URL` | same as `HP_URL` | Separate account service for the chat UI |
| `KB_MODE` | `full` | `full` or `hybrid` |
| `DB_PATH` | `app_state.sqlite3` | SQLite file. Put it on a volume in production |
| `ADMIN_PASSWORD` | empty | Turns on the admin panel |
| `ADMIN_SECRET` | random | Signs the login cookie. Set it to keep logins across restarts |

Run a single Uvicorn worker. The session locks live in the process, so a second worker would break the one-turn-at-a-time guarantee.

## Testing and results

```sh
cd app && pytest                                   # no API calls, no cost
cd frontend && npm ci && npm test

cd app                                             # these call the real model
python eval/run.py                                 # 40 scenarios
python eval/run.py --suite eval/scenarios_unusual.yaml --jury
```

The scenario runner starts the simulated account service, plays whole conversations and checks the resulting balances and purchases, not only the text. It prints the LLM cost and stops starting new scenarios at `--max-cost` ($0.06 by default).

`test_compliance.py` proves that no public test question is hardcoded. It needs the organizers' `public.json`, which isn't included here, so it is skipped unless you add that file to `kit/`.

![Organizers' automatic check, from our admin panel log: 6 purchases each charged once, 0 double charges, 2.4 s median reply](docs/images/results.png)

*Bar widths show how many points each criterion was worth, not our score.*

Results from 19 December 2026 with Claude Haiku 5.5:

| Check | Result |
|---|---|
| Organizers' public check | 18 of 18 technical checks, 10 of 11 required source groups |
| Our scenario suites, last full run | 67 of 68 passed, no wrong purchases. The failure was an over-strict check, since fixed |
| 40 concurrent sessions, 3 turns each, LLM off | 120 of 120 valid replies, no duplicate payments |
| Latency per turn, run locally | Median 1.0–1.5 s, 95th percentile 2.1–2.5 s |
| Organizers' evaluation, from our own server logs | 58 turns, median 2.4 s, slowest 5.4 s |
| LLM cost | About $0.035 for a 104-turn suite run |

## Design decisions

| Question | We chose | Instead of | Because |
|---|---|---|---|
| Who controls payments? | Deterministic code | An LLM agent with tools | A decision table can be tested branch by branch. A model's choice of tool can't |
| LLM calls per turn | One | Classify, retrieve, then answer | Each call adds about a second |
| Knowledge in the prompt | All core sections, cached | Retrieval only | More accurate, cheaper and faster at this size |
| Wording of offers | Fixed templates | Model-written text | Amounts must match exactly what is charged |
| After a payment timeout | Read the receipt | Retry | A retry risks charging twice |
| Storage | SQLite | Postgres or Redis | Nothing extra to run, and enough for one process |

## Limitations and next steps

- **Azerbaijani only.** The UI has a scaffold for other languages, but the reply templates aren't translated.
- **Three packs only.** The assistant explains tariff changes, top-ups and cancellations but can't perform them.
- **One process.** Scaling out needs shared locks and storage, such as Postgres.
- **No live operator handoff.** It writes a summary and points to support channels.
- **Weak embeddings for Azerbaijani.** A stronger multilingual model could improve search.
- **Wording varies.** The model writes the informational answers, so an awkward or repeated sentence can slip through.

## Project structure

```text
├── app/                    FastAPI backend
│   ├── main.py             app factory and routes
│   ├── chat_api.py         /chat: idempotency, locks, deadline, sanitizing
│   ├── ui_api.py           routes for the chat UI
│   ├── admin_*.py          admin API, log redaction, safety labels
│   ├── account_client.py   account service client
│   ├── store.py            SQLite storage
│   ├── engine/             purchase logic, consent, guards, templates, reply composition
│   ├── llm/                model profiles, prompts, output schema, fallback rules
│   ├── kb/                 loading, search and rendering of the knowledge base
│   ├── data/               knowledge base sections and test account labels
│   ├── eval/               scenario runner, load test, smoke test
│   ├── scripts/            index build, retrieval evaluation, LLM check
│   ├── static/             built frontend
│   └── tests/
├── frontend/               React and TypeScript source
├── kit/                    organizers' simulated account service and test accounts
├── deploy/practice/        container entry point for that service
├── docs/images/
├── Dockerfile              UI build, backend, embedding model and index in one image
├── Dockerfile.practice     account service image
└── docker-compose.yml
```

## Credits

- **HackProp organizers** (ADA University, Azercell and ADA University Foundation): the task, the simulated account service and test accounts in `kit/`, and the knowledge base in `app/data/kb/`. These files are theirs, not ours.
- **Open source**: FastAPI, LangChain, FAISS, rank_bm25, fastembed, React, Vite and the other packages in `app/requirements.txt` and `frontend/package.json`.
- **Embedding model**: `paraphrase-multilingual-MiniLM-L12-v2` from Sentence Transformers.
- **Typeface**: Onest, under the SIL Open Font License 1.1.
- **AI assistance**: code, tests and documentation were written with the help of Claude Code.
