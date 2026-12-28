# Layout audit

Opens every page of the panel at several screen widths and reports:

- `OVERLAP`: two sibling elements cover each other.
- `OVERFLOW`: content sticks out of its box, except in areas that scroll on purpose such as `.tbl-wrap`.
- `SQUEEZED`: a button, chip, label or column title that wraps onto several lines.
- `PAGE-WIDE`: the page grows sideways. Compared with the screen width, not `innerWidth`: on a phone the viewport grows along with content that is too wide.
- `OFF-SCREEN`: an element in the top bar or the page outside the screen, such as a cut-off avatar, and not in an area that scrolls.
- `INSET`: a stacked table row (`.tbl-stack` on a phone) whose content does not line up with the content of the card.
- `LABEL-MONO`: a `data-label` label that takes over the mono font of its cell.
- On touch screens only (`hover: none`): `STICKY-HOVER` (a `:hover` rule without `@media (hover: hover)`, which stays on after a tap on iOS), `SMALL-TARGET` (a control, or a link that stands on its own, below 44 px) and `INPUT-ZOOM` (a field below 16 px, where Safari zooms the page on focus).

Run it before and after a change to the CSS, and compare the results.

## Usage

1. Start a test panel on port 9102, with a folder `/tmp/p-test` that holds `pw` (the password) and `setup.txt` (the output of `panel user add`). Its UI is the result of `npx vite build --outDir /tmp/ui-test`.
2. In a browser-harness session:

   ```python
   exec(open(os.path.expanduser("~/MacPanel/server/panel/ui/scripts/layout-audit/audit_run.py")).read())
   for w, h in [(2560, 1300), (1920, 1080), (1440, 900), (1280, 800), (1024, 768), (390, 844)]:
       print(w, audit_width(w, h, "/tmp/audit.json", user="uitest"))
   # Phones: a width below 760 is emulated as a touch screen (coarse pointer, no hover), like Safari on an iPhone
   for w, h in [(320, 700), (375, 812), (390, 844), (430, 932)]:
       for th in ("light", "dark"):
           print(w, th, audit_width(w, h, "/tmp/audit.json", user="uitest", theme=th))
   print(summarize("/tmp/audit.json"))
   ```

   `PAGES` has every route including the tabs (`sistem/terpasang`, `tugas/job`, ...). Close other browser tabs such as about:blank first: when one of them is active, the emulated width does not apply.

   Do two or three widths per call. The CDP connection sometimes drops, and results that are already in the JSON file are skipped the next time.

`src/layoutaudit.guard.test.ts` compares `PAGES` with the routes of the panel: a page or tab that is missing there fails the tests.

A tablet is a touch screen that is wider than the 760 px of the phone rules: call `emulate(820, 1180, touch=True)` before running the detector.

The automatic sign-in uses the `studio` style. To check another one, change the value of `panel-skin` in `ensure_login`.

## Findings that are fine

- Long paths, chips and texts that wrap onto several lines on a phone.
- `OVERFLOW` on a column (`li`) of a chart at 320 to 340 px: every other date is hidden there, and the date that is left uses that room.
- Not reported, because they are on purpose: name cells of tables (`tbody th`) that hold a name and a description, the `::before` touch area of a switch, and `.tbl-wrap` that reaches the edge of the card.

Environment variables: `LAYOUT_AUDIT_BASE` (default `http://127.0.0.1:9102/`), `LAYOUT_AUDIT_TEST_DIR` (default `/tmp/p-test`), `LAYOUT_AUDIT_SITE` (the site whose tabs are opened, default `toko`) and `LAYOUT_AUDIT_DIR` (the folder of this script; set it when the repo is not in `~/MacPanel/server/panel`).
