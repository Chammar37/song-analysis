---
name: song-analysis
description: Analyze music from local audio or a YouTube link. Use for groove, arrangement, rhythm measurements, drum separation, sample selection, and choosing evidence-based note and chord transcription workflows. Saves recordings, reports, and reviewed findings in a local library.
---

# Song Analysis

Use the bundled analyzer to gather evidence for the user's musical question. Choose the shortest passage that contains the material they care about. Begin with about 30 seconds when no useful timestamp is known.

## Run the appropriate mode

Run commands from the directory containing this file. See [README.md](README.md) for supported platforms and host tools.

- **Mix analysis** measures tempo candidates, spectral onsets, and changes in energy. Run `make setup` once, then `make analyze SONG='URL or absolute file' START=60 DURATION=30`. Use the report's measured claims and timestamped listening examples.
- **Drum separation** uses Demucs to estimate a drum stem, with optional DrumSep for kick, snare, cymbals, and toms. Run `make setup-separation` once, then add `MODE=drums` or `MODE=parts` to analysis. See [separation.md](references/separation.md) for model choice, hardware, cache behavior, and recovery.
- **Experimental local listening** supplies the recording to a local audio-language model for questions about instrumentation, arrangement, texture, and repeated figures. Read [listening.md](references/listening.md) before running it. Use `--monophonic` only for a source known to contain one note at a time. The model's prose is an unverified interpretation. Corroborate important claims with measurements or audition.
- **Chords, bass, and played notes** require dedicated transcription or chord-recognition tools. Read [harmony.md](references/harmony.md) before choosing a backend. The mix analyzer and listening model do not supply verified harmony. Return timed note evidence and chord candidates, with unresolved passages identified. For easy audition, use the lightweight `chordplay` CLI or interactive A/B player described in [harmony-preview.md](references/harmony-preview.md).

The analysis CLI accepts local files and single-video YouTube or YouTube Music URLs. Use the integrated downloader for a provided link. Diagnose download or dependency errors using the reported details, then offer an accessible local recording if extraction is still blocked. The listening CLI expects a local file. Reuse the preserved recording when one exists.

## Inspect and discuss

Read `Results.md` when present, then `analysis.md` and `analysis.json`. Identify whether measurements describe the full mix or the estimated drums. Use `onsets.csv` for event timings and `timeline.csv` for raw two-second energy summaries. The `*-focus.wav` files are frequency listening aids. The `excerpts/` folder contains short examples with up to 120 ms of lead-in before each detected event.

Keep measured facts, audition observations, user reports, model interpretations, and unresolved hypotheses distinct. Spectral changes do not establish instrument identity. Tempo candidates can reflect subdivisions or half/double time. The analyzer does not confirm swing, transcribe drum patterns, or identify exact samples, instruments, chords, or key. Mix metrics use mono audio at 22.05 kHz. Stereo stems at 44.1 kHz can contain bleed and distorted hits. Apply window offsets before quoting model timestamps.

Audition relevant clips if the current environment supports it. Only claim to have heard audio you actually auditioned. Offer the relevant clips with absolute file links or chat audio players, and organize the discussion around the user's musical question.

## Archive and browse

Use the configured archive for related work. The default is `~/Music/producing/Song Analysis`, with `SONG_ANALYSIS_LIBRARY` available to both CLI and UI. Read the library index and the song's `findings.md` before reanalyzing. After discussing a song, save substantive reviewed findings with timestamps, evidence type, and relevant report paths. Append traceable corrections and avoid duplicate notes. See [library.md](references/library.md).

Keep automatic transient examples with their reports. When the user selects an excerpt to keep, use `save-sample` with the actual source interval and evidence. Use `Unsorted` when identity is uncertain. Save processing, bleed, and other uncertainties in the sidecar. Preserve the recording and its earlier runs.

Use `make ui` when useful to the user's workflow. It starts or refreshes the local browser and prints its URL. Use `VIEW=songs SONG_ID=… SECTION=notes` for a song, `VIEW=stems SONG_ID=…` for separation, or `UI_FILE='/absolute/path/to/export.wav'` for a curated sample. Obtain song IDs from `song.json` and use the configured library when opening the UI. Share the relevant local link with the user.

Keep reusable chord players in the library and register them for the **Chord Reviews** tab (`make ui VIEW=chords`). Include the archived `song_id` when known so the song's details link to its review. See [harmony-preview.md](references/harmony-preview.md) for `--register` and linking existing players; registration reuses their audio without rerunning transcription.
