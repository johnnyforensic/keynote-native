# Set up on a Mac

Use a local checkout in its own folder. Python 3.11 or newer is the target. Run commands from the checkout root or the installed skill folder, except for `install.py` which lives at the checkout root. No pip packages are needed. The reader, guarded edits, structural checks and repacking work without any registered controls. Python's standard library runs the core example. For app inspection and seed creation use the English interface of Apple Keynote with the free **Basic White** theme. For local artwork, video, PDF proofs and the font-metric text fit review you also need Apple's Swift command line tools.

```sh
python3 --version
python3 -m keynote_lab --help
python3 -m keynote_lab status
```

## Choose the app and cache

Check **About Keynote** for the version and build. The tested platform is **Keynote Creator Studio 16.0 (7052.0.68)**, with native operation independently confirmed on two Macs. Previous versions are best-effort only; results may vary. The limited 14.5 experiment below is retained as an optional historical reproduction, not a required retest or compatibility promise. Other builds and localized layout names have not been established by these tests.

If both apps are present, launch the intended app and use **File → Open** inside it for every native test. Double-clicking a file may select the other app. Use a fresh working directory and `KEYNOTE_NATIVE_HOME` for each app. Keep the original controls closed. Never open them in a different version to update them.

## One-time setup for new documents

Make a new directory in your home folder outside the checkout and outside synced folders. The example below uses a unique folder. Keep this terminal session so the variable still points to your files.

```sh
umask 077
work="$(mktemp -d "$HOME/KeynoteTest.XXXXXX")"
export KEYNOTE_NATIVE_HOME="$work/Controls"
printf '%s\n' "$work"
```

1. In Keynote choose File → New. In the theme chooser select **Standard (4:3)**, then **Basic White**. Keep the initial **Title** slide untouched.
2. Click its thumbnail on the left and press Return once. The second slide should use **Title & Bullets**. If it does not, choose that layout in Format. Leave every placeholder empty. Do not add text, notes, comments or media.
3. Save as a single file named `Standard.key` in the new folder. In the Save dialog press Shift-Command-G and paste the folder path printed above. Close just that file.
4. Repeat with **Wide (16:9)** and **Basic White**. Save `Wide.key`. On the reference version this gives the **Widescreen** preset at 1920 × 1080. Start from the theme chooser each time.
5. Register each file. Register only the sizes you need. Running the same command on identical bytes is safe.

```sh
python3 -m keynote_lab bootstrap "$work/Standard.key"
python3 -m keynote_lab bootstrap "$work/Wide.key"
python3 -m keynote_lab status
python3 -m tools.demo "$work/First"
python3 -m tools.verify_demo "$work/First"
```

The default demo checks both sizes up front. Use `--size hd` or `--size 4x3` on both commands to test a single registered size. The additional `1280x720` and table slots may say `missing`. They are optional. The 1280 × 720 recipe requires its own Basic White control saved at that custom size and is experimental.

The writer checks the file type, theme, layouts, empty placeholders, media names, annotations, graph and canvas. It stores a checksum-named copy in `$KEYNOTE_NATIVE_HOME`, which defaults to `~/Library/Application Support/keynote-native/` when unset. It verifies the digest and discovers the object IDs on each use. Use only freshly created, trusted controls. The checks cannot identify every possible private field hidden inside an arbitrary document.

The example above isolates the controls. Save the printed folder path. In a new shell or skill session set `work` to that path and export `KEYNOTE_NATIVE_HOME="$work/Controls"` again. The installer does not change shell settings. No command needs a presentation or theme download from someone else.

## Keynote 14.5 Wide retest

Optional historical reproduction only. Older versions are outside the supported test matrix; no further independent 14.5 testing is planned.

Use a clean extraction of the revised archive, with no edits to its source. Repeat the working-directory commands above in a new terminal. In **Keynote 14.5** create a fresh **Wide** Basic White document using steps 1–4 with Wide selected from the start. Save only `Wide.key` and close it. Leave the Standard and table controls absent for this test.

```sh
python3 -m keynote_lab bootstrap "$work/Wide.key"
python3 -m keynote_lab status
python3 -m unittest discover -s tests -v
python3 -m tools.demo "$work/Direct" --size hd
python3 -m tools.verify_demo "$work/Direct" --size hd
python3 -m keynote_lab review-layout "$work/Direct/signal-hd.key" -o "$work/Frames.json"
mkdir "$work/Native"
cp -n "$work/Direct/signal-hd.key" "$work/Native/signal-hd.key"
```

Expect `1920x1080` to be `verified`. Tests needing other controls or optional media will skip. Open **only** the Native copy in 14.5. Confirm the app build, canvas and three editable slides. Record any warning. Change the first title to `Watch both lamps`, save, close and reopen in 14.5. Inspect each slide and the Wipe, west lamp Dissolve Out and Grid effects. Export an ordinary slides-only PDF beside it as `signal-hd.pdf`. With Swift available, run both commands below. Otherwise run the first one without `--proofs`.

```sh
python3 -m tools.verify_demo "$work/Direct" --size hd --after "$work/Native" --proofs
KEYNOTE_TEST_MEDIA=1 python3 -m unittest discover -s tests -v
```

Some 14.5 controls contain `Data/blankMoviePosterImage-8945.png`. The numeric suffix may vary. The exception requires a registered member, that exact case and path pattern with ASCII digits, exactly 151 uncompressed bytes and the pinned SHA-256 in `keynote_lab/bootstrap.py`. A different PNG still fails, including a PNG renamed to match a stock JPEG pattern. The old JPEG name rules also require a JPEG header. This header check cannot authenticate the origin of a photo. If registration fails, record the app build, step and sanitized diagnostic, then try a fresh empty control. Keep the control and all media on the Mac. Never rename a rejected member, change the digest or disable the guard.

## Optional native tables

Use a separate duplicate of each empty two-slide file. Keep the standard control closed. On the duplicate select slide 2 in the navigator and press Return to create a third **Title & Bullets** slide. Open [setup.tsv](../examples/setup.tsv) as plain text and copy its five lines with tabs, excluding any trailing blank line. Click once on the third slide canvas and press Escape to clear any placeholder selection. Paste as plain text onto the slide. Confirm Keynote made one table with five rows and four columns, one header row, numeric cells and Boolean values in D4 and D5. If you get text in a placeholder, undo on this duplicate and paste on the empty canvas. Save and close the duplicates.

```sh
python3 -m keynote_lab bootstrap "$work/TableStandard.key"
python3 -m keynote_lab bootstrap "$work/TableWide.key"
python3 -m tools.demo "$work/Tables" --tables
```

The table and regular slots are independent. A rejected or localized table leaves simple authoring available.

In Keynote Creator Studio 16.0 the text and number format IDs can trade places across files, even from the same build. Setup reads the format descriptors in each file and verifies the stored type, style, format and usage counts of every sample cell. Boolean stays at ID 3 in both observed variants. Do not renumber a failed control. Recreate the exact setup grid, check its native cell types and note the app build and first diagnostic if it still fails.

After registration, run `python3 -m unittest discover -s tests -p test_table_formats.py -v` from the checkout. With both table controls present this checks both numbering patterns for both sizes on disposable copies. See [typed value verification](VERIFY.md#verify-typed-tables) for the native check.

## Optional Codex skill

Check the source and [rights notice](../NOTICE.md) first. Use the checkout for the commands below. The installer copies a fixed list of UTF-8 files, including LICENSE and NOTICE, into `$CODEX_HOME/skills/keynote-native`, defaulting to `~/.codex/skills/keynote-native`. It refuses existing paths. The installed copy includes the CLI and recipes and needs no link back to the repository.

```sh
python3 install.py install
python3 install.py verify
```

Start a fresh Codex session and ask “Use $keynote-native to create an editable 1920 × 1080 presentation using the signal example. Work on a new copy, then verify it in Keynote.” Access to Keynote's UI depends on your host. With no computer controls available, use the CLI and complete the app checks manually.

To test without modifying your active skill list, use all three commands with an isolated root. This also demonstrates reversible removal.

```sh
python3 install.py install --skills-root "$work/skills"
python3 install.py verify --skills-root "$work/skills"
python3 install.py uninstall --skills-root "$work/skills" --archive "$work/Retired"
```

For a default installation use `python3 install.py uninstall --archive "$work/RetiredDefault"`. Choose a new path on the same volume. Uninstall verifies the installed files against this checkout and moves the folder out of skill discovery. It leaves your documents and local seeds alone. If files differ, keep your changes and move that installation aside manually. You can also archive the seed directory separately through Finder. No shell configuration, Keynote settings or security permissions are changed by the installer.

## Claude Code

Use the same distribution and local controls. The installer defaults to Codex. Run these commands from the matching checkout for a trial that leaves the active skills directory alone.

```sh
trial="$work/ClaudeTrial/.claude/skills"
python3 install.py install --skills-root "$trial"
python3 install.py verify --skills-root "$trial"
(cd "$trial/keynote-native" && python3 -m keynote_lab status)
python3 install.py uninstall --skills-root "$trial" --archive "$work/ArchivedClaudeTrial"
```

To make the skill available to Claude Code, use the personal skills root. An existing copy is protected. Keep its matching checkout and archive that installation separately if you choose to replace it.

```sh
python3 install.py install --skills-root "$HOME/.claude/skills"
python3 install.py verify --skills-root "$HOME/.claude/skills"
```

Start a fresh Claude Code session and invoke `/keynote-native` with the desired task, or ask it to use the skill by name. Specify the local control directory if the app does not inherit `KEYNOTE_NATIVE_HOME`. The installer verifies files. Check host discovery, setup assistance and app permissions separately. If you later choose to remove this copy, select an unused archive folder on the same volume.

```sh
python3 install.py uninstall --skills-root "$HOME/.claude/skills" --archive "$work/ArchivedClaude"
```
