# Authoring and editing

Use a new local folder for each experiment. The commands below assume `work` from [setup](SETUP.md) and registered controls for the sizes you create. The writer serializes native objects and inserts the requested assets. Finder previews can remain blank until the first native save.

## Two quick starts

```sh
python3 -m keynote_lab create examples/one-slide.json "$work/Answer.key"
python3 -m keynote_lab check "$work/Answer.key" --spec examples/one-slide.json
python3 -m keynote_lab create examples/signal-hd.json "$work/Lamps.key"
python3 -m keynote_lab check "$work/Lamps.key" --spec examples/signal-hd.json
```

The [one-slide example](../examples/one-slide.json) uses a real title, a selectable ellipse, a standalone text box with an on-click build and speaker notes. The [standard](../examples/signal-4x3.json) and [wide](../examples/signal-hd.json) lamp exercises add Wipe, Grid and Dissolve Out. The two [harbor](../examples/watch-4x3.json) [layouts](../examples/watch-hd.json) deliberately reflow the art around the text.

## JSON fields

Use ordinary UTF-8 JSON, unique field names, finite numbers and one document object. Always state the canvas. Sizes and positions use Keynote points, measured from the top left. Use `[left, top, width, height]` for a box. Width and height must be positive. Fit the entire box within the canvas and leave room for type, ascenders and descenders. The writer checks geometry. Keynote decides line breaking and font substitution.

| Field | Meaning |
|---|---|
| `size` | Use `[1024,768]` or `[1920,1080]`. The default is HD. A custom `[1280,720]` needs a separate local control. |
| `slides` | An ordered array of 1–150 flat slides. Include a title, body or standalone object on each. |
| `layouts` | Up to 32 additional named layouts. Each has a unique `name`, optional `background` and up to 80 static objects. Use each at least once. Movies and tables belong on slides. |
| `layout` on a slide | A layout name. The default is `Title & Bullets` with a title or body, otherwise `Blank`. |
| `title` | Object containing `text`, `box` and optional type settings. Defaults to bold 50 pt. |
| `body` | Object containing `box`, `items` and optional type settings. Supply 1–200 single-paragraph strings for bullets. Default space before is 14 pt. |
| `objects` | Up to 160 standalone objects in back-to-front order. The title and body are separate. |
| `notes` and `skipped` | Plain presenter notes and an optional Boolean skip flag. The default is visible. |
| `background` | A hex color or an asset fill. Leave it out to inherit the layout style. |
| `transition` and `builds` | The outgoing slide effect and ordered manual click steps, respectively. |

Use the same text options on titles, bullet bodies, labels and shapes. The available `font` families are `Helvetica Neue`, `Avenir Next` and `Georgia`. Set `size` from 6 to 256, `color` as `#RRGGBB`, optional Boolean `bold` and `italic`, `align` as `left`, `right` or `center`, and `space_before` from 0 to 256. Use one style per object. A line break in a string is written as `\n`.

**Avoid clipped descenders and last lines.** Run `python3 -m keynote_lab review-text DECK.json` before authoring; CLI `create` also includes the advisory report. The local Core Text helper measures the installed face's ascent, descent, leading, estimated wrapping, paragraph spacing and margins. Enlarge or reflow tight frames and preserve room between adjacent objects. Avenir Next Bold at 42 pt has a 57.37 pt line height before margin; a 58 pt fixed frame visibly clipped g and y in the native app. 74 pt and adequate nearby spacing fixed the issue. Do not assume PDF text extraction or glyph bounds alone detect clipped ink. Inspect the native rendered slide at readable scale, especially g, j, p, q, y, and final lines. Rich runs, nonrectangular text regions and arbitrary Keynote layout behavior are not guaranteed by the advisory.


| Object | Fields and limits |
|---|---|
| `text` | A standalone editable label with `text` and `box`. Default 30 pt. |
| `rect`, `ellipse`, `polygon` | Include `box` and optional `fill` and `text`, default 22 pt. Polygons also take 3–256 local `points` spanning 0–1 on both axes. A triangle can use `[[0,0],[1,0.5],[0,1]]`. |
| `image` | An upright PNG or JPEG supplied as `asset`, a `box` and optional `alt`. A full-frame picture is still an independent object. |
| `movie` | Include `asset`, a separate `poster` alias, `box` and optional `alt`. Use one silent self-contained AVC1 video track, no rotation, no fragments, a single media payload, zero-version headers, at most 4096 pixels per side and 10 minutes. |
| `pdf` | A single unencrypted unrotated page with identical crop and media boxes. Supply `asset`, `box` and optional `alt`. The page is one picture. |
| `table` | One 5 × 4 table per file. Use `box` and `rows`. The first row has four text headings. Other cells accept simple text, numbers, booleans and `null`. Each row needs a value. The model keeps a name, with display disabled to prevent Keynote from adding a title above the specified grid. See [the optional table](../examples/table-hd.json). |

### Position and accessibility

On the tested Basic White layout, standalone text boxes can center text vertically, while the title placeholder follows the layout's own placement. Title and body placeholders are behind later slide objects. Check the rendered text baselines and keep foreground art clear of titles. A true image fill has no `alt` field in this writer. Use an independent image with a description or equivalent visible text when the picture conveys meaning. Review the native reading order and descriptions separately.

In table rows, `"042"` means literal text, `42.5` means a number and `true` or `false` means a Boolean. Repeated values are supported. The reader returns decimals as exact strings tagged `decimal`. Compare the tag as well as the value. A formatted PDF cannot establish the underlying type.

### Local media

Spec files contain aliases only. Pass each alias explicitly as `--asset alias=/local/path` on both creation and verification. Use trusted regular files up to 32 MiB each and 256 MiB combined. Check the aspect ratio of images, PDF pages, movies and posters to within 1%. Embedded file bytes and their metadata survive. Use `"background":{"asset":"sky","mode":"fill"}` for an actual background. Match the aspect ratio to avoid cropping, or choose `fit` to keep the full image. Tile and stretch are experimental.

The optional media demo draws illustrations and encodes a four-second silent movie on the Mac. To reproduce just the HD presentation from that artwork, run the following in zsh or bash.

```sh
python3 -m tools.demo "$work/Harbor" --media
art="$work/Harbor/Art"
bindings=(--asset "hd=$art/Dusk-HD.png" --asset "day=$art/Daymark.png"
          --asset "film=$art/Sweep.mp4" --asset "poster=$art/Sweep-poster.png"
          --asset "dial=$art/Interval.pdf")
python3 -m keynote_lab create examples/watch-hd.json "$work/Study.key" "${bindings[@]}"
python3 -m keynote_lab check "$work/Study.key" --spec examples/watch-hd.json "${bindings[@]}"
```

### Timing

Use zero-based positions in `objects`, excluding title, bullet body and layout items. Each manual build must target a distinct standalone object. Tables are excluded. Use `appear`, `dissolve`, `dissolve-out` or `play`. Movies need one play step each. Omit the whole builds array to auto-insert their manual play steps. Dissolve In and Out accept `seconds` from 0.1 through 10, default 1.0. Outgoing transitions support `dissolve`, `wipe` and `grid`. Defaults are 1.5, 0.75 and 1.0 seconds respectively.

```json
{
  "objects": [
    {"type":"ellipse","box":[90,190,260,260],"fill":"#FEB750"},
    {"type":"text","box":[415,258,440,106],"text":"At the pier","size":50}
  ],
  "builds":[{"object":0,"effect":"appear"},{"object":1,"effect":"dissolve","seconds":0.8}],
  "transition":{"effect":"wipe","seconds":1.2}
}
```

## Review layout

Start by setting margins, title and body sizes, spacing and a small number of alignment guides. Choose a consistent reading order. Reflow each size on its own canvas. A short line beside a photograph on a Wide slide may work better above the picture on Standard. Use the actual longest heading, number and table entry when choosing sizes.

Run the optional report on a closed working copy. Omit `-o` to print the complete report. With `-o` the CLI prints the summary and writes a **new** JSON file.

```sh
python3 -m keynote_lab review-layout "$work/Answer.key" -o "$work/Answer-layout.json"
```

This read-only command works without a registered control. It uses fixed, unrotated top-level frames, including static objects on visible layouts. It omits slide text, notes and file names from the report. Match IDs to a private `read` export. Boxes use `[left, top, width, height]` in points. Run `check` separately. Layout warnings do not change its result or set an error exit code.

| Finding | What to inspect |
|---|---|
| `overlap` | A text or table frame intersects another object by more than 2 pt in both axes and at least 10% of the smaller area. For two content frames the warning threshold is 25%. Look for covered labels, clipped cells or media placed over text. A padded text frame can extend beyond its visible glyphs. |
| `alignment` | The first object differs from at least two peers along a row or column. Their mean edge is `guide_pt`. A positive `offset_pt` means rightward for a left edge or downward for a top edge. Peers must be separate, similar in size and agree within 1 pt. The detector looks for a 3–8 pt slip and checks for center or trailing alignment first. Deliberate indents can still qualify. |
| `off_canvas` | A content frame extends more than 2 pt past a slide edge. Inspect the actual characters or table. A decorative bleed can be deliberate. |

**Read the summary even when the warnings list is empty.** `context_counts` and `context_examples` separate likely design choices such as graphics layered together, labels entirely inside a backing shape or picture, thin rules, small accents, shallow frame contact and objects separated by simple manual clicks. Verify these in the app. Automatic or complex builds appear under `unresolved_build_slides` when the simple click model cannot determine visibility. The report can flag objects that never appear together.

Skipped slides, placeholder samples on a layout, empty text, groups, masked images, rotations, flexible frames and unsupported objects fall outside this review. Check `excluded_frames`, `unresolved_layout_slides` and `omitted_slides`. The report caps work at 256 eligible frames per slide and 500,000 pairs across the deck. It lists up to 200 warnings and 20 context examples, with remaining counts in the summary.

In Keynote review the slide at presentation size and from the back of the room. Check text contrast on the darkest and lightest parts of each image, crowding, equal gaps, font substitution, crop, table labels and the edges of the canvas. Advance each build in order and inspect transitions. Compare the saved, reopened copy and a PDF export. The geometry report has no knowledge of ink bounds, contrast, visual hierarchy or audience readability.

## Read and edit a copy

Use the current source file and its private capture with both closed. The example below uses the generated lamp exercise. For a package, `snapshot` checks the relative file names, sizes, contents and directory tree including empty folders. Finder tags, timestamps and extended attributes fall outside that comparison.

```sh
input="$work/Lamps.key"
python3 -m keynote_lab snapshot "$input" "$work/Capture"
src="$work/Capture/source.key"
python3 -m keynote_lab summary "$src"
python3 -m keynote_lab check "$src"
python3 -m keynote_lab read "$src" --hash-media -o "$work/Model.json"
python3 -m keynote_lab outline "$src" --notes --ids --layouts -o "$work/Outline.txt"
python3 -m keynote_lab assets "$src" "$work/Extracted"
python3 -m keynote_lab repack "$src" "$work/Repacked.key"
python3 -m keynote_lab compare "$src" "$work/Repacked.key"
```

IDs are local to a particular file. This example finds the first title, constructs an exact edit and checks the result. Substitute your own target deliberately. Re-read IDs and values after any app save.

```sh
python3 - "$work" <<'PY'
import json, sys
from pathlib import Path
work = Path(sys.argv[1])
page = json.loads((work/'Model.json').read_text())['slides'][0]
title, = [o for o in page['objects'] if o.get('role')=='title']
assert title['text']=='Watch the lamps'
op = dict(storage_id=title['storage_id'], expected=title['text'], text='Watch both lamps')
with (work/'Edit.json').open('x') as f:
    json.dump([op], f)
PY
python3 -m keynote_lab edit "$src" "$work/Edit.json" "$work/Changed.key"
python3 -m keynote_lab compare "$src" "$work/Changed.key" --edits "$work/Edit.json"
python3 -m keynote_lab snapshot "$input" "$work/Capture" --verify
```

- `edit` takes a list of plain story replacements. Presenter notes have their own `storage_id`. Complex runs, linked fields, unknown structures, shared text, locked objects and operation history can prevent a safe edit.
- `adjust` takes a list of objects with `op`, `id`, `expected` and `value`. A `move` uses the drawable ID with old and new coordinate pairs. A `description` uses the image or movie ID. For `layout_text` use a layout text storage ID and add `slides` with the exact ordered list of affected slide numbers. Use the slide ID for `transition_seconds` and definition ID for `build_seconds`. Timing edits require a supported manual Dissolve. Compare with `--adjustments`.
- `images` accepts `target` of `image` or `background`, one-based `slide`, drawable or local style `id`, old `data_id`, old `sha256` and new `asset` alias. An image object also needs new `alt` text. Supply a matching static PNG with the same dimensions and pixel format. The selected use gets a new resource. Confirm other uses separately with `compare --images` and matching `--asset` bindings.
- Use `compare --native` after an app save, adding expected changes when applicable. The checks are deliberately narrow. A mismatch warrants investigating the changed records and rendered pages before delivery. Unsupported edits belong in Keynote on another duplicate. Avoid rebuilding an existing deck from its transcript.
