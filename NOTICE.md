# Rights and dependencies

Copyright 2026 John Irvine, to the extent applicable. The project's own source code, skill instructions, documentation, tests, configuration, and example source recipes are available under the [Mozilla Public License, Version 2.0](LICENSE). See the license in the repository root and the notices on individual source files. Files without a comment syntax (including JSON and TSV recipes) are covered by this notice. The MPL does not apply to Apple resources, the standalone rendered workshop preview, or a user's generated presentations or separately supplied media. Those materials have their own applicable rights. The upstream MIT notice below applies only to the upstream reference, not the project's own code.

## What travels with the code

The Python reader and writer, Swift utilities, tests, examples and skill instructions were written for this project. The JSON examples, tabular input and illustration algorithms describe fictional harbor scenes. Swift draws the artwork from geometry and colors and encodes a silent movie locally. The single Slopcore workshop documentation preview is a flattened JPEG of the authors’ original example slide with generated illustrative artwork, provided by the project owner for the README. It embeds no .key archive, theme, or editable resources. There is no bundled presentation, theme, control document, font, stock photograph, movie, PDF, app resource, third-party runtime library or prebuilt executable. The examples are source recipes so you can generate real files with your own installation.

Keynote, macOS, system frameworks, supplied fonts, templates and any stock imagery remain subject to their respective owners' terms. A locally saved blank theme can include embedded example photos, thumbnails and other resources. Completed presentations may retain those resources. Keep seed files and generated examples local. Review applicable licenses and metadata separately before sharing any output. This project has no affiliation with or endorsement from Apple.

The CLI uses Python's standard library. macOS provides Compression for LZFSE and Core Graphics for inspecting single-page PDF inputs. Optional helpers use the local Swift toolchain and Apple frameworks including PDFKit, AppKit, Core Graphics and AVFoundation. No Python package installation or network service is required.

## Reference material

The program implements the file encoding directly. [Protocol Buffers](https://protobuf.dev/programming-guides/encoding/), [Snappy's wire format](https://github.com/google/snappy/blob/main/format_description.txt), [Apple Compression](https://developer.apple.com/documentation/compression/compression_lzfse) and [SheetJS notes](https://github.com/SheetJS/notes/blob/main/iwa/README.md) provided format background. No source library from those projects is included. Historical type names and field hypotheses were cross-checked against [Sean Patrick O'Brien's iWorkFileFormat](https://github.com/obriensp/iWorkFileFormat) and controlled native documents. No schema, mapping file or generated bindings from that repository are distributed. Its notice is reproduced below for attribution and applies to that upstream work only.

```text
The MIT License (MIT)

Copyright (c) 2013 Sean Patrick O'Brien (http://obriensp.com)

Permission is hereby granted, free of charge, to any person obtaining a copy of
this software and associated documentation files (the "Software"), to deal in
the Software without restriction, including without limitation the rights to
use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of
the Software, and to permit persons to whom the Software is furnished to do so,
subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS
FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER
IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN
CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```
