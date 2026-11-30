# DevFest Cebu: Multi-Agent Photobooth

A team of AI agents, built with Google's [Agent Development Kit (ADK)](https://adk.dev/) and
Gemini, that improves a web app on its own. You describe a change in plain words, and the
team plans it, designs it, codes it, tests it, reviews it and ships it.

The app they work on is **Pixel Booth Cebu**, a small photobooth site where people put their
face on a pixel hero in a Cebu place.

Built during the DevFest Cebu "Build Multi-Agents" workshop.

## The team

All agents live in [`product-team/app/agent.py`](product-team/app/agent.py).

| Agent | Role |
|---|---|
| `product_manager` | Turns your request into a spec: change id, user story, acceptance criteria |
| `designer` | Makes an HTML mockup using the booth's design system |
| `engineer` | Edits `index.html` / `styles.css` and commits on an `agents/<change-id>` branch |
| `qa` | Checks the change against the acceptance criteria |
| `reviewer` | Reviews the code and approves or leaves comments |
| `pm_ship` | Writes the release note once everything passes |

A plain Python **ship gate** (no AI) decides what ships. It combines the QA result, the
reviewer's decision and the booth's house-rule checker (`scripts/check.mjs`).

```
START → product_manager → designer → engineer
engineer → (qa + reviewer in parallel) → ship_gate
ship_gate ─PASS──→ pm_ship → ship report (merge or pull request)
          ─RETRY─→ engineer, with the problems as feedback (up to 2 retries)
          ─STOP──→ nothing ships
```

## Project structure

```
devfest-photobooth/
├── product-team/          # The agents (ADK, Python)
│   ├── app/agent.py       # All agents and the workflow
│   ├── app/fast_api_app.py
│   ├── tests/
│   ├── .env.example       # Copy to .env and add your own settings
│   └── pyproject.toml
└── gemini_photobooth/     # Pixel Booth Cebu, the site the agents change
    ├── index.html, styles.css, app.js
    ├── design/            # Mockups made by the designer agent
    ├── docs/CONTRIBUTING.md   # The booth's house rules
    └── scripts/check.mjs      # Checks the house rules
```

## Run it

You need Python 3.11–3.13, [uv](https://docs.astral.sh/uv/), Node.js (for the house-rule
checker), git, and a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey).

### Quick setup

```bash
./setup.sh          # checks tools, installs agents-cli, writes .env, installs packages
./setup.sh --run    # same, then starts the agent playground
```

The script asks for your API key without showing it, saves it in `product-team/.env`
(readable only by you and ignored by git), and checks that it works. It is safe to run again.

### Manual setup

**1. Set up the agents**

```bash
uv tool install google-agents-cli
cd product-team
cp .env.example .env
```

Edit `.env`. To use an API key, comment out the three Vertex AI lines and set:

```
GEMINI_API_KEY=your-api-key-here
```

Then install and start the playground:

```bash
agents-cli install
agents-cli playground
```

**2. Ask for a change**

In the playground, send something like:

> Add a "Built by @your-github" line under the PIXEL BOOTH CEBU logo. It links to your
> GitHub profile and opens in a new tab.

**3. See the booth**

```bash
cd gemini_photobooth
python3 -m http.server     # open http://localhost:8000
node scripts/check.mjs     # run the house rules
```

## Notes

- **Model:** the agents use `gemini-3.1-flash-lite`, with automatic retries for busy-server
  errors (503/429). Change `MODEL` at the top of `agent.py` to try another model.
- **Shipping:** when the repo has a GitHub remote and the `gh` CLI is installed, the agents
  push their branch and open a pull request. Otherwise they merge into `main` locally.
- **Secrets:** `.env` is ignored by git. Never commit your API key.
