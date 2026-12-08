# Song Analysis

- Download a song from YouTube or use your own recording.
- Analyze chords and notes with dedicated transcription tools.
- Play proposed chords and notes from the CLI.
- Export audio and MIDI to your DAW.
- Separate stems and individual drum parts.
- Save and browse results locally.

## Quickstart

The supplied Python 3.11 locks target Apple Silicon Macs running macOS 15 or newer. Setup also needs host Python 3.9 or newer as `python3`, `uv`, and FFmpeg on `PATH`. The examples use GNU Make, including the version that ships with macOS developer tools. Install Homebrew separately if you want to use it for the host tools.

```sh
brew install python uv ffmpeg
make setup
```

Run these commands from the checkout. This example generates a short WAV and puts every output in a temporary library.

```sh
demo="$(mktemp -d)"
export SONG_ANALYSIS_LIBRARY="$demo/Song Analysis"
ffmpeg -v error -f lavfi -i 'sine=frequency=120:duration=3' -ac 2 "$demo/example.wav"
make analyze SONG="$demo/example.wav"
make ui-open VIEW=songs
make ui-stop
```

For your own file, use `make analyze SONG='/absolute/path/to/track.wav' START=45 DURATION=30`. The command prints the report and archives a copy of the original recording. Compressed formats that need conversion use FFmpeg with the `libmp3lame` encoder. The browser also needs `ffprobe` to inspect audio and draw waveforms.

## Optional features

| Feature | Setup | Run |
|---|---|---|
| YouTube and YouTube Music | Install Node 22+ or Deno 2.3+ on `PATH`. The basic environment already contains yt-dlp and its EJS dependency. | `make analyze SONG='https://www.youtube.com/watch?v=VIDEO_ID'` |
| Drum stem and kit parts | `make setup-separation` downloads the pinned fine-tuned Demucs and DrumSep checkpoints. Use `MODE=drums` to prepare Demucs alone. | `make analyze SONG='/path/to/track.wav' MODE=parts` |
| Faster Demucs variant | `make setup-separation MODEL=htdemucs MODE=drums` | `make analyze SONG='/path/to/track.wav' MODE=drums MODEL=htdemucs` |
| Experimental listening | `make setup-listen` installs MLX and fetches a roughly 6.6 GB Qwen snapshot. This mode also needs `ffprobe`. | `make listen SONG='/path/to/track.wav'` |

The Make commands default to 30 seconds and basic mix analysis. Run `python3 scripts/run.py --help` for the analysis CLI and `python3 scripts/run.py listen --help` for listening options such as a custom question or `--tail`. Inference runs locally. Model descriptions and separation labels are estimates.

## Play proposed chords and notes

The optional player needs Apple Silicon macOS 15+, `uv`, and Apple's Swift developer tools (`xcrun swiftc`). It uses the existing system piano bank and downloads no model weights. Basic playback does not require the analysis/separation/listening environments.

```sh
make setup-chords
scripts/chordplay 'Dm7 G7 Cmaj7' --bpm 100 --beats 2 --loop
scripts/chordplay --notes 'D2 F#3 C4' --hold 2
scripts/chordplay 'C/E D7/A Gmaj7' --wav /tmp/chords.wav --midi /tmp/chords.mid --no-play
```

The launcher may be symlinked onto PATH as `chordplay`. Chord symbols print simple example voicings; exact notes, timed JSON and `--input-midi` preserve explicit pitches and event seconds. C4 is MIDI 60. Ctrl+C stops a loop. Source A/B additionally needs FFmpeg/ffprobe:

```sh
scripts/chordplay --events /path/to/notes.json --ab /path/to/source.wav --start 12.4 --duration 8 --ab-wav /tmp/check.wav --no-play
```

Playback helps review a hypothesis; it does not establish that a chord is correct. Key-held durations are replayed without sustain-pedal reconstruction. The native renderer uses an OS-owned DLS bank verified on this Mac; if unavailable, supply a DLS/SF2 file with `--soundbank`. No bank is bundled.

For editable pitches, alternative chord examples and ear-review feedback, build the local review player after `make setup` and `make setup-chords`:

```sh
python3 scripts/run.py preview --config /path/to/preview-config.json --out /tmp/chord-review
python3 scripts/harmony_preview.py --serve /tmp/chord-review --no-open
```

The config schema, timing conventions, generated A/B audio and evidence limits are documented in [harmony playback](references/harmony-preview.md). Exact-note/chord recognition backends remain separate integrations: see [harmony analysis](references/harmony.md).

To keep a review in Sound Library, build it inside your library with `--register`:

```sh
python3 scripts/run.py preview --config /path/to/preview-config.json --out "$HOME/Music/producing/Song Analysis/reviews/my-song" --register
make ui VIEW=chords
```

The **Chord Reviews** tab opens saved players through the same library server. Reviews linked to a song also appear in that song's details. Add `song_id` to each recording in the config to make that link; see [harmony playback](references/harmony-preview.md) for registering an existing player or using a custom library.

## Library and browser

The default archive is `~/Music/producing/Song Analysis`. The full recordings, selected samples, and existing sample packs live in the adjacent `Full Songs`, `Extracted Sounds`, and `packs` directories. Set `SONG_ANALYSIS_LIBRARY` for the CLI and UI together. You can also pass `LIBRARY='/path/to/archive'` to Make or `--library` to each Python entry point. Browser links are local to the computer and the configured library.

Start or refresh the browser with `make ui`, or set `OPEN_UI=1` on a Make run to open it after analysis. The browser binds to `127.0.0.1:8765`. Set `SONG_ANALYSIS_PORT` if another service is using that port. If a browser server is already running for a different library, stop it with `make ui-stop` or choose another port. The first run after upgrading may need the same restart.

The Python environments and DrumSep cache default to `~/.cache/song-analysis`. Override that root with `SONG_ANALYSIS_CACHE`. Hugging Face uses its own cache configuration. The default browser state lives under `~/Library/Caches/song-analysis/sound-library`. A custom cache root or port selects a separate browser state directory.

Old reports, song records, and findings are still readable. The new setup installs into `runtime-v1` inside the cache so an older environment's extra packages stay available. New separation runs use a cache key that identifies the pinned checkpoint, so a previously run stage can be recomputed once after upgrading.

## Use as a Codex skill

Place the checkout in a discoverable skills directory as `song-analysis`. Invoke `$song-analysis` with a file or a supported link. [SKILL.md](SKILL.md) contains the agent workflow. See [harmony analysis](references/harmony.md) and [playback review](references/harmony-preview.md) for note/chord tasks, [library operations](references/library.md) for notes and curated samples, [separation](references/separation.md) for cache behavior, and [listening](references/listening.md) for the audio model’s limits.

## Verify and update

`make smoke` installs all three locked environments in a temporary cache, analyzes generated audio, checks browser playback against a custom library, and exercises the Make listening entry point without model downloads. `make test` and `make test-listening` run the offline suites against an installed environment. `make test-chords` checks chord spelling, exact-event WAV/MIDI exports, A/B spans and muted loop cancellation. `make test-preview` builds/serves a temporary known-note review with no private audio. `make test-ui` checks review registration, song links, playback file delivery and library boundaries using only standard-library Python. The smoke test also installs the chords environment, compiles its renderer and runs the preview, chord and UI suites; optional preview checks require FFmpeg/ffprobe and Swift developer tools. Regenerate a lock using the command in its header and rerun the smoke test when changing dependencies.

## Attribution

See [LICENSE](LICENSE) for the source code’s copyright notice. Setup downloads model weights from upstream. See the model and package sources for their own terms.

- [Demucs package](https://pypi.org/project/demucs/4.1.0/) and the pinned [HTDemucs](https://huggingface.co/adefossez/HTDemucs/tree/cbc8a9b1a87023b7fd74e7b3412e6321c0eab003) and [HTDemucs-ft](https://huggingface.co/adefossez/HTDemucs-ft/tree/d74ac89c3a1e874fc78f152555cf4d8533f06cd4) weights.
- [Neural DrumSep by inagoy](https://github.com/inagoy/drumsep).
- [MLX Audio](https://github.com/Blaizzy/mlx-audio) and the [Qwen2-Audio 4-bit conversion](https://huggingface.co/mlx-community/Qwen2-Audio-7B-Instruct-4bit).

- [jchord](https://github.com/jonathangjertsen/jchord) provides chord spelling; [Mido](https://mido.readthedocs.io/) reads/writes note MIDI.
- [Apple AVAudioUnitSampler](https://developer.apple.com/documentation/avfaudio/avaudiounitsampler) and AVAudioEngine supply native piano rendering.
