# Compatibility and test evidence

| App | Evidence on the reviewed base (`2f42c4a`) | Retest status |
|---|---|---|
| Keynote Creator Studio 16.0 (7052.0.68) | Standard and Wide locally and on an independent Mac. Local table controls in both sizes. | This revision passed local offline checks with 16.0 controls and previously saved native results. Fresh native app validation of the revised commit was not performed. |
| Older Keynote 14.5 (7045.0.17) | Independent **Wide only** test required a local change for the stock blank poster. | The exception is covered by synthetic tests. 14.5 is best-effort only; Standard and table controls were not verified, and no further retest is planned. |

Support and independent compatibility claims are limited to Keynote Creator Studio 16.0 (7052.0.68). Previous versions are best-effort only (YMMV). These observations apply to English Basic White on the specified builds. Follow [the Mac procedure](docs/VERIFY.md) with freshly saved controls to evaluate a different environment.

## Local reference run on the reviewed base

The reference Mac used Apple silicon, macOS 27.3, Keynote Creator Studio 16.0 (7052.0.68), the English interface, Python 3.14.7 and Apple Swift 6.4.2.

The test used two fresh Basic White presentations plus two optional table controls. The CLI wrote native files. Keynote opened six separate copies, saved a prescribed edit in each, closed them, reopened them and exported PDFs. No repair, import, missing-font or export warning was observed.

| Exercise | Native document | Slides | Checked objects | Edit confirmed after save | Additional check |
|---|---|---:|---:|---|---|
| Signal | 1024 × 768 | 3 | 34 | First title | 4 build pages and 622 movie frames |
| Signal | 1920 × 1080 | 3 | 34 | First title | 4 build pages and 622 movie frames |
| Watch | 1024 × 768 | 6 | 48 | First title | 9 build pages and 1,298 movie frames |
| Watch | 1920 × 1080 | 6 | 48 | First title | 9 build pages and 1,298 movie frames |
| Table | 1024 × 768 | 2 | 5 | B4 changed to numeric 1.375 | Other cells and slide 2 unchanged |
| Table | 1920 × 1080 | 2 | 5 | B4 changed to numeric 1.375 | Other cells and slide 2 unchanged |

- All six edited models matched the expected change. The checker compares slide content, notes, supported styles, layouts and non-thumbnail resources. The Watch case includes five bound assets per size, a shared layout on slides 2, 4 and 5, a genuine background fill, a separate full-slide picture, a smaller image, a PDF picture and an embedded movie.
- All 22 regular PDF pages matched dimensions and normalized text. The verifier checked 100 text frames and 1,690 character bounds. The 26 additional build pages matched the expected sequence. Visual review found no apparent clipping or distorted media. Automatic table titles can add height outside the grid, so new tables retain the internal name with its display off.
- Keynote's self-playing 1080p movie exports were 1440 × 1080 and 1920 × 1080. The two signal runs showed the Wipe moving left to right, just the west lamp fading out and 27 frames with the Grid effect's dark gaps. In both Watch runs the beam appeared at about 13.23 s, the caption reached half brightness at about 15.83 s, and both slide dissolves progressed over multiple frames. Temporal correlation with the moving source clip was 0.9651 and 0.9669. These are measurements from rendered movies. Test live playback and presenter controls on the intended display.
- The source test suite passed 39 tests with all four controls and `KEYNOTE_TEST_MEDIA=1`. With an empty cache it passed 31 and skipped eight dependent tests. The optional skill was exercised with an isolated skills root. Reinstall protection and reversible removal are covered by tests.

## Independent Mac report on the reviewed base

The tester reported an Apple silicon Mac running macOS 26.7.3, Python 3.14.2 and Swift 6.4.2, with both English Keynote versions installed. The following results are from that report.

- **16.0** passed the trial install, verification and reversible removal. The subsequent installation included 43 files. Standard and Wide registered immediately. The suite passed 38 tests with the optional table test skipped.
- The tester built an editable eight-slide 1920 × 1080 hockey presentation with 118 objects, three media files, eight transitions, six builds and a five-second H.264 clip. The movie export had 1,973 frames. A native title edit survived save and reopen with other modeled content unchanged. The direct tools also edited two text boxes and a presenter note. Claude delegated the deck creation to another assistant. This run does not establish single-model performance or visual polish.
- The tester summarized all 348 local templates. Structural checking and repacking accepted 200 and refused 148 with missing externally referenced media. Reading a summary gives no guarantee that a template is self-contained.
- **14.5** saved a fresh Wide Basic White file containing a 151-byte `Data/blankMoviePosterImage-8945.png`. The original guard rejected it. The tester reported successful bootstrap and Wide demo after a local name-and-digest exception, with 32 tests passing and seven skipped. No 14.5 Standard or table result was reported.

## Independent Claude Code run

A separate test on the second Mac used the original `2f42c4a` package, the Claude Code desktop app and Claude Opus 5.6 with one Claude helper per deck. The tester reported no Codex participation in that run. Keynote Creator Studio 16.0 was already authorized for some actions, and one helper had read a prior report. This was an assisted run with prior context. It did not establish cold-start behavior or cover Keynote 14.5.

- The tester reported that two editable Wide decks of eight and eleven slides opened without warnings and retained edits after a native save and reopen. Live playback and presenter view were exercised on the eight-slide example only. The four demonstration movie checks passed.
- The original suite passed 38 of 39 tests, with the table test skipped. Both table controls failed registration. A local test patch handled reversed text and number IDs and yielded 39 passes. That result belongs to the tester's patch. This revision independently validates format codes, IDs, usage and cell records.
- The tester reported nine of ten visually correct PDF exports rejected on extraction order. The ten PDFs were unavailable for this revision. The controlled tests below reproduce the failure mode using newly generated files. The original ten exports were not retested; no further independent retest is planned.

## Offline checks for the earlier retest (`c82ee67`)

On the reference Mac the suite with `KEYNOTE_TEST_MEDIA=1` ran 58 tests. The two media sizes now run independently.

| Local 16.0 controls | Passed | Skipped |
|---|---:|---:|
| Empty cache | 46 | 12 |
| Wide only | 50 | 8 |
| Standard and Wide | 57 | 1 |
| Both sizes plus both table controls | 58 | 0 |

- The production guard requires the registered name pattern, exact length and pinned SHA-256. Tests generate a new PNG in memory and substitute its digest only inside test cases. They exercise wrong names, bytes, lengths, unrelated or unregistered media, diagnostic text, cache revalidation and generation from a disposable Wide copy. The actual 14.5 poster was unavailable locally. The archive contains no Apple control or poster bytes.
- With local Standard and Wide controls, an authored example with a planted overlap and a five-point offset produced both layout warnings. Structural checks still passed and the source bytes stayed fixed. Frame tests distinguish possible design choices from warnings. No automated result certifies slide appearance.
- An offline replay checked six previously saved native copies against their direct references, 22 regular PDF pages, 26 staged pages and four movie exports totaling 3,840 frames. No new native app run was performed for this revision.

## Table and PDF retest

The reference Mac exercised this revision offline using its original 16.0 controls, disposable same-build variants, synthetic PDFs and previously saved app outputs. With `KEYNOTE_TEST_MEDIA=1` the suite ran 76 tests.

| Controls available | Passed | Skipped |
|---|---:|---:|
| Empty cache | 57 | 19 |
| Wide only | 63 | 13 |
| Both base sizes | 71 | 5 |
| Both sizes and both table controls | 76 | 0 |

- In both sizes, the two supported ID assignments retained literal `042`, decimal 42.5, negative values, repeated text and numbers and both Boolean values. The reverse assignment was simulated by changing the format descriptors and matching cell references in disposable copies with the same build metadata. The reverse assignment was not independently retested on fresh controls saved by the other Mac.
- A controlled comparison found that `c82ee67` refused the reverse assignment and a correctly placed PDF enumerated top down. It accepted a PDF with labels swapped between positions. This revision accepted the correct controls and refused the swapped labels, missing duplicates, wrong cells and mismatched text-bearing build pages. The tests use PDFKit on actual generated PDFs in both aspect ratios.
- An offline replay passed 22 regular and 26 staged pages from previous native exports. The 22 ordinary pages covered 100 text frames, 136 text regions including individual cells and 1,690 glyph bounds. Six pairs of staged pages had identical text and geometry. Their visual changes and timing require separate inspection.
- Fresh app-authored controls and native edit, save and reopen on this revision were not independently retested. The project owner elected to close independent retesting on December 23, 2026. The [typed table exercise](docs/VERIFY.md#verify-typed-tables) and [PDF interpretation guide](docs/VERIFY.md#interpret-a-pdf-proof) cover the new checks. No new 14.5 or Claude session is claimed here.

## Limits worth testing independently

- First try the same English theme and sizes. Other app versions, localized layout names, table defaults, encoders and movie frame counts may differ. The 1280 × 720 recipe is experimental in this package.
- The supplied spec supports selected objects and effects. It does not provide general chart creation, arbitrary formulas, complex builds, unsupported embedded file types, encrypted decks, a complete layout engine or general-purpose theme conversion.
- Basic White determines defaults, including table text size. Inspect the table from the audience's viewing distance. The table test deliberately leaves a sentence on slide 2 reporting the old value to detect accidental additional edits.
- Some grouped or styled content can be inspected but cannot be changed safely by the guarded commands. A native save can rewrite view state, thumbnails and unsupported records. Missing or changed fields require independent review. Keep the original and the unmodified capture.
- The tests do not establish universal format compatibility or grant redistribution rights. Read [NOTICE.md](NOTICE.md) before sharing.

## Consolidated public-beta candidate (December 23, 2026)

All prior fixes are included: the historical poster-name/content guard, optional layout review, per-document table format bindings, and PDF proof matching by position. The portable writer now also reuses byte-identical native media identities across aliases of the same role, refuses incompatible-role/retained-theme duplicates, and rejects duplicate native fingerprints in the graph checker. This fixes a native TSPDataManager duplicate-digest crash observed during authoring. It also includes macOS Core Text advisory height/line-wrap review, with tests for the 42 pt Avenir Next Bold / 58 pt box descender-clipping case. PDF text extraction and bounds can pass despite clipped ink, so native visual review remains necessary.

- The consolidated portable test suite ran **82 tests, all passing**, using two base and two table controls and local synthetic media. Six new regressions cover duplicate aliases in both aspect ratios, cross-role rejection, tight versus padded descenders, wrapping, and text defaults. The preview contains only rendered original workshop art; it is not a distributed native fixture.
- Fresh isolated installations for the Codex and Claude skill roots verified 46 copied files each. The installed CLI built and checked the Wide-only Signal demo (3 slides, 34 objects). The installed font-metric helper checked 108 workshop text boxes with zero tight-frame flags after revision.
- From the isolated installed distribution, a local reproduction of the nine-slide workshop deliberately bound one image under two aliases. The resulting native deck opened without repair or crash warnings, saved, and exported in Keynote Creator Studio 16.0. The PDF check passed all nine pages, 108 text regions, and 3,244 glyph bounds. All expected 172 native objects and seven asset bindings were checked. The original presentation, duplicate regression deck, PDF proof, and assets remain local.
- This is the reference Mac's verification of the consolidated candidate. The earlier independent Claude-only test covered the initial portable build, not the consolidated candidate. No new claims of broad historical compatibility, browser-only ChatGPT support, or independent retesting are made.

### Clean release repository and MPL 2.0 packaging

The source tree was copied into a fresh Git history without personal email metadata. The project now includes the official Mozilla Public License v2.0, SPDX notices in comment-compatible source files, and the license and third-party rights notice in both skill installations. The complete 82-test suite passed again after these licensing-only changes. Both isolated trial installations verified all 47 files, including byte-identical LICENSE and NOTICE.

## Muse and Grok Bot exercises (December 23, 2026)

After the consolidated candidate above, the same 47-file package was exercised through two further agent platforms on the author's Mac (Apple silicon, macOS 27.3, Keynote Creator Studio 16.0). These are platform exercises on the reference machine, not independent-machine tests, and they make no new compatibility claims beyond Keynote 16.0.

- **Muse (Carmen, the author's Muse assistant).** Installed with `install.py` into a Muse custom-skills root; all 47 files verified by hash. The suite ran 82 tests with 25 skipped on a runner with no controls registered. On the Mac the package ran under Homebrew Python 3.14.7 (the system `python3` is 3.9.6 and too old). Fresh Basic White seeds for Wide and Standard were created in the app and bootstrapped; both base controls verified (the optional table controls were not registered). The Signal demo built and verified in both sizes (3 slides, 34 objects each). An original nine-slide 1920 × 1080 deck with three generated illustrations and one embedded silent five-second video was authored from a JSON spec; the checker verified 53 objects and five assets. Keynote opened the deck without repair or warnings, and a native PDF export was inspected page by page with no clipped text observed.
- **Grok Bot (Serena, the author's Grok-based assistant).** Exercised through a shareable bot template that carries the skill. The author reports the run landed successfully; no separate metrics were recorded for this exercise.
