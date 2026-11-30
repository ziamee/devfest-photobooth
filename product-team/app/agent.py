import os
import re
import shutil
import subprocess
from pathlib import Path

from google.adk import Agent, Event, Workflow
from google.adk.agents.callback_context import CallbackContext
from google.adk.apps import App
from google.adk.models import Gemini
from google.adk.models.llm_response import LlmResponse
from google.adk.workflow import START, JoinNode
from google.genai import types
from pydantic import BaseModel

MODEL = "gemini-3.1-flash-lite"
# Retry busy-server errors (503/429) with growing waits, so a short demand spike
# doesn't fail a whole multi-agent run.
LLM = Gemini(
    model=MODEL,
    retry_options=types.HttpRetryOptions(attempts=6, initial_delay=2, max_delay=30),
)
MAX_RETRIES = 2


def limit(tokens: int) -> types.GenerateContentConfig:
    """Cap each reply and keep thinking low, so one full run stays cheap.

    Thinking tokens count toward max_output_tokens, so without this a long
    reply gets cut off before its code block closes."""
    return types.GenerateContentConfig(
        max_output_tokens=tokens,
        thinking_config=types.ThinkingConfig(thinking_level="low"),
    )


def code_block(text: str, lang: str) -> str | None:
    """Pull the first ```lang block out of a reply."""
    match = re.search(rf"```{lang}\s*\n(.*?)```", text or "", re.S)
    return match.group(1).strip() if match else None


def say(text: str) -> types.Content:
    """A chat message from a plain code step, so people see every decision."""
    return types.Content(role="model", parts=[types.Part(text=text)])


# The project the team works on: Pixel Booth Cebu, the photo booth, a git repo next
# to this project folder (../gemini_photobooth). The team may change these two files.
REPO = Path(os.getenv("SAMPLE_REPO", "../gemini_photobooth")).resolve()
FILES = ("index.html", "styles.css")


def git(*args: str) -> str:
    """Run git in the photo booth repo. A missing git never crashes the run."""
    try:
        done = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True)
    except OSError:
        return ""
    return done.stdout.strip()


def read(path: str) -> str:
    file = REPO / path
    return file.read_text() if file.is_file() else ""


def commit(ctx, files: dict, author: str, message: str) -> str:
    """Write files on this request's branch, agents/<change-id>, and commit them as that agent."""
    # The booth may live inside a bigger repo (the whole workshop project), so only
    # start a new repo when it is not tracked by any git repo yet.
    if git("rev-parse", "--is-inside-work-tree") != "true":
        git("init", "-b", "main")
        git("add", "-A")
        git("-c", "user.name=You", "-c", "user.email=you@example.com", "commit", "-m", "Start the photo booth")
    branch = f"agents/{ctx.state.get('change_id', 'change')}"
    if git("branch", "--show-current") != branch:
        git("checkout", "-B", branch, "main")
    try:
        for path, text in files.items():
            (REPO / path).parent.mkdir(parents=True, exist_ok=True)
            (REPO / path).write_text(text)
    except OSError as err:
        return f"not committed ({err})"
    git("add", *files)
    git("-c", f"user.name={author}", "-c", "user.email=agents@example.com", "commit", "-m", message)
    return git("rev-parse", "--short", "HEAD") or "not committed (is git installed?)"


def ship_changes(ctx) -> str:
    """Open a pull request when the repo has a GitHub remote and gh is installed,
    else merge into main locally. Either way a person decides what ships."""
    branch = f"agents/{ctx.state.get('change_id', 'change')}"
    if git("remote") and shutil.which("gh"):
        git("push", "-u", "origin", branch)
        try:
            pr = subprocess.run(["gh", "pr", "create", "--fill", "--head", branch],
                                cwd=REPO, capture_output=True, text=True)
            return f"Opened a pull request: {(pr.stdout or pr.stderr).strip()}"
        except OSError as err:
            return f"Pushed {branch}, but could not open a pull request ({err})."
    git("checkout", "main")
    git("-c", "user.name=Product Manager", "-c", "user.email=agents@example.com",
        "merge", "--no-ff", branch, "-m", f"Ship {ctx.state.get('change_id', 'the change')}")
    return f"Merged `{branch}` into `main` in `{REPO.name}`."


def new_run(callback_context: CallbackContext):
    """Each request starts clean: back on main, no leftover retries or feedback."""
    s = callback_context.state
    s["attempts"] = 0
    s["feedback"] = ""
    git("checkout", "main")
    s["page"] = read("index.html")


def pick_change_id(callback_context: CallbackContext):
    """Code, not the model, keeps the id: the kebab-case id on the PM's 'Change id:' line."""
    spec = callback_context.state.get("spec", "")
    found = re.search(r"[Cc]hange id:\W*([a-z0-9]+(?:-[a-z0-9]+)*)", spec)
    callback_context.state["change_id"] = found.group(1) if found else "change"


# People read these. Markdown shows up nicely in any chat UI.
product_manager = Agent(
    name="product_manager",
    model=LLM,
    generate_content_config=limit(2000),
    instruction=(
        "You are the Product Manager of Pixel Booth Cebu, the Gemini Photobooth web "
        "app: people put their face on a pixel hero in a Cebu place. The home page "
        "today:\n{page}\n\n"
        "Start with one short line in first person, like a teammate in a team chat. "
        "Then write a short spec in markdown: one line 'Change id: <kebab-case id>', "
        "'## User story' with one sentence, and '## Acceptance criteria' with 3 to 5 "
        "numbered items a person can check: the exact text, where it appears, where "
        "any link goes, and that it follows the booth's house rules."
    ),
    output_key="spec",
    before_agent_callback=new_run,
    after_agent_callback=pick_change_id,
)


def reply_text(reply: LlmResponse) -> str:
    """The text of a finished reply, without the model's thinking."""
    if reply.partial or not reply.content or not reply.content.parts:
        return ""
    return "".join(p.text or "" for p in reply.content.parts if not p.thought)


def load_styles(callback_context: CallbackContext):
    """The booth's stylesheet: its tokens and classes are the design system."""
    callback_context.state["styles"] = read("styles.css")


async def save_mockup(callback_context: CallbackContext, llm_response: LlmResponse):
    """Add the booth's real stylesheet, save the mockup, commit it, post a short note."""
    text = reply_text(llm_response)
    html = code_block(text, "html")
    if not html:
        return None
    # Tags in a chat message make some UIs show it as an HTML file, so name them instead.
    note = re.sub(r"<(/?)([a-zA-Z][\w-]*)[^>]*>", r"\2", text.split("```")[0]).strip()
    change_id = callback_context.state.get("change_id", "change")
    path = f"design/{change_id}.html"
    # Code, not the model, applies the booth's own CSS, so the mockup matches the app.
    style = f"<style>\n{read('styles.css')}\n</style>"
    html = html.replace("</head>", style + "\n</head>", 1) if "</head>" in html else style + html
    await callback_context.save_artifact(
        "mockup.html", types.Part.from_bytes(data=html.encode(), mime_type="text/html"))
    sha = commit(callback_context, {path: html + "\n"}, "Designer", f"Add the {change_id} mockup")
    return LlmResponse(content=say(
        f"{note}\n\n📎 **mockup.html** saved to Artifacts and committed to `{path}` as `{sha}`."))


designer = Agent(
    name="designer",
    model=LLM,
    generate_content_config=limit(8000),
    instruction=(
        "You are the Designer of Pixel Booth Cebu. Read the spec:\n{spec}\n\n"
        "The home page today:\n{page}\n\n"
        "The booth's stylesheet. Its tokens (--color-*, --font-*) and classes are "
        "the design system:\n{styles}\n\n"
        "Reply in markdown, in first person like a teammate. Start with one short "
        "line on what you designed. Then list the exact text and where it goes, in "
        "words (for example: under the logo), not HTML tags. "
        "Then add one ```html code block: the home page with your change, reusing "
        "its markup and the stylesheet's classes and tokens. Don't invent new colors "
        "or fonts. The booth's real stylesheet is added to your mockup for you."
    ),
    output_key="design",
    before_agent_callback=load_styles,
    after_model_callback=save_mockup,
)


def load_rules(callback_context: CallbackContext):
    """The house rules and the files as they are now (main, or the branch on a retry)."""
    s = callback_context.state
    s["rules"] = read("docs/CONTRIBUTING.md")
    s["page"] = read("index.html")
    s["styles"] = read("styles.css")


async def save_change(callback_context: CallbackContext, llm_response: LlmResponse):
    """Write the files from the reply, commit them as the Engineer, post a short note."""
    text = reply_text(llm_response)
    html = code_block(text, "html")
    if not html:
        return None
    files = {"index.html": html + "\n"}
    css = code_block(text, "css")
    if css:
        files["styles.css"] = css + "\n"
    s = callback_context.state
    s["code"] = "\n\n".join(f"{path}:\n{body}" for path, body in files.items())  # for QA and the Reviewer
    note = text.split("```")[0].strip() or "I made the change."
    for path, body in files.items():
        await callback_context.save_artifact(
            path, types.Part.from_bytes(data=body.encode(), mime_type="text/plain"))
    sha = commit(callback_context, files, "Engineer", note.splitlines()[0][:72])
    return LlmResponse(content=say(
        f"{note}\n\n📎 **{' and '.join(files)}** saved to Artifacts and committed as `{sha}`."))


engineer = Agent(
    name="engineer",
    model=LLM,
    generate_content_config=limit(8000),
    instruction=(
        "You are the Engineer of Pixel Booth Cebu. Make the change.\n"
        "Spec:\n{spec}\n\nDesign:\n{design}\n\nThe house rules:\n{rules}\n\n"
        "index.html now:\n{page}\n\nstyles.css now:\n{styles}\n\n"
        "If earlier checks found problems, fix them: {feedback?}\n\n"
        "Make the smallest change that works and follow every house rule. Reply in "
        "first person like a teammate: one line saying what you built or fixed, then "
        "one ```html code block with the whole updated index.html. Only if you changed "
        "the styles, add one ```css code block with the whole updated styles.css."
    ),
    output_key="change",
    before_agent_callback=load_rules,
    after_model_callback=save_change,
)


# Code reads these two, so they return structured data.
class QAReport(BaseModel):
    passed: bool
    failures: list[str]


class Review(BaseModel):
    approve: bool
    comments: list[str]


qa = Agent(
    name="qa",
    model=LLM,
    generate_content_config=limit(4000),
    instruction=(
        "You are QA. Check the change against every acceptance criterion and the "
        "house rules, reading the code the way a person would walk through the page.\n"
        "Spec:\n{spec}\n\nHouse rules:\n{rules}\n\nThe change:\n{code}\n\n"
        "Set passed to false and list each failure, with the expected and actual "
        "value, if anything is not met."
    ),
    output_schema=QAReport,
)

reviewer = Agent(
    name="reviewer",
    model=LLM,
    generate_content_config=limit(4000),
    instruction=(
        "You are the Reviewer. Read the change:\n{code}\n\nagainst the house "
        "rules:\n{rules}\n\nApprove it only if it is clear, safe and follows the "
        "rules. Give at most 3 comments."
    ),
    output_schema=Review,
)


def check_booth() -> list[str]:
    """Run the booth's own checker when Node is installed. Its failures count as problems."""
    node = shutil.which("node")
    if not node or not (REPO / "scripts" / "check.mjs").exists():
        return []
    try:
        if subprocess.run([node, "--version"], capture_output=True).returncode != 0:
            return []  # a broken Node install is not the team's fault
        done = subprocess.run([node, "scripts/check.mjs"], cwd=REPO,
                              capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if done.returncode == 0:
        return []
    found = [line.strip()[2:] for line in done.stdout.splitlines() if line.strip().startswith("- ")]
    return [f"house rules: {f}" for f in found[:5]] or ["the booth's checker failed"]


def ship_gate(ctx, node_input: dict) -> Event:
    """Plain Python decides what ships. No model call here."""
    report = node_input["qa"]
    review = node_input["reviewer"]
    problems = list(report["failures"]) if not report["passed"] else []
    if not review["approve"]:
        problems += review["comments"]
    problems += check_booth()

    attempts = ctx.state.get("attempts", 0) + 1
    listed = "\n".join(f"- {p}" for p in problems)
    if not problems:
        return Event(
            content=say("**Gate: PASS.** QA passed, the Reviewer approved and the house rules pass."),
            route="PASS",
            state={"attempts": attempts},
        )
    if attempts > MAX_RETRIES:
        return Event(
            content=say(f"**Gate: STOP** after {MAX_RETRIES} retries. Still failing:\n{listed}"),
            route="STOP",
        )
    return Event(
        content=say(f"**Gate: RETRY {attempts} of {MAX_RETRIES}.** Back to the Engineer:\n{listed}"),
        route="RETRY",
        state={"attempts": attempts, "feedback": problems},
    )


pm_ship = Agent(
    name="pm_ship",
    model=LLM,
    generate_content_config=limit(1500),
    instruction=(
        "You are the Product Manager again. The checks passed. Start with one short "
        "line in first person, then a release note for users, 3 bullets at most, "
        "based on the spec:\n{spec}"
    ),
    output_key="release",
)


def stop(node_input) -> str:
    return "Nothing shipped. Fix the problems above and run it again."


def ship_report(ctx) -> Event:
    """One message with everything, so the result is readable in any UI."""
    s = ctx.state
    tries = s.get("attempts", 1)
    shipped = ship_changes(ctx)
    log = git("log", "--oneline", "-6", "--format=%h %an: %s") or "(no git log: is git installed?)"
    text = (
        "# Shipped\n\n"
        f"{s.get('release', '')}\n\n"
        f"**{shipped}**\n\n```\n{log}\n```\n\n"
        f"Passed QA and review after {tries} round{'s' if tries > 1 else ''}.\n\n"
        "## See it\n\n"
        f"```\ncd ../{REPO.name}\npython3 -m http.server\n```\n\n"
        "Open http://localhost:8000"
    )
    return Event(content=say(text))


root_agent = Workflow(
    name="product_team",
    edges=[
        (START, product_manager, designer, engineer),
        (engineer, (qa, reviewer), JoinNode(name="checks"), ship_gate),
        (ship_gate, {"PASS": pm_ship, "RETRY": engineer, "STOP": stop}),
        (pm_ship, ship_report),
    ],
)

app = App(root_agent=root_agent, name="app")