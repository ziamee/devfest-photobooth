// Checks the house rules in docs/CONTRIBUTING.md. No dependencies: node scripts/check.mjs
// Prints "✓ rule" or "- problem" lines, and exits 1 if anything fails.
import { readFileSync, existsSync } from "node:fs";

const html = readFileSync("index.html", "utf8");
const css = readFileSync("styles.css", "utf8");
const problems = [];
const ok = (rule) => console.log(`✓ ${rule}`);

// 1. The design system: classes defined in styles.css, tokens defined in :root.
const defined = new Set([...css.matchAll(/\.([a-zA-Z][\w-]*)/g)].map((m) => m[1]));
const used = new Set();
for (const m of html.matchAll(/class="([^"]*)"/g)) for (const c of m[1].split(/\s+/)) if (c) used.add(c);
const missing = [...used].filter((c) => !defined.has(c));
missing.forEach((c) => problems.push(`class "${c}" is used in index.html but not defined in styles.css`));
const root = (css.match(/:root\s*{([^}]*)}/) || ["", ""])[1];
const tokens = new Set([...root.matchAll(/(--[\w-]+)\s*:/g)].map((m) => m[1]));
for (const m of (css + html).matchAll(/var\((--[\w-]+)/g)) {
  if (!tokens.has(m[1])) problems.push(`${m[1]} is not a token in :root of styles.css`);
}
if (!missing.length) ok("every class is defined in styles.css");

// 2. Links that leave the booth.
for (const m of html.matchAll(/<a\b[^>]*>/g)) {
  const tag = m[0];
  const external = /href="https?:\/\//.test(tag);
  if (external && !/target="_blank"/.test(tag)) problems.push(`external link must open in a new tab: ${tag}`);
  if (/target="_blank"/.test(tag) && !/rel="[^"]*noopener/.test(tag)) problems.push(`target="_blank" needs rel="noopener noreferrer": ${tag}`);
}

// 3. Accessible buttons and images.
for (const m of html.matchAll(/<button\b([^>]*)>([\s\S]*?)<\/button>/g)) {
  const text = m[2].replace(/<[^>]+>/g, "").trim();
  if (!text && !/aria-label="[^"]+"/.test(m[1])) problems.push(`a button has no text or aria-label: <button${m[1]}>`);
}
for (const m of html.matchAll(/<img\b[^>]*>/g)) if (!/\balt="/.test(m[0])) problems.push(`image needs alt text: ${m[0]}`);

// 4 and 5. Scripts: only app.js, no inline handlers, nothing from other sites.
for (const m of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/g)) {
  if (!/src="app\.js"/.test(m[1]) || m[2].trim()) problems.push(`only <script src="app.js"></script> is allowed`);
}
for (const m of html.matchAll(/\son[a-z]+\s*=/gi)) problems.push(`inline handler "${m[0].trim()}": move it to app.js`);
if (!existsSync("app.js")) problems.push("app.js is missing");

if (problems.length) {
  console.log("\nProblems:");
  for (const p of problems) console.log(`- ${p}`);
  process.exit(1);
}
console.log("\nAll house rules pass.");
