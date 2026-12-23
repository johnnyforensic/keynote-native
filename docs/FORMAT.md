# The native format used here

These observations describe a supported subset of modern unencrypted Keynote. The identifiers below are message kinds or field numbers observed in controlled files. Actual object IDs vary even across standard themes.

## Read path

1. [archive.py](../keynote_lab/archive.py) reads a ZIP or directory package with `Index/*.iwa`, sometimes inside a nested `Index.zip`. It checks paths, aliases, symlinks, duplicate names, encryption and size limits. Reading never extracts archive paths onto disk.
2. [wire.py](../keynote_lab/wire.py) handles chunks with a zero tag, a little-endian 24-bit compressed length and one raw Snappy block. It implements the literal and three copy encodings. Writing uses literal chunks up to 32 KiB, so files can be larger than Keynote's own saves. macOS Compression can decode LZFSE streams. Unknown history is a reason to avoid edits.
3. Each inflated stream contains a sequence of varint-sized protobuf headers followed by payloads. The header includes object ID in field 1 and repeated message descriptors in field 2. Each descriptor gives kind in 1, version in 2, byte count in 3, field descriptors in 4 and packed references to objects and media in 5 and 6. Unknown field bytes and repeated values survive the general reader.
4. [read.py](../keynote_lab/read.py) follows the document → show → navigator roots and children. Kind 4 identifies a slide node, kind 5 a slide or master. Field 17 connects the slide to its layout. Field 7 lists drawables. Field 27 links a kind 15 presenter note. Its first reference leads to text. The theme's layout nodes remain separate from the visible sequence.
5. Kinds 7 and 12 wrap word-processing shapes. Kind 2011 holds the shape directly. Storage 2001 contains UTF-8 fragments in field 3. The paragraph, list, character, attachment and field tables use UTF-16 offsets. The reader reports explicit styles and raw geometry. It does not resolve every inherited attribute or group transform.
6. Kind 3005 covers images and PDF pages. Kind 3007 covers movies. DataInfo records in the package metadata connect local resource IDs to files. A URL can describe a linked poster. No URL is followed. Kind 6000 points to a 6001 table model. Its name in field 8 precedes the cells in a PDF when field 22 enables the title. An automatic table title can make a PDF taller than the archived grid. The cell-position proof requires a hidden title and fixed row and column extents. New tables hide the name. The reader supports a subset of version-5 single-tile scalar cells, including exact bounded decimals. Cached values do not describe formulas.

## Typed table controls

In the supported 5 × 4 profile, the table model's store (field 4) references a type-2 format list through field 22. For each entry in field 3, field 1 is the document-local ID, field 2 is the usage count and field 6.1 identifies the semantic format. The two observed text and decimal ID assignments are (1, 2) and (2, 1). Boolean remains at ID 3. The writer binds these by semantic code, independent of list order.

| Stored kind | Format code | Scalar tag | Style ID | Flags |
|---|---:|---:|---:|---|
| Text | 260 | 3 | 5 | `0x21008` |
| Decimal | 256 | 2 | 1 | `0x3001` |
| Boolean | 1 | 6 | 6 | `0x41002` |

[tables.py](../keynote_lab/tables.py) validates the descriptors against the actual version-5 cell headers, trailing style and format IDs, offsets and usage counts. Registration requires the full grid. New tables can omit unused formats. [table_writer.py](../keynote_lab/table_writer.py) uses the bound IDs and recomputes counts for format and shared string entries. `check --spec` verifies both the encoding and typed values. General inspection remains available for tables outside this profile.

## Write path

[bootstrap.py](../keynote_lab/bootstrap.py) accepts a deliberately narrow, locally generated Basic White control. It checks the role of both empty slides, reads layout names, locates the style sheet, checks the title and bullet stories and discovers support records. The optional table control adds the calculation graph for one known grid. No application resource is downloaded or extracted from the app bundle.

[create.py](../keynote_lab/create.py) removes the setup slide components and old navigator roots, clones local empty shape structure in memory, and allocates new IDs, UUID mappings, styles, native text, vectors and components. The subtitle placeholder supplies empty text-box structure. Images and films are constructed from explicit field encoders. [media.py](../keynote_lab/media.py) describes the actual movie track and payload. The legacy format's SHA-1 file fingerprint is used for compatibility. Verification uses SHA-256. The active show and view point at the new slides. Layout, theme, media ownership and cross-component references are registered separately.

[effects.py](../keynote_lab/effects.py) generates transition attributes at slide field 4.2.8, build definitions in field 2 and ordered references in field 43. A build step carries the UUID of its definition. Appear includes a compatibility payload. Build order comes from the ordered steps. Keynote can reorder the definition list during a native save.

[write.py](../keynote_lab/write.py), [adjust.py](../keynote_lab/adjust.py) and [images.py](../keynote_lab/images.py) mutate only recognized targets in a new copy. Writes are staged in the destination directory, re-read, validated and linked into an unused path. [verify.py](../keynote_lab/verify.py) checks structure, references, data ownership and the spec. [compare.py](../keynote_lab/compare.py) can replay operation lists and separately account for observed app normalizations. A valid archive can still have poor layout. Follow [native checks](VERIFY.md).

See [the rights and dependency notice](../NOTICE.md) for background sources. For a new Keynote version, make two disposable controls differing in one setting. Inspect the actual changed fields and dependencies, add narrow checks and repeat the native save and render tests at both sizes.
