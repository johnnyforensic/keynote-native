# Independent Mac acceptance test

Use a fresh folder and the [local setup](SETUP.md) instructions. Record the macOS, Keynote, Python and Swift versions, UI language, whether the controls were created on this Mac, and the first failing step. Keep all output local. A test on one computer does not establish support on other versions.

For the older Keynote 14.5 Wide-only check use [the focused retest](SETUP.md#keynote-145-wide-retest). The following paired workflow targets Keynote Creator Studio 16.0. Use separate caches and open from the intended app when both are present.

## Build the samples

From the checkout, run `python3 -m unittest discover -s tests -v`. Without registered controls, integration tests report skips. After bootstrap repeat the command. A standard library installation suffices for the basic exercise. With Swift available, run `KEYNOTE_TEST_MEDIA=1 python3 -m unittest discover -s tests -v` to exercise the generator, extraction and image replacements for each registered base size. The two media sizes skip independently. The same flag enables PDFKit integration tests using locally generated PDFs. Register both base sizes and both optional table controls before counting the full suite as tested. Use `--media` for the full Swift-generated harbor scenes and `--tables` when both optional grids are registered.

```sh
python3 -m keynote_lab status
python3 -m tools.demo "$work/Direct" --media --tables
python3 -m tools.verify_demo "$work/Direct" --media --tables
mkdir "$work/Native"
cp -n "$work/Direct/"*.key "$work/Native/"
```

The build checks the two canvas sizes before writing. The direct outputs are references. Use **only the Native copies** for the following edits. Do not alter the registered seed files. Preserve names and case.

## Review the layout before editing

Run `python3 -m keynote_lab review-layout "$work/Direct/signal-hd.key" -o "$work/Signal-layout.json"`. Repeat for the other decks with distinct paths. Compare the warnings and context examples with the [layout guide](AUTHORING.md#review-layout). The synthetic checks in `python3 -m unittest discover -s tests -p test_layout_review.py -v` include text overlap, a five-point offset in a column, an intentionally layered label, objects visible on separate clicks and a check that structural validation is unaffected.

In the slide navigator compare title positions, hierarchy, spacing and image proportions across neighboring slides. At presentation size inspect the most crowded slide and the smallest type, then inspect every page and click stage. Record intentional overlays separately from defects. A clean geometry report cannot replace this review.

## Keynote checks

1. Open each Native copy. Stop on a repair, import or unexpected missing-font warning. Check Document → Slide Size. Expect **Standard** at 1024 × 768 and **Widescreen** at 1920 × 1080. Check the shapes and text at presentation size.
2. In both `signal` copies, replace only the first title with `Watch both lamps`. Check three slides, their presenter notes, a Wipe transition, the west lamp's Dissolve Out and a Grid transition.
3. In both `watch` copies, replace only the first title with `The evening light`. Check six slides and notes, a native image fill on slide 1, editable bullets beside a picture on 2, a selectable triangle and the two ordered builds on 3, a playable four-second silent movie on 4, the PDF picture on 5, and the separate full-slide image on 6. Slides 2, 4 and 5 share a layout. The standard movie sits above the caption. The wide version puts the caption beside the movie.
4. In both `table` copies, replace only cell **B4** on slide 1 with the number `1.375`. Keep B2 unchanged. The table is an editable 5 × 4 object. The second slide is deliberately held fixed for this single-cell test.
5. For every file save, close, reopen and check the changed value and untouched slides. Export to PDF beside the reopened copy with the same base name. Use only slides, excluding skipped slides, presenter notes, comments and individual build stages. Check every page for clipping, collisions, substituted fonts, margins and skewed media.
6. Run the checks below. Omit options consistently if you built only the basic exercise. A failed check means investigate the reported difference. The [PDF report](#interpret-a-pdf-proof) distinguishes extraction order from incorrect placement. A PDF cannot establish the stored type of a table value.

```sh
python3 -m tools.verify_demo "$work/Direct" --media --tables --after "$work/Native" --proofs
```

The checker reads the actual saved native files. It compares each to the requested spec with that one expected change. For title edits it also replays a direct edit and compares the native model, ordered steps and resource bytes. For table edits it changes only the expected numeric scalar on the reference model and checks slides, layouts, styles and resources. The PDF check uses local PDFKit text and character bounds. Printed counts provide evidence of the tests run. They do not prove playback.

## Verify typed tables

After registering both table controls, use the following exercise from the checkout or installed skill directory. It writes two new, one-slide documents in a new folder. Use a fresh `work` directory for a repeat. The two control files can have different internal IDs on exactly the same app build.

```sh
python3 - "$work" <<'PY'
from pathlib import Path
import json, sys
from keynote_lab.create import create

out = Path(sys.argv[1]) / 'Typed'
out.mkdir(mode=0o700)
rows = [
    ['Tag', 'Depth', 'Reading', 'Ready'],
    ['042', 42.5, 'Repeat', True],
    ['Repeat', -7.25, '042', False],
    ['Repeat', 42.5, -7.25, True],
    ['042', 0, '42.5', False],
]
for name, size, box in [('standard', [1024,768], [62,200,900,343]),
                        ('wide', [1920,1080], [125,260,1670,516])]:
    table = dict(type='table', box=box, rows=rows)
    spec = dict(size=size, slides=[dict(objects=[table])])
    with (out / (name+'.json')).open('x', encoding='utf-8') as f:
        json.dump(spec, f, indent=2)
    create(spec, out / (name+'.key'))
PY
python3 -m keynote_lab check "$work/Typed/standard.key" --spec "$work/Typed/standard.json"
python3 -m keynote_lab check "$work/Typed/wide.key" --spec "$work/Typed/wide.json"
```

Duplicate both files before opening in the intended Keynote version. Check the Data Format inspector and the editable cell contents. A2 and C3 must be text `042`. B2 and B4 are the number 42.5, while C5 contains the text `42.5`. B3 and C4 are negative numbers. D2 and D4 are true, D3 and D5 false. Check repeated labels and B5 zero. Save the duplicates, close, reopen and repeat `check --spec` on each copy with the original JSON. If a save is unavailable, temporarily change a cell and restore its exact original value and type before saving. Report any warnings or mismatches. Test a lasting numeric change separately using the B4 exercise on the original two-slide demo above.

## Interpret a PDF proof

Run `python3 -m keynote_lab proof COPY.key COPY.pdf` for the ordinary slide export. Use `--stages` for a separate PDF with every supported manual build stage. Keep PDF page order intact. Skipped slides are excluded and step 0 is the initial state.

- `page_map` ties each PDF page to the expected slide and, when requested, the click step. Each page is checked separately. Missing or extra pages, wrong dimensions, missing text, a label in the wrong box or an out-of-bounds glyph can fail the proof.
- `text_positions_match` compares the normalized text in each fixed frame or individual table cell. Distinct occurrences of a repeated label must each appear in the right region. Selection positions establish the text assignment. Ink bounds are checked separately against text frames. Geometry and text are reconstructed for horizontal, left-to-right lines. Normalization folds compatibility characters and omits whitespace, bullet markers and object placeholders.
- `extraction_order_changed_pages` lists pages where normalized PDF enumeration differs from object order while placement matches. This alone is harmless. Neither order establishes the intended reading sequence or assistive technology behavior. Review accessibility order, descriptions and narration separately.
- `text_equivalent_pages` lists page groups that cannot be distinguished by text and geometry alone. Review builds with identical labels or no text, animation timing, media and playback in the app and with the movie checks. Inspect actual rendering for visual quality.
- Overlapping labels with ambiguous ownership, automatic table sizing, visible table titles, custom number displays, substitute fonts, grouped, rotated or vertical text and complex scripts can require manual review. The tool refuses unsupported or inconsistent evidence. It does not certify a PDF for accessibility or validate typed cell data.

For a focused test, run `KEYNOTE_TEST_MEDIA=1 python3 -m unittest discover -s tests -p test_pdf_geometry.py -v` from the checkout with Swift and local controls available. The fixtures include real generated PDFs with reordered enumeration, duplicate labels, changed table cells and swapped build pages.

## Check motion separately

Check presenter notes on the presenter display. If they are hidden, use Play → Customize Presenter Display. In the reopened harbor presentation, use Play or export a self-playing movie to a new local path. Expect a background dissolve into slide 2. On 3 the beam appears first, then explanatory text fades in. In the movie on 4 the beam sweeps across the water. Test with the source art directory temporarily out of the way on a duplicate if you want an independent check of embedding.

For a stage check, export each signal and harbor presentation again as a PDF including each stage of builds. Add `-stages` to the stem, as in `watch-hd-stages.pdf`. Expect four pages per signal deck and nine per harbor deck. The west lamp should disappear on page three of each signal export. Check the pages visually too. The last two images on the movie slide can be identical in a PDF.

To measure motion, export the **reopened** signal and harbor copies with File → Export To → Movie. Choose Self-Playing, all slides, 5 seconds between slides, 2 seconds between builds, 1080p, 30 fps and HEVC. Retain each base name in the Native folder, e.g. `signal-4x3.mov` and `watch-hd.mov`. Keynote scales the standard render to 1440 × 1080. The native document stays at 1024 × 768. Then run the following commands from the checkout.

```sh
python3 -m tools.verify_demo "$work/Direct" --media --tables --after "$work/Native" --proofs --stages
python3 -m tools.verify_motion "$work/Direct" "$work/Native" --media
```

The second command compiles a small local Swift utility into a temporary folder. It samples frame brightness with AVFoundation, checks Wipe direction, the lamp fade and the Grid pattern, then measures the two dissolves, the order of the beam and its caption and the moving beam's correlation with `Direct/Art/Sweep.mp4`. Use only the specified synthetic exports. Frame counts and timing tolerances are specific to these examples and export settings. Another Keynote version may change them. Omit `--media` on both commands for the signal test alone and remove `--tables` if omitted at creation. Use `--size 4x3` or `--size hd` for a single format. Always report which app, movie and export steps actually ran.

For a deeper layout check, use a **third** duplicate and edit the master label once. Confirm the change appears on slides 2, 4 and 5 and nowhere else. Move an image and a shape, save, reopen and inspect their positions. These optional changes will intentionally differ from the single-edit check above.

### Text fit and duplicated media

For new compositions run `python3 -m keynote_lab review-text DECK.json` and inspect each rendered slide for visible descenders and final-line clipping at presentation scale. Text extraction may still pass for partially clipped glyphs. The writer reuses a native media identity for byte-identical assets with different aliases in the same media role; it refuses ambiguous cross-role or retained-theme duplicates before writing. The graph check rejects repeated native content fingerprints. Do not open deliberately malformed test artifacts in Keynote.
