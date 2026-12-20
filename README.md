# Practice Exams

Practice exams for dental school classes (Physiology, Histology, Oral Radiology, PCOD I, Cariology), with
depth-tiered question sets, lecture sources, spaced review and Anki decks. One site holds every exam.

It installs as an app and works offline:

- **iPhone:** open the site in Safari, tap Share, then *Add to Home Screen*.
- **Mac:** open the site in Safari and choose File > *Add to Dock* (or use Chrome's install button in the address bar).

Progress lives on the device and syncs through Supabase once you sign in (Appearance menu > Account > Sync).
Questions always work offline; Account > Offline saves an exam's slides, figures, guides and Anki deck too.
Account > Move progress imports the files that *Export progress* saves on the old claude.ai exam pages.

## Working on it

```
python3 tools/import_project.py   # refresh content/ from the Claude project's files (/mnt/project-files)
python3 build.py                  # dist/ : the site
node --test test/*.test.js        # sync client against a stand-in Supabase
node test/e2e.cjs                 # Chrome: two devices syncing, import, Anki download, offline (needs playwright-core)
node test/serve.cjs dist 8766     # serve dist/ locally with charset=utf-8
```

- `content/` the served tree: `catalog.json`, `questions/*.csv`, `sources/` (lecture text + question refs),
  `slides/<lecture>/NN.jpg`, `figures/`, `guides/`, `transcripts/`, `anki/<exam>.apkg`
- `page/practice-exams.html` the exam page, shared with the claude.ai artifacts
- `pwa/host.js` gives the page what claude.ai used to: account sync (Supabase REST, email + password),
  downloads, plus the Account dialog; `pwa/config.js` holds the Supabase URL + publishable key (public by design)
- `supabase/schema.sql` the `exam_docs` table, row-level security and `push_doc` (newer copy wins)
- `pwa/sw.js` offline cache: a versioned shell cache per deploy, one lasting media cache pruned by `media.json`

Only `main` deploys to GitHub Pages. A new deploy shows an *Update ready* button instead of reloading mid-exam.
