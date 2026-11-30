# Contributing to Pixel Booth Cebu

The booth is plain HTML, CSS and JavaScript: `index.html`, `styles.css` and `app.js`. No
build step. Run it with `python3 -m http.server` and open http://localhost:8000.

## House rules

`node scripts/check.mjs` checks every rule marked **(checked)**.

1. **Use the design system (checked).** Every class in `index.html` must be defined in
   `styles.css`, and every `var(--name)` must be one of the tokens in `:root`. Don't add new
   colors or fonts: reuse `--color-*` and `--font-*`.
2. **Links that leave the booth (checked).** A link to another site opens in a new tab
   with `target="_blank"` and `rel="noopener noreferrer"`.
3. **Accessible (checked).** Every button has visible text or an `aria-label`. Every image
   has `alt` text.
4. **No inline scripts or handlers (checked).** No `<script>` other than `app.js`, and no
   `onclick=` style attributes. Behavior goes in `app.js`.
5. **No scripts from other sites (checked).** Fonts from Google Fonts are fine.
6. **Small changes.** Change only what the request needs. Keep the text short, in the
   booth's friendly voice.
