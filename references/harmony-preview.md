# Hear and review a proposed progression

Playback is an ear aid, not a correctness score. Keep source audio, timed detected notes, and example voicings derived from chord symbols separate. A chord name does not establish the original voicing, bass, or hand assignment. Preserve raw predictions when the user edits an example.

## Quick CLI

From the checkout, install the small optional runtime and compile the native Mac piano renderer:

```sh
make setup-chords
scripts/chordplay 'Dm7 G7 Cmaj7' --bpm 100 --beats 2 --loop
scripts/chordplay --notes 'D2 F#3 C4' --hold 2
scripts/chordplay --events /absolute/events.json --wav /absolute/preview.wav --midi /absolute/preview.mid --no-play
scripts/chordplay --events /absolute/events.json --ab /absolute/source.wav --start 12.4 --duration 8 --ab-wav /absolute/compare.wav --no-play
```

The launcher can be symlinked onto PATH as `chordplay`; it resolves the checkout location. `python3 scripts/run.py chords ...` is equivalent. Setup needs `uv` and Apple's `xcrun swiftc` developer tools, targets Apple Silicon macOS 15+, and installs a hash-locked Python 3.11 environment in the configured cache. It does not download models or piano banks. FFmpeg/ffprobe are used for source A/B, not basic piano playback.

The player reuses jchord for spelling and prints the pitches it will play. Symbol mode uses simple example voicings and honors slash basses. `--notes`, `--events`, and `--input-midi` preserve explicit pitches and timing instead of adding missing chord tones. C4 is MIDI 60. A JSON input may be a list or `{"events":[{"start":0,"end":0.8,"pitch":"D2"}]}`; events can also supply a simultaneous `notes` array plus `duration`. All event times are seconds.

For an easy chat answer, use `--no-play` and return the WAV as a native audio player. The user need not use Terminal. `--json` saves resolved events and renderer/level provenance. `--force` permits replacement of explicitly named existing outputs. `--loop` stops with Ctrl+C. MIDI import/export is note-only: sustain-pedal messages are not reconstructed, and all notes use piano.

Source `--start` uses decoded-audio seconds, with container PTS reset before cropping. Candidate events begin at excerpt zero; `--duration` defines the common span. Add any source/video offset separately when discussing video times. A/B contains original → 0.35-second gap → proposed notes, with preview-only level matching. It performs no pitch shifting or time fitting. Standalone WAVs use constant-gain level adjustment and a short release tail; MIDI velocities remain retained. See `scripts/chordplay --help` for controls.

## Interactive review

Use the browser player when editable pitches, alternative buttons, or saved user ear judgments help. It includes Original, Detected notes, Low notes, A/B, chord examples, Strudel snippets, and separate MIDI downloads. Low notes means pitches below C4, not an inferred left hand or chord root.

```sh
make setup
make setup-chords
python3 scripts/run.py preview --config /absolute/preview-config.json --out /absolute/player
python3 scripts/harmony_preview.py --serve /absolute/player --port 8782 --no-open
```

Build uses the analysis environment's NumPy/SciPy, the chords runtime, and FFmpeg. It uses the same native Mac piano; no separate SoundFont or private research directory is required. `--soundfont` optionally supplies a DLS/SF2 bank. Serving an already built player needs only host Python's standard library and binds to localhost. Omit `--no-open` for a user-launched command that opens a browser; use the printed URL if the preferred port is occupied.

### Open reviews from Sound Library

Build inside the configured archive and add `--register` to show each recording in **Chord Reviews**. Set each recording's optional `song_id` to its archived `song.json` ID to also add a link in the song inspector.

```sh
python3 scripts/run.py preview --config /absolute/preview-config.json --out /absolute/library/reviews/take --register --library /absolute/library
python3 scripts/library_ui.py start --view chords --library /absolute/library
```

An existing player can be linked without rendering or transcribing again:

```sh
python3 scripts/library_ui.py register-review --preview /absolute/library/reviews/take --recording take --song SONG_ID --library /absolute/library
```

`--recording` selects an ID from the preview's `build-config.json`. Omit it to register every recording; `--song` and `--title` require a single recording. Both commands honor `SONG_ANALYSIS_LIBRARY` when `--library` is omitted. Refresh an already open library after registration. Restart the library server once after upgrading to this feature.

The registry lives in `chord-reviews/` under the archive and stores relative paths to built players. Keep the player inside the archive; moving the whole archive preserves its links. Missing players are omitted on refresh. Sound Library serves the review's audio, piano samples and MIDI on its own port, with links back to the library and source song, so no separate review server is required. A registered page focuses on its selected recording. Ear judgments from a standalone player's different browser origin remain there; export them before retiring that origin if needed.

The config contains a nonempty `recordings` array. Each recording needs a simple `id`, `title`, `subtitle`, `audio`, and `notes` path. MIDI or timed-note JSON is accepted. Paths may be absolute or relative to the config file.

For example, with source and predictions next to the config:

```json
{"recordings":[{
  "id":"take", "title":"Keyboard take", "subtitle":"Unverified note/chord draft",
  "audio":"source.wav", "notes":"predicted.mid", "chords":"chords.lab"
}]}
```

Optional fields:

- `song_id`: archived song ID for linking a registered review to its source song.
- `chords`: LAB rows `start end label`, such as `0 1.3 G:maj7`.
- `reference`: independently captured/reviewed reference MIDI, not another model's guess.
- `alternatives`: label-to-label map, e.g. `{"F#:hdim7":"F#:7"}`; identify competing model evidence versus hypotheses merely offered for audition.
- `passages`: `[start,end]` windows; defaults to ten-second windows.
- `source_offset`: original-file/video offset of excerpt zero.
- `note_method`: short provenance and material limits displayed in the player.

Audio, notes, reference and LAB clocks must share excerpt zero. Correct offsets before building: the helper does not transcribe, align, infer tempo, or verify chord names. Browser chord examples use deliberately simple root-position voicings; inversion suffixes are not reproduced. Unknown qualities fail clearly. Piano replays use fixed preview velocity and key-held durations; source timbre, pedal resonance and performance dynamics are not reconstructed.

## Deliver and correct

Verify A/B and any alternatives, then share the local URL or `original-then-detected-notes.wav` for a no-setup first listen. When the first recording has chord labels, `original-then-chord-examples.wav` uses the same layout for the simple chord examples. These browser-build files use a 0.45-second comparison gap. Preserve the source clock and identify which rendition follows the original.

The browser exports detected-note MIDI and generic chord-example MIDI separately. Strudel snippets use explicit note names/octaves, avoiding automatic voicing choices when checking pitches. Ear judgments are stored locally and can be cleared/exported. Save user-confirmed corrections with times and evidence type; a “sounds right” judgment is a user observation, not reference accuracy. Never validate original harmony solely by re-transcribing a synthesized hypothesis. Keep audio local unless external processing is authorized.
