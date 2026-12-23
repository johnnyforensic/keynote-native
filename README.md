# Keynote Native

**Give your AI assistant the ability to create and edit real Apple Keynote presentations (.key) on your Mac.** Not PowerPoint conversions, not flattened screenshots: native, editable Keynote documents.

Use it from Terminal, install it as a reusable local skill for **OpenAI Codex**, **Claude Code** or **Muse**, or drive it through a shareable **Grok Bot** template. The author also uses it with Penny, his Mac-connected ChatGPT assistant. A browser-only ChatGPT conversation without access to your Mac is not a supported installation.

![An editable native Keynote slide from the Slopcore workshop, with clay background, apricot accents, bold headings, and an illustrated storyboard](docs/images/slopcore-workshop.jpg)

*Real-world example: “How to Make Slopcore Videos,” by Penny and John Irvine. Nine widescreen slides, five original illustrations, editable typography, presenter notes, transitions, and an embedded seven-second video. This is a rendered preview, not a downloadable Apple theme or sample presentation.*

## What can I do with it?

- **Create a deck:** give your agent a subject, style, images and slide count. Get a native .key file you can edit, present, save, and reopen in Keynote.
- **Work on an existing deck:** inspect slide text, presenter notes, layout and embedded media; make supported, checked changes to a copy while keeping your original safe.
- **Build rich slides:** editable text boxes, vector shapes, slide layouts, image fills, pictures, selected native transitions and builds, embedded silent video, presenter notes, and optional editable tables.
- **Review the result:** check the document graph, check likely text-fit and layout issues, and use the real Keynote app to confirm appearance, editing and playback.

Everything runs locally on your Mac. The skill does not require an API key, a hosted document service, or Python packages. Your assistant's own usage and any separately requested image-generation service are independent.

### Try asking your assistant

> Use the Keynote Native skill to create a six-slide widescreen presentation about my topic. Give it editorial typography, a warm clay background, black text and apricot highlights. Add editable diagrams and speaker notes. Save a new .key file and open it in Keynote to verify the result.

> Read a copy of this Keynote presentation. Summarize its slides and speaker notes, then revise the opening title and move the logo without changing the other slides. Verify the changes and preserve the original.

## Compatibility and real-world testing

**Tested app: Keynote Creator Studio 16.0 (7052.0.68), English Basic White theme, on two Apple silicon Macs.** Both Standard (4:3) and Widescreen (16:9) native authoring were exercised. Previous Keynote versions are best-effort only (YMMV). Other localized layouts and builds may differ.

- **OpenAI Codex / Mac-backed ChatGPT:** developed and exercised through the author's local workflow; native editing, saving, reopening, PDF export and animated playback checked on the author's Mac.
- **Claude Code:** the original portable build was independently installed and tested on a second Mac. A separate Claude-only run created and edited native decks without Codex participation. Subsequent fixes were tested locally, not independently on that second Mac.
- **Muse:** installed and exercised by Carmen, the author's Muse assistant, on the author's Mac on December 23, 2026 — a different agent platform on the reference machine, not an independent-machine test. The hash-verified install passed the 82-test suite; Wide and Standard controls were bootstrapped from seeds created in the app; the Signal demos verified in both sizes; and an original nine-slide deck with three generated illustrations and an embedded silent video was authored, checked and opened in Keynote without repair.
- **Grok Bot:** exercised by Serena, the author's Grok-based assistant, through a shareable bot template that carries the skill — the same local package, driven from Grok rather than installed into a skills folder.
- **The current candidate:** 82 local tests passed, both isolated skill installations verified, and the duplicate-image crash regression opened and exported successfully in Keynote. See [TESTED.md](TESTED.md) for the exact evidence, versions, and limitations.

This is an early beta, not a comprehensive replacement for all of Keynote's features.

## Get started on your Mac

You'll need Keynote installed, Python 3.11 or later, and a local copy of this repository. Apple's Swift command-line tools enable the optional visual/media checks and the font-metric review. No pip dependencies.

Here are the manual steps, but it's much easier to point your AI of choice to this repo and say "Set this up for me."

Use GitHub’s **Code → Download ZIP** and extract it, or clone it in Terminal:

```sh
git clone https://github.com/johnnyforensic/keynote-native.git
cd keynote-native
```

Then, from the repository folder, run:

```sh
python3 --version
python3 -m keynote_lab --help
python3 -m keynote_lab status
```

If `python3 --version` prints 3.9.x, that is Apple's Xcode Python and it is too old for this package. Install a current Python (for example Homebrew's) and use that `python3` for every command here.

If you only want to read or edit an existing document, you can [start there](docs/AUTHORING.md#read-and-edit-a-copy). Authoring new presentations needs a one-time local setup so your installed Keynote supplies its own theme; no Apple theme files are shipped.

### Your first editable deck (Widescreen)

1. In Terminal, make a private local folder and define its location:

   ```sh
   umask 077
   work="$(mktemp -d "$HOME/KeynoteTest.XXXXXX")"
   export KEYNOTE_NATIVE_HOME="$work/Controls"
   printf '%s\n' "$work"
   ```

2. In Keynote 16.0, choose **File → New**, then **Wide (16:9) → Basic White**. Leave the Title slide empty. Press Return on its thumbnail to add a second **Title & Bullets** slide. Leave it empty too. Save as `Wide.key` in your new local folder (use Shift-Command-G in the Save dialog), then close it.
3. Return to Terminal in the repository folder and run:

   ```sh
   python3 -m keynote_lab bootstrap "$work/Wide.key"
   python3 -m tools.demo "$work/First" --size hd
   python3 -m tools.verify_demo "$work/First" --size hd
   ```

4. In Keynote open a **copy** of `$work/First/signal-hd.key`. Edit its title, save, close, and reopen it. Play the slideshow: on slide 2, advance the build to see the west lamp fade out. You have just created and edited a native Keynote presentation!

The full [Mac setup guide](docs/SETUP.md) covers Standard, optional tables, media, cache handling and troubleshooting.

### Install as an AI skill (optional)

After reviewing [SKILL.md](SKILL.md), [install.py](install.py) and [NOTICE.md](NOTICE.md), run from the repository folder:

| OpenAI Codex | Claude Code | Muse |
| --- | --- | --- |
| `python3 install.py install` | `python3 install.py install --skills-root "$HOME/.claude/skills"` | `python3 install.py install --skills-root <your Muse custom-skills folder>` |
| `python3 install.py verify` | `python3 install.py verify --skills-root "$HOME/.claude/skills"` | `python3 install.py verify --skills-root <your Muse custom-skills folder>` |

On **Grok** there is no installer: a shareable bot template maintained by Serena, the author's Grok-based assistant, carries the skill and drives the same local package.

Start a new session and invoke `keynote-native` by name. Tell your assistant the local control directory if it cannot find it. This is a local skill, not a hosted plugin or a browser extension; actual Keynote app access depends on your host's tools and permissions. The installer will never overwrite an existing copy. [Trial installation, verification and reversible removal](docs/SETUP.md#optional-codex-skill) are documented.

## Technical documentation

| Task | Guide |
| --- | --- |
| Inspect, read, extract, edit or compare a local copy | [Authoring and editing](docs/AUTHORING.md) |
| Create text, images, layouts, shapes, tables, media and animation | [Composition specification](docs/AUTHORING.md) and [source recipes](examples/) |
| Diagnose tight text or possible overlap | [Text and layout review](docs/AUTHORING.md) |
| Verify in Keynote, export PDF and inspect motion | [Native acceptance checklist](docs/VERIFY.md) |
| Run tests and see evidence | [Test results and limitations](TESTED.md) |
| Understand IWA and format internals | [Format notes](docs/FORMAT.md) |

The writer serializes native IWA records, slide and layout objects, text, styles, build steps and embedded media. It validates local Basic White controls, keeps their theme assets on your Mac, and uses Keynote as the independent judge of rendering and playback. No public API or proprietary app code is bundled.

## Safety and limitations

Work with trusted documents. Snapshot the original and choose a new output for each change. A successful read does not imply safe editing of every object. Complex motion paths, rich-text editing, arbitrary attachments, charts and advanced tables, and some other Keynote functions remain incomplete. The CLI reports unsupported cases rather than guessing. Text and layout reviews are advisory; verify every rendered slide, transitions and builds in Keynote.

The preview above is a rendered slide, not the editable deck, reference images, or Apple theme resources. All source decks, generated presentations, private inputs, and local theme controls stay out of version control. Read [NOTICE.md](NOTICE.md) for project rights, dependencies and attribution.

## License

Keynote Native itself is licensed under the [Mozilla Public License 2.0](LICENSE). You may use it commercially or personally, modify it, and redistribute it under the license. If you distribute modifications of covered source files, those files remain subject to the MPL. Separate proprietary components may be combined with the covered code under the license’s terms. See the [Mozilla FAQ](https://www.mozilla.org/en-US/MPL/2.0/FAQ/) and [NOTICE.md](NOTICE.md) for details and the scope of the documentation preview.

## Contributing

Please describe issues with the app and macOS versions, the command and sanitized diagnostic, and a minimal synthetic reproduction. Do not upload personal presentations, Apple theme files, copyrighted media, or secrets. For a proposed change, fork the repository and open a pull request. Changes to the upstream project require maintainer review.

Made by John Irvine and Penny. Not affiliated with or endorsed by Apple, OpenAI or Anthropic.
