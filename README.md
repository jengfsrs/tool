# Jeng FSRS

Practice exams for dental school classes (Physiology, Histology, Oral Radiology, PCOD I, Cariology), with
depth-tiered question sets, lecture sources and spaced review (FSRS). One site holds every exam.

It installs as an app and works offline:

- **iPhone:** open the site in Safari, tap Share, then *Add to Home Screen*.
- **Mac:** open the site in Safari and choose File > *Add to Dock* (or use Chrome's install button in the address bar).

Progress lives on the device and syncs through Supabase once you sign in (Settings > Account and sync). Sign in with a username, or with the email of an older account. Username accounts have no reset email: a forgotten password gets reset in the Supabase dashboard (Authentication > Users).
Questions always work offline; Account and sync > Offline saves an exam's slides, figures and guides too.
Account and sync > Move progress imports the files that *Export progress* saves on the old claude.ai exam pages.

## Working on it

```
python3 tools/check_all.py            # every question check on every generated exam (CI runs it on each push)
python3 tools/check_all.py <key>      # the checks for one topic
python3 tools/import_media.py <key>   # bring one topic's slides, figures and PDFs in from the Claude project's files
python3 build.py                      # dist/ : the site
node --test test/*.test.js            # sync client against a stand-in Supabase
node test/e2e.cjs                     # Chrome: two devices syncing, import, offline (needs playwright-core)
node test/serve.cjs dist 8766         # serve dist/ locally with charset=utf-8
```

The repo is the home of everything written by hand: questions, catalog, source refs, the page and the tools.
The Claude project's files hold only the raw lecture material (slide decks, recordings, full-size renders).

- `content/` the served tree
  - `catalog.json` every class, exam, topic and question set. Edit it here.
  - `questions/*.csv` the question sets. Write and edit them here.
  - `sources/<key>.json` a lecture's transcript split into paragraphs (`tools/split_transcript.py`);
    `sources/<key>-refs.json` the slides, paragraphs and quotes each question rests on
  - `slides/<lecture>/NN.jpg`, `figures/`, `guides/`, `transcripts/` media, copied in by `tools/import_media.py`
- `tools/` `validate_csv.py`, `check_depth.py`, `check_sources.py` (run together by `check_all.py`; known failures
  of older sets are listed in `check_baseline.txt`), `qlib.py` (helpers for writing a set as Python),
  `split_transcript.py`, `import_media.py`, `keepalive.sh`
- `page/practice-exams.html` the exam page
- `pwa/host.js` gives the page what claude.ai used to: account sync (Supabase REST, username or email + password; a username is stored as name@jengfsrs.invalid),
  downloads, plus the Account dialog; `pwa/config.js` holds the Supabase URL + publishable key (public by design)
- `supabase/schema.sql` the `exam_docs` table, row-level security, `push_doc` (newer copy wins) and `keepalive`
- `pwa/sw.js` offline cache: a versioned shell cache per deploy, one lasting media cache pruned by `media.json`
- `.github/workflows/pages.yml` tests, question checks, build and deploy; `keepalive.yml` pings Supabase twice a day
  so the free project is not paused

One thread publishes. Only the release thread of the Claude project pushes to this repo; every other thread packs
its finished, checked work with `python3 tools/handoff.py pack ...` and the release thread applies it, re-runs every
check and publishes in batches: straight to `main` for questions and small fixes, as a pull request for changes to
login, sync or saved progress.

Only `main` deploys to GitHub Pages. A new deploy shows an *Update ready* button instead of reloading mid-exam.
