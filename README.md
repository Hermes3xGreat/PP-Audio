# PP-Audio

Read-along audiobooks for the **paid** Plato Scroll editions. Rendered on GitHub Actions; **nothing is stored on GitHub** —
every finished part is uploaded straight to Cloudflare R2 and served through a Worker that checks the paid unlock.

- Text: fetched from the site's book files (Jowett's Plato, 29 dialogues first). Public domain.
- Voices: Kokoro-82M (British phonemes), blended per `cast.json`. Word timings come from Kokoro itself.
- Output per part: `<work>[-N].m4a` (AAC mono 48 kbps) + `<work>[-N].json` (timing: start ms of every printed word, Stephanus marks).
- Not read aloud: speaker labels, editor's notes in parentheses ("(Compare Symp.)", "(Or, …)"), brackets, footnote marks.

## Secrets (Settings → Secrets and variables → Actions)
`R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET` — without them the render keeps files in `out/` only.

## Run
Actions → *render* → works = `apol-b` (a test) or `jowett`. One job per part; Republic and Laws split by book.

## Local
`python tools/render_part.py apol-b 0 --limit-lines 4` · `python tools/audition.py audition.json out/audition`
