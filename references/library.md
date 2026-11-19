# Library operations

The analyzer automatically registers the source and archives each successful
run. The helper is `scripts/song_library.py` relative to the skill root and
uses only the Python standard library. Use absolute paths in commands.
`--library '/custom/home'` goes before the subcommand when overriding the root.

The default library is `~/Music/producing/Song Analysis`. Override it with
`SONG_ANALYSIS_LIBRARY` for the archive tools and browser together.

Register/import existing work without recomputing it:

```sh
python3 "$SKILL_DIR/scripts/song_library.py" import '/path/recording.webm' --metadata '/path/recording.source.json' --analysis '/path/report-folder'
```

Repeat `--analysis` for more existing reports. Import copies artifacts and
preserves the originals. It makes a new archive run each time; check existing
runs before importing the same report again. YouTube video IDs identify URL
recordings; local files use SHA-256. Byte-identical files reuse their entry.
Different uploads/encodings are separate entries unless manually reconciled.
The index can be rebuilt from per-song manifests with the `list` subcommand.

Append reviewed findings from a UTF-8 text/Markdown file:

```sh
python3 "$SKILL_DIR/scripts/song_library.py" note '/library/songs/song-folder' '/path/note.md' --kind 'Measured finding'
```

Other kinds: `Listening observation`, `User observation`, `Hypothesis`,
`Correction`. Include evidence, song timestamps, uncertainties, and what is
still unresolved. Preserve user wording when their description matters.

Save a selected existing excerpt:

```sh
python3 "$SKILL_DIR/scripts/song_library.py" save-sample '/library/songs/song-folder' '/path/excerpt.wav' --label 'High Percussion Candidate' --category 'Unsorted' --start 77.701 --end 78.471 --processing '4–10 kHz bandpass; mono 22.05 kHz' --evidence 'analyses/RUN/analysis.json, high example 1; instrument unconfirmed'
```

This copies the provided file; it does not extract a new time range. `--start`
and `--end` document the copied file's actual interval in the original song.
Automatic clips start up to 120 ms before the detected event and end up to
650 ms after it, clipped at the analyzed passage boundaries. Consult onset
CSV precision and actual WAV length when recording exact provenance.
Each saved sample receives a unique archive filename and JSON sidecar, then
a readable export in `Extracted Sounds` beside the archive root. The command
returns the export path. Use `--sounds-root '/absolute/path'` to override that
destination. Existing archive files and previous audio links remain intact.

## Sound library

Supported `--category` values:

- `Drums/Kicks`
- `Drums/Snares & Claps`
- `Drums/Hats & Cymbals`
- `Drums/Percussion`
- `Drums/Breaks & Loops`
- `Bass`
- `Keys & Synths`
- `Guitar & Strings`
- `Vocals`
- `FX & Textures`
- `Unsorted` (default when identity is uncertain)

Only selected excerpts enter this library; full stems and automatic snippets
remain in the archive. Keep purchased/downloaded sample packs in the existing
`packs` folder. Browse primarily by instrument, with descriptive filenames;
do not create parallel genre copies. Every export includes the original
sample metadata, song provenance, archive path and audio checksum in its
adjacent `.wav.json` (or matching format) sidecar. Keep audio and sidecar together.

Export an existing saved sample without making another archive copy:

```sh
python3 "$SKILL_DIR/scripts/song_library.py" export-sample '/library/songs/song-folder' '/library/songs/song-folder/samples/existing.wav' --category 'Drums/Breaks & Loops' --label 'Drum Break' --artist 'Dennis Coffey'
```

`--artist` optionally supplies a shorter display credit; source metadata is
preserved. Names follow `Artist - Song - Description - 01m08s.wav`; fractional
seconds are included when needed. Repeating an export of the same unchanged
archive sample into the same category reuses the existing verified copy.
Different samples with the same readable name receive a suffix; existing
files are never overwritten. To recategorize, move the export and its sidecar
together and update the sidecar's category; retain the archive copy.

Keep findings and references human-readable. The helper does not infer
conclusions or mark listening as performed. A changed recording, another
master or remix should not silently replace the original source.

## Full recordings

Registration automatically exports the complete preserved source to `Full Songs`
beside `Song Analysis`, including when an existing recording is reused.
Readable filenames include artist, title and a short checksum to avoid collisions.
WAV and MP3 sources are copied in their original formats. Other sources are
converted to 320 kbps MP3 using FFmpeg. Original source formats, analysis excerpts and stems stay in the archive.
