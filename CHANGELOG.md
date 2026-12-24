# Changelog

All notable changes to Convolvger will be documented in this file.

The project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Experimental Google AI Mode import from a share link with a configured
  browser helper, the bookmarklet, or saved HTML. Keeps tables, lists,
  headings, inline code and grouped citations.
- Claude and Gemini exports place numbered citations beside the text they cite.
- Perplexity capture accepts `/session/` links as well as `/search/` links.
- ChatGPT imports read public share JSON, render widgets and keep extra
  message metadata, including the model name, in the JSON archive.
- Python 3.15 is supported and checked in CI. The test suite passes on
  CPython 3.15.2 on Linux and on Windows

### Fixed

- Code examples no longer hide citations in the prose that follows.
- ChatGPT reports content it cannot display, including unfamiliar text parts.
- Invalid capture ports give a usage error instead of a traceback.

### Security

- The development lock moves certifi to 2026.11.20, which drops the emSign
  root certificates whose intermediate keys were compromised
  (GHSA-6q48-6c7w-9gw2). Convolvger declares no certifi bound, so an install
  that picks up a current certifi already has the fix

## [0.7.0] - 2026-10-15

### Added

- Perplexity shared threads (`https://www.perplexity.ai/search/ID`), captured
  from the browser as Claude's are: asked by this tool, the page and the data
  behind it answer with a Cloudflare challenge. The bookmarklet asks for the
  thread exactly as the page does, measured from a signed-out browser with no
  cookie or token. The answer is assembled from the text pieces Perplexity
  splits it into, and its citations are read from the results Perplexity marks
  as cited, by their own number. Only the first page of a thread is read, up to
  twenty turns; a longer thread is reported as continuing. An image inside an
  answer is kept and reported as unmodelled. The sharer's name, username, id and
  profile image are kept in the JSON archive and never rendered

### Changed

- The bookmarklet captures Perplexity as well as Claude. Each provider that is
  captured rather than fetched now declares where its share pages are and where
  their data is, and the bookmarklet tries each in turn
- The README is rewritten for the current set of providers, commands and
  outputs. It no longer claims that `export` prints the address a Claude
  snapshot can be saved from, which it did not do
- A message now lists the sources it cites. Under each DeepSeek, Qwen, Grok and
  Kimi answer that cites search results, a numbered **Sources** list links each
  one by its title, and the citation in the text reads `[1]`, `[2]`, counted in
  the order the answer first cites each source. Before, the markers were
  removed and no source reached the Markdown. Only cited results are listed:
  in the real shares measured, 49 of 152 results carried were cited. Uncited
  results stay in the JSON archive, which keeps everything as served. Kimi's
  text is left as served, since its citations sit beside the text. Grok
  numbers by page, since two of its cards were measured linking one page
- Archive schema version 4: a message records its citations. This version
  reads versions 2, 3 and 4. Convolvger 0.6 refuses a version 4 archive with a
  message naming the version, rather than reading it

- Kimi's and Qwen's reasoning is shown in the Markdown as reasoning, a labelled
  quote set apart from the answer, as ChatGPT's thoughts already were, instead
  of being kept only in the JSON and reported as unmodelled. A Kimi thought's
  content is the text and its summary the label; each Qwen title and thought
  pair becomes one block. It is read only in the shape measured in real
  shares, and anything else is kept and reported as before. A Qwen share whose
  only unmodelled content was its reasoning now exits 0, and `verify` calls it
  faithful. Grok's reasoning trace is still kept and reported: its steps mix in
  searches and tool calls, and its shape has been seen in one conversation

### Fixed

- A snapshot given with `--from-file` is refused when it is larger than 32 MiB,
  the limit a fetched or captured one is held to. At most one byte past the
  limit is read, so a file of any size is refused without being loaded.
  `verify` is not limited this way: an archive can be larger than the source
  it was made from, and a limit would refuse this tool's own output
- Large payloads are parsed faster and in less memory. The depth check walks
  parsed JSON one level at a time, and lone surrogates are looked for before
  anything is copied rather than by copying everything. A 4 MiB payload of
  small nested lists went from 19 to 26 seconds and 584 MB to 4 seconds and
  388 MB; the depth check on the real captures measured is five times faster

## [0.6.1] - 2026-10-13

### Fixed

- A malformed ChatGPT page is refused with an error instead of a traceback:
  an object key that is not an index reference, a chain of references
  deeper than the stack, and a leading line nested deeper than the stack
- A code block holding a line of three or more backticks no longer ends its
  fence early in the Markdown export. The fence is one backtick longer than
  the longest run in the code
- A title with line breaks stays one heading in the Markdown export; the JSON
  keeps the title as served. A blank title gets the placeholder
- Capturing refuses a snapshot whose URL no provider handles, and keeps
  waiting. A page on any site passes the origin check for its own URL, so
  such a post was accepted and the command then failed
- Capturing refuses a content type that is not a string instead of printing
  a traceback, and drops a connection that sends nothing once the wait's
  deadline passes rather than waiting on it
- Telling citation markers from code no longer slows with the square of the
  number of code spans: a text of 32,000 stray backticks took 9.7 seconds
  where it was measured, and now takes hundredths of a second
- A fetched response over 32 MiB is refused, the number a captured snapshot
  was already limited to. The size is counted after decompression
- A share id is escaped into the API URL once. DeepSeek, Qwen and Grok
  escaped an id still in its percent-encoded form from the link, so an escape
  such as `%2F` was sent as `%252F`. Real ids seen carry no escapes
- A code block whose language holds a backtick is fenced with tildes in the
  Markdown export. After backticks such a line opens no fence: the code read as
  prose, and its closing fence opened a code block that swallowed the text
  after it
- `inspect` prints a title with line breaks on one line, as the Markdown
  heading does
- A fetched response refused for its size names the link that was supplied, as
  the other fetch errors do
- JSON nested more than 64 levels deep is refused with an error, wherever it
  is read: every provider's parser, a Gemini frame or payload, a ChatGPT
  payload once decoded, a fetched body and a captured one. Before, a document
  deep enough to exhaust the stack crashed with a traceback while parsing; on
  Python 3.14 with an unlimited stack it was parsed instead, and what happened
  next depended on its shape. Content kept unmodelled and nested deeper than
  the serialiser allows -- 98 levels on Windows, 254 on Linux -- parsed but
  could not be written: a Grok share nested 300 levels deep exported nothing,
  with a traceback. The deepest real share measured nests 24 levels
- A ChatGPT page whose decoded payload would unfold to more than 32 MiB is
  refused, the limit a fetched response already had. The page shares repeated
  values by reference, and whatever writes it out repeats them in full: a 1 kB
  page whose 22 levels each referenced the next twice exported a 742 MB archive,
  peaking at 1.47 GB of memory over 109 seconds, and is now refused in about
  two. Real pages measured decode to less than their own size
- A conversation the serialiser cannot write ends `export` with an error
  instead of a traceback, and no file is written. Sources are already held to
  a depth every platform measured can serialise; this covers a later pydantic
  release lowering that depth
- `verify` refuses an archive nested more than 512 levels deep instead of
  crashing. The limit is above the source limit because an archive's envelope
  adds levels to what it keeps. A value nested to the source limit, added at
  every place in each provider's synthetic share, was exported and read back

### Changed

- The release workflow refuses a tag that does not match the version in
  `pyproject.toml`, and the checks workflow runs with read-only permissions
- The contributing guide lists the format check CI already runs
- `ruff` refuses bidirectional control characters in Python source (PLE2502),
  which can make code read differently from how it runs

### Removed

- The empty `convolvger.storage` package, which nothing used

## [0.6.0] - 2026-09-28

### Added

- DeepSeek, Kimi and Qwen conversations can be archived from a share link.
  Each share page loads its conversation from an endpoint that answered this
  tool's own User-Agent with no cookie or token, so Convolvger asks it
  directly and nothing impersonates a browser. DeepSeek's share page itself
  refused every client tried, with a 403 from its CDN, but the endpoint behind
  it answered; Kimi's is a Connect RPC, called with the share id alone
- DeepSeek's data endpoint was checked against a real browser's own network
  traffic and against `robots.txt` before it was added. The share page's own
  script makes the same call, same-origin and with no cookies; `robots.txt`
  disallows the share page path, `/share/`, not the API path this tool asks
- DeepSeek and Qwen number citations inside the answer text, `[citation:N]`
  and `[[N]]`. A number that resolves to a search result the share carries is
  taken out of the visible text, and the answer as served is kept in the JSON
  beside it; one that resolves to nothing is left and reported. A number
  inside code is content and is never touched, since `x = [[1]]` is a nested
  list. Qwen numbers results straight across every search in an answer, which
  was checked against the labels in its own search output
- An unknown share id is reported as a missing share for all three, although
  DeepSeek and Qwen answer it with a success status and the error in the
  body, as Gemini does. A deleted share was not tried. A share that exists but carries nothing is refused rather than
  exported empty
- The reasoning Kimi and Qwen show beside an answer is kept in the JSON and
  reported as unmodelled content, as Grok's is. DeepSeek's was not seen in a
  share; any fragment of a kind this version does not know is kept and
  reported the same way. Kimi's share names the
  account that shared it and Qwen's carries the sharer's account id; both are
  kept in `provider_metadata`, as Claude's `creator` is, and neither reaches
  Markdown
- A weekly contract check for each, against a throwaway share made for the
  purpose, each in its own job
- A multilingual test corpus: 141 short phrases in 138 languages, written in
  62 scripts, across Asia, Africa, Europe and the Americas, plus Unicode edge
  cases such as emoji sequences, direction marks and decomposed accents. Every
  sample passes through every provider and must reach the Markdown and the
  JSON byte for byte. Message text was already exact in every script tried;
  the corpus is there to keep it that way. It is a broad sample, not complete
  coverage: many languages written in these scripts are absent, and so are
  some scripts in current use. The phrases have not been checked by native
  speakers

### Changed

- A default file name never replaces an existing file. The next free `-2`,
  `-3` is used instead, so exporting the same conversation twice now keeps
  both, for titles in any language, English included. A path chosen with
  `--output` is still written as asked

### Fixed

- A conversation in any language gets a file of its own. The default file
  name was built from `a-z` and `0-9` alone, so a title in Arabic, Chinese,
  Hindi, Russian or any of dozens of other scripts left nothing, every such
  conversation from one provider was named after the provider, and each export
  silently replaced the last. The name now keeps the letters, digits and
  combining marks of any script, and the zero-width joiners some scripts
  spell words with. Punctuation, symbols and emoji become hyphens, which also
  removes characters Windows forbids and the invisible direction controls that
  can make a name display as something it is not. Accented Latin titles keep
  their accents instead of being cut apart at them
- `export -o -` and `inspect` wrote in the system's encoding, which on
  Windows, when output is redirected or piped, cannot represent most of the
  world's scripts, so they failed with a traceback. They now write UTF-8.
  This was reproduced by forcing Windows-1252 on Linux; it has not yet been
  run on Windows, and a PowerShell redirect may still re-encode the output
- `--from-file` and `verify` read a file that begins with a UTF-8, UTF-16 or
  UTF-32 byte-order mark. Notepad can add the first and Windows PowerShell 5.1
  writes the second. A UTF-16 file previously crashed with a traceback. A file
  in a legacy code page is refused with a message saying so, rather than
  guessed at
- Half an emoji no longer crashes an export. A character outside the basic
  plane is escaped in JSON as two halves, and a reply cut off between them
  leaves one half that cannot be written as UTF-8. It is replaced with U+FFFD
  and recorded under the new finding code `unpaired_surrogate_replaced`, a
  fidelity warning. An export that cannot be written no longer leaves an empty
  file behind

## [0.5.0] - 2026-09-26

### Added

- Grok conversations can be archived from a share link. The page is an
  application shell that loads its conversation as JSON, so Convolvger asks
  that endpoint directly: no browser, no cookie, no token, and this tool's own
  User-Agent. The share id is kept whole whatever its prefix, since what the
  prefix means is Grok's business and a new one should not make a working link
  look foreign
- A Grok answer carries its citations as inline markup that would otherwise
  land in the Markdown as raw tags. Each one whose card the payload carries is
  lifted out of the visible text, and the message exactly as served is kept
  beside it in the JSON, so nothing the provider sent is lost. Markup of any
  other shape is left in the text and flagged, because text this version
  cannot account for should be shown rather than hidden
- Search results, X posts, citation cards, model names and response ids are
  kept in the JSON archive under `provider_metadata`, and none reaches
  Markdown. The payload is keyed, so every field is kept by construction rather
  than enumerated by hand. That includes the sender exactly as served: it
  arrived as `human`, `ASSISTANT` and `assistant` within one conversation, and
  folding it into a role should not erase which casing the provider sent
- The reasoning trace Grok shows beside a thinking answer is kept whole but
  reported as unmodelled content, since its shape has been seen in only one
  conversation. Files and images a response names but does not carry are
  reported as withheld, and nothing is fetched to fill the gap
- A missing Grok share is reported as one, whether the provider says so with a
  404, rejects a malformed id with a 400, or answers 200 with a title and no
  messages. That last case was seen on a real public share, and exporting it
  would have passed an empty conversation off as a real one
- A weekly contract check for Grok, against a share made for the purpose, in
  its own job so a failure names the provider that changed

### Fixed

- A busy capture port is reported on Windows. The listener allowed address
  reuse, which on Linux only skips the wait after a previous run, but on
  Windows lets a second socket bind a port another program is listening on.
  The collision went unreported there, and the test that says so failed on
  native Windows. The test suite now runs on Windows in CI as well as Linux

## [0.4.0] - 2026-09-21

### Added

- Gemini conversations can be archived from a share link. The share page turned
  out to carry no conversation at all: it is an application shell whose only
  prose is Google's own marketing examples, so a text scrape of it returns a
  plausible archive of the wrong conversation. Convolvger asks the endpoint the
  page itself asks, and sends only the one query parameter that proved
  necessary. The build identifier a browser sends is deliberately not pinned,
  since it names a Google build and would rot on their schedule. No cookie is
  sent and no token is needed: the request succeeds with this tool's own
  User-Agent, so nothing impersonates a browser
- All three link forms Google issues are accepted. Two carry the conversation
  id in the path and cost nothing extra; the third is a shortener whose token
  is not the id, and it is resolved from its redirect rather than by
  downloading the page behind it
- A Gemini answer arrives as flat Markdown, and the payload also carries a
  block tree that re-decomposes the same text for the web UI. Every heading,
  bullet and table cell of a real conversation was found present in the flat
  string, so the tree is passed over: nothing is lost by ignoring a second copy
  of content already kept in full. Citations and the searches the model ran are
  a different matter, appearing nowhere in that text, and are preserved in the
  JSON archive. No renderer reads them, so the document a reader sees stays
  clean while the archive stays complete
- A missing Gemini share answers with a success status and a null payload
  rather than an error, so the status code alone cannot tell a deleted
  conversation from a present one. Convolvger reports it as a missing share
  instead of passing an empty conversation off as a real one
- `convolvger --version` reports the installed version, the interpreter, the
  archive schema it writes and the ones it can read, and the providers the
  build supports. Every archive already recorded the version that wrote it
  while nothing let a user ask which version they were running. Nothing is
  fetched to answer: a tool that keeps conversations on your machine has no
  business contacting an index to describe itself, and a test fails the build
  if it tries

### Changed

- The test suite, linting and type checking run on every Python version the
  package claims rather than only the one pinned for development. Two of the
  three advertised versions had never been run
- A scheduled job asks the live provider weekly whether it still serves what
  this version reads. Every other provider test uses a fixture or a mock, so
  all of them would keep passing if the format changed and the failure would
  reach a user before it reached the repository. It is excluded from the
  ordinary suite, so running the tests never depends on a network or on someone
  else's service being up

### Documented

- How to upgrade, which was never written down, and that upgrading is something
  you do rather than something that happens to you

## [0.3.0] - 2026-09-19

### Added

- The Markdown header names what the provider did not serve, rather than only
  counting it. A real Claude capture reported eleven withheld attachments on
  the terminal and in the JSON while the file most people read said nothing
  about them. Findings bearing on completeness are now listed there; findings
  about what this tool could not model stay counted, because they describe the
  extraction rather than the conversation and belong to the archival record.
  Observations of the same thing on different messages are merged and their
  counts summed, since the message id that separates them is not shown in a
  Markdown file and two identical lines read as a duplication bug
- Content whose type this version does not model shows the title and link it
  carried, where it carried them. Claude serves each web result a search
  returned as a block this version has no model for, and the export printed
  eighty-two identical placeholders in place of eighty-two distinct sources.
  No canonical block type was added: Grok's shared pages name the same field
  differently and Gemini's expose nothing comparable, so a model built from
  one provider's shape would be a guess with a schema bump attached. The
  keys are read generically and the complete block stays in the JSON. Nothing
  is fetched to do this

### Changed

- The terminal report prints how many times a collapsed finding was observed.
  One line reading `knowledge preserved verbatim` said the same thing whether
  it happened once or eighty-two times
- Publishing is gated on the test suite running against the tagged commit, and
  the build runs with no credential in scope. A tag can point at any commit,
  so the checks that ran on `main` verified a release only by coincidence

## [0.2.0] - 2026-09-16

### Added

- A finding records `occurrences`, the number of times the same observation was
  made. One decoder can meet the same unmodelled shape dozens of times in a
  single snapshot; collapsing those into one finding with a count keeps the
  report readable without losing how much of it there was
- Claude conversations can be archived. A Claude share page cannot be fetched:
  its conversation loads separately and the service refuses non-browser clients
  whatever headers they send. Rather than impersonate a browser, `--capture` on
  `export` and `inspect` waits for yours, and the new `convolvger bookmarklet`
  command prints the bookmarklet that hands a snapshot over. The listener is on
  loopback, takes one snapshot, and accepts it only when the browser's origin
  matches the address the payload claims. Nothing is impersonated and nothing
  leaves the machine
- Tool calls and tool results are first-class content. A conversation that used
  tools now records each call with its arguments, and whatever result the
  snapshot carried, nested as canonical blocks. The Markdown export states
  plainly when a result was not carried at all, instead of rendering nothing.
  Both previously landed as unrecognised blocks, which made every tool-using
  conversation report a fidelity loss it had not actually suffered

### Changed

- A conversation carries `provider_metadata`, for envelope fields this version
  does not model canonically. Claude's snapshot names the account that shared it
  and says whether the snapshot still matches the conversation it came from; the
  JSON archive keeps all of it and no renderer reads it. Schema 3 was not
  released, so no reader exists that this could break
- Archive schema version 3. An archive written by version 2 still loads: a
  version stays readable for as long as this tool can represent it truthfully,
  and a test reads a real archive produced by 0.1.1 to prove it. Version 1
  remains refused, because its list of warning strings has no honest reading
  here and accepting it reported a clean verdict on a damaged file

## [0.1.1] - 2026-09-12

### Added

- `--from-file` on `inspect` and `export`: parse a saved copy of a share page
  instead of fetching the URL, so a capture can be re-read without asking the
  provider for it again. The URL is still required, since it routes the snapshot
  and records its provenance; no retrieval time is claimed for a saved file

### Fixed

- A deferred turbo-stream slot is now reported as a fidelity loss rather than an
  incomplete snapshot. The stream carries the deferred line and this decoder
  discards it, so the earlier verdict blamed the provider for the decoder's own
  gap
- Install and usage instructions in the README, which were mangled when the
  0.1.0 release metadata was written and so shipped broken to PyPI

## [0.1.0] - 2026-09-12

### Added

- Initial project structure
- Provider-independent CLI foundation
- Initial project documentation
- MIT license
- Canonical conversation model with typed content blocks, preserving
  unrecognised content verbatim rather than dropping it
- ChatGPT provider: share URL detection, snapshot retrieval, turbo-stream
  decoding, and mapping onto the canonical model
- Markdown export with a provenance header reporting every omission
- JSON export (`-f json`): the complete archival record, omitting nothing
  the canonical model holds
- Structured findings with stable codes and note/warning levels, replacing
  free-text extraction warnings
- Integrity aspects: every finding code is mapped to the question it answers
  -- snapshot completeness, modelling fidelity, or neither -- in one total
  table, kept in step with the severity table by a test
- Archive reader that refuses any file whose declared schema version this
  version cannot read, rather than validating it into a false clean verdict
- `convolvger verify PATH`: reports an archive's integrity from the findings
  it already carries, re-fetching and re-parsing nothing
- Continuous integration running the full quality gate on every push and
  pull request
- Packaging metadata for publication: a licence expression, classifiers,
  project URLs, and a `py.typed` marker so type checkers use the annotations
  the package already ships

### Changed

- Archive schema version 2: the envelope's `warnings` list of strings is
  replaced by `findings`. Renaming a field is a breaking change; adding one
  is not
- Archive envelope now preserves fields written by a later version instead
  of rejecting or silently discarding them
- Exit code 2 is now raised only by warning-level findings. Empty messages
  a public snapshot omits by design are recorded as notes and leave the
  exit code at 0
- Quality gate covers tests as well as sources (`mypy src tests`), and is now
  strict rather than nominal: `mypy` runs in strict mode, and `ruff` selects
  import-order, pyupgrade, bugbear, simplify and ruff-specific rules on top of
  its defaults
- A literal object key in a provider payload is recorded as an observation
  rather than a fidelity loss: the decoder returns such a key verbatim, so
  nothing is lost on that branch

### Fixed

- Non-standard JSON constants (`NaN`, `Infinity`) in a provider payload are
  reported instead of becoming `null` unannounced
- A message weight the snapshot never carried no longer warns as an
  unexpected value. An omitted field and an explicit null are different
  things, and the absence is recorded as a note so that a provider dropping
  a field it always sent stays visible
