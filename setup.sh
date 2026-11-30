#!/usr/bin/env bash
# Sets up the DevFest Cebu multi-agent photobooth project.
#
#   ./setup.sh            set everything up
#   ./setup.sh --run      set up, then start the agent playground
#
# Safe to run again: it skips what is already done and never overwrites an
# existing product-team/.env unless you say so.
#
# Non-interactive: export GEMINI_API_KEY=... before running to skip the prompt.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AGENTS_DIR="$ROOT/product-team"
BOOTH_DIR="$ROOT/gemini_photobooth"
ENV_FILE="$AGENTS_DIR/.env"
ENV_EXAMPLE="$AGENTS_DIR/.env.example"
RUN_AFTER=false
[[ "${1:-}" == "--run" ]] && RUN_AFTER=true

# ---------- helpers ----------
if [[ -t 1 ]]; then
  BOLD=$'\e[1m'; GREEN=$'\e[32m'; YELLOW=$'\e[33m'; RED=$'\e[31m'; RESET=$'\e[0m'
else
  BOLD=""; GREEN=""; YELLOW=""; RED=""; RESET=""
fi
step() { echo; echo "${BOLD}==> $*${RESET}"; }
ok()   { echo "  ${GREEN}✓${RESET} $*"; }
warn() { echo "  ${YELLOW}!${RESET} $*"; }
die()  { echo "  ${RED}✗ $*${RESET}" >&2; exit 1; }
has()  { command -v "$1" >/dev/null 2>&1; }
ask_yes() {  # ask_yes "question" -> 0 for yes
  local answer
  [[ -t 0 ]] || return 1
  read -r -p "  $1 [y/N] " answer
  [[ "$answer" =~ ^[Yy] ]]
}

echo "${BOLD}DevFest Cebu: Multi-Agent Photobooth setup${RESET}"

# ---------- 1. prerequisites ----------
step "Checking tools"

has git || die "git is required. Install it (e.g. 'sudo apt install git') and run again."
ok "git $(git --version | awk '{print $3}')"

has python3 || die "python3 is required (3.11 to 3.13)."
PY_VER="$(python3 -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')"
ok "python3 $PY_VER"

if ! has uv; then
  warn "uv (Python package manager) is not installed."
  if ask_yes "Install uv now from https://astral.sh/uv?"; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
  fi
  has uv || die "uv is required: https://docs.astral.sh/uv/getting-started/installation/"
fi
ok "uv $(uv --version | awk '{print $2}')"

if has node; then
  ok "node $(node --version)"
else
  warn "node not found: the booth's house-rule checker (scripts/check.mjs) will be skipped."
  warn "Install Node.js 18+ to enable it."
fi

has gh && ok "gh (GitHub CLI) found: the agents can open pull requests" \
       || warn "gh not found: the agents will merge changes locally instead of opening pull requests."

# ---------- 2. agents-cli ----------
step "Installing agents-cli"
export PATH="$HOME/.local/bin:$PATH"
if has agents-cli; then
  ok "agents-cli already installed"
else
  uv tool install google-agents-cli
  has agents-cli || die "agents-cli did not install. Check the uv output above."
  ok "agents-cli installed"
fi

# ---------- 3. .env ----------
step "Configuring product-team/.env"
[[ -f "$ENV_EXAMPLE" ]] || die "Missing $ENV_EXAMPLE. Are you in the project folder?"

write_env=true
if [[ -f "$ENV_FILE" ]]; then
  if ask_yes ".env already exists. Replace it?"; then
    cp "$ENV_FILE" "$ENV_FILE.bak"
    ok "Old .env saved as .env.bak"
  else
    write_env=false
    ok "Keeping your existing .env"
  fi
fi

if $write_env; then
  echo "  How should the agents reach Gemini?"
  echo "    1) Gemini API key from Google AI Studio (easiest)"
  echo "    2) Vertex AI on Google Cloud (needs gcloud and a GCP project)"
  mode="1"
  if [[ -z "${GEMINI_API_KEY:-}" && -t 0 ]]; then
    read -r -p "  Choose 1 or 2 [1]: " mode
    mode="${mode:-1}"
  fi

  if [[ "$mode" == "2" ]]; then
    project=""
    [[ -t 0 ]] && read -r -p "  Google Cloud project id: " project
    [[ -n "$project" ]] || die "A project id is needed for Vertex AI."
    sed "s/^GOOGLE_CLOUD_PROJECT=.*/GOOGLE_CLOUD_PROJECT=$project/" "$ENV_EXAMPLE" > "$ENV_FILE"
    chmod 600 "$ENV_FILE"
    ok "Wrote .env for Vertex AI (project: $project)"
    if has gcloud; then
      warn "If you have not yet, run: gcloud auth application-default login"
    else
      warn "Install the Google Cloud SDK, then run: gcloud auth application-default login"
    fi
  else
    key="${GEMINI_API_KEY:-}"
    if [[ -z "$key" ]]; then
      echo "  Get a key at https://aistudio.google.com/apikey"
      read -r -s -p "  Paste your Gemini API key (hidden): " key
      echo
    fi
    key="$(printf '%s' "$key" | tr -d '[:space:]"'"'")"
    [[ -n "$key" ]] || die "No API key given."

    # Comment out the Vertex AI lines, drop the placeholder key line, add the real key.
    sed -e 's/^\(GOOGLE_GENAI_USE_ENTERPRISE=\)/# \1/' \
        -e 's/^\(GOOGLE_CLOUD_PROJECT=\)/# \1/' \
        -e 's/^\(GOOGLE_CLOUD_LOCATION=\)/# \1/' \
        -e '/GEMINI_API_KEY=/d' \
        "$ENV_EXAMPLE" > "$ENV_FILE"
    printf 'GEMINI_API_KEY=%s\n' "$key" >> "$ENV_FILE"
    chmod 600 "$ENV_FILE"
    ok "Wrote .env with your API key (file is readable only by you)"

    # Quick check that the key works. A failure here is a warning, not fatal.
    code="$(curl -s -m 20 -o /dev/null -w '%{http_code}' \
      -H "x-goog-api-key: $key" \
      'https://generativelanguage.googleapis.com/v1beta/models?pageSize=1' || echo 000)"
    case "$code" in
      200) ok "API key works" ;;
      000) warn "Could not reach the Gemini API to test the key (offline?)." ;;
      *)   warn "The Gemini API rejected the key (HTTP $code). Check it, then run ./setup.sh again." ;;
    esac
  fi
fi

if git -C "$ROOT" check-ignore -q "$ENV_FILE" 2>/dev/null; then
  ok ".env is ignored by git, so your key will not be uploaded"
else
  warn ".env is NOT ignored by git. Do not commit it."
fi

# ---------- 4. Python dependencies ----------
step "Installing the agents' Python packages (this can take a minute)"
(cd "$AGENTS_DIR" && agents-cli install)
(cd "$AGENTS_DIR" && uv run python -c "import app.agent" >/dev/null) \
  && ok "Agent code loads" \
  || die "The agent code failed to load. See the error above."

# ---------- 5. the photobooth ----------
step "Checking the photobooth"
[[ -f "$BOOTH_DIR/index.html" ]] || die "Missing $BOOTH_DIR/index.html."
if has node; then
  (cd "$BOOTH_DIR" && node scripts/check.mjs >/dev/null) \
    && ok "House rules pass" \
    || warn "House rules fail. Run 'cd gemini_photobooth && node scripts/check.mjs' to see why."
fi

# ---------- done ----------
step "All set"
cat <<EOF
  Start the agents:      cd product-team && agents-cli playground
  See the photobooth:    cd gemini_photobooth && python3 -m http.server
                         then open http://localhost:8000

  Try asking the agents:
    Add a "Built by @your-github" line under the PIXEL BOOTH CEBU logo.
    It links to your GitHub profile and opens in a new tab.
EOF

if $RUN_AFTER; then
  step "Starting the playground (Ctrl+C to stop)"
  cd "$AGENTS_DIR" && exec agents-cli playground
fi
