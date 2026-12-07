# Sign table sources and redistribution terms

**0.2.1 ships without a sign table.** The wheel and sdist exclude the local
compilation and its companion data. CDLI declares no data license for its
reviewed repository, Akkademia's LICENSE and README give conflicting terms,
and individual readings lack source records. CuneiScribe code is licensed
under [Apache-2.0](LICENSE).

Supply a UTF-8 JSON file with a `transliteration_to_unicode` object mapping
readings to glyph strings. Pass its path as `CuneiScribe(mapping_path=...)`
or set `CUNEISCRIBE_MAPPING_PATH` for the CLI, Web demo or Python API.
Translation weights are also supplied by the caller. A verified download
for the TabletCraft paper checkpoint is unavailable.

The TabletCraft manuscript credits ORACC, CDLI and Akkademia for the compiled
table. The maintenance copy (`knowledge/sign_tables/transliteration_mapping.json`)
and the second worktree copy (`cuneiscribe/knowledge/transliteration_mapping.json`)
both have SHA-256 `a23e07858bda89f7ee2764204308b4f5d5755d5152c83dff72b955cb1e39991d`.
Their 14,240 forward keys store only glyph strings. Their 1,779 reverse keys
store lists of readings. The companion `sign_readings.json` also stores only
readings. The dictionaries record sources per lemma. No row-level provenance
links a reading–glyph pair to an upstream file, revision or license.

The source review on 2026-11-30 used archived copies of the two ORACC pages.
The links below identify the original pages. Clearance requires tracing the
included rows to their sources and resolving the applicable terms.
In particular, the available records cannot rule out CDLI rows. If a cleared
table retains ORACC material subject to share-alike or Akkademia material
under its README terms, distribute the table separately under CC BY-SA 3.0 or
a compatible license, with the applicable license text, credits and change
notes. The current compilation has no confirmed redistribution license.

## ORACC project content

ORACC's default is CC BY-SA 3.0. Its reuse page says “The Oracc default license
is the Creative Commons Attribution Share-Alike license”. Some projects have
different terms. Identify the contributing project for each reused set of
rows, credit that project and include its applicable license and attribution
notice. SAAo and RINAP showed CC BY-SA 3.0 in their footers at review. The
ORACC reuse policy was read in the 2026-10-17 snapshot.
[ORACC reuse policy](https://oracc.museum.upenn.edu/doc/help/visitingoracc/reusingoracc/)

## ORACC Sign List

The 2026-07-12 snapshot of the OSL page (formerly OGSL) says the “public OSL github repository is
released under a CC0 licence into the public domain.” Its footer reads
“CC BY-SA The OSL Project”. The reviewed repository had no LICENSE file.
Establish which OSL revision and statement cover any reused rows before
assigning CC0 to them. Record The OSL Project as the source and retain the
applicable statement with the cleared table.
[About OSL](https://oracc.museum.upenn.edu/osl/aboutosl/index.html) · [OSL repository](https://github.com/oracc/osl)

## CDLI

“Text in the pages of CDLI may be freely copied, aggregated and re-used
according to common and fair academic practice”. CDLI requests credit for
large amounts of text and limits image use to noncommercial purposes. The
review found no declared data license in `cdli-gh/data`. Permission for
redistribution of these readings in software remains unclear. Obtain terms
covering that use and carry the agreed CDLI credit and notice, or document
from row-level sources that the candidate contains no CDLI material.
[CDLI terms of use](https://cdli.earth/terms-of-use)

## Akkademia repository

The LICENSE file gives MIT and names “Copyright (c) 2019-2020 Ariel Elazary,
Gai Gutherz”. The README says “This repository is made freely available under
the Attribution-ShareAlike 3.0 Unported (CC BY-SA 3.0) license.” It requests a
citation, identification of changes and the same or a similar license when
redistributing any part of the project. The sign/Unicode file
`cuneiform_to_unicode_fixed.csv` is a possible input. Its use is unverified.
Identify the file and revision, retain the copyright and MIT text where
applicable, and prepare the citation, change notice and share-alike license
text under the README terms. The two statements leave the file's license
unresolved.
[Akkademia LICENSE](https://raw.githubusercontent.com/gaigutherz/Akkademia/master/LICENSE) · [Akkademia README](https://raw.githubusercontent.com/gaigutherz/Akkademia/master/README.md)

## Akkademia paper

The Europe PMC full text (PMC10153418, PNAS Nexus pgad096) identifies the
article license as CC BY 4.0. Its grant covers the paper itself. Permission
for repository data must be established from the applicable data terms.

## Unicode code-point data

Unicode License V3 permits users “to deal in the Data Files or Software
without restriction” and requires the accompanying license notice. If Unicode
Data Files are included, retain Unicode's full copyright and license notice
with those files. This grant concerns the code-point data. The reading assigned
to a code point still needs its own source record.
[Unicode license and notice](https://www.unicode.org/license.txt)
