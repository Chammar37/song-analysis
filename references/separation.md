# Setup, separation and verification

## Commands

From the directory containing SKILL.md:

```sh
make setup
make setup-separation
make analyze SONG='/absolute/path/song.wav' START=60 DURATION=30 MODE=parts
make analyze SONG='/absolute/path/song.flac' START=30 DURATION=30 MODE=drums MODEL=htdemucs
make analyze SONG='/absolute/path/song.wav' MODE=none
make test
```

From any directory, use `make -C /absolute/path/to/song-analysis ...` or the
dependency-free entry point:

```sh
python3 /absolute/path/to/song-analysis/scripts/run.py 'URL or file' --start 60 --duration 30 --separate parts --model htdemucs_ft
```

`MODE` or `--separate` accepts `none` (default), `drums`, or `parts`.
`MODEL` or `--model` accepts `htdemucs_ft` (default) and `htdemucs` (faster).
`DEVICE` or `--device` accepts `auto` (CUDA, then MPS, then CPU), `cpu`, `mps`, or `cuda`.
`--library` sets the archive home. `--out` must be new or empty. Successful reports are archived.

`make setup` installs the basic environment. `make setup-separation` installs
the separation environment and fetches the selected Demucs model, plus
DrumSep when `MODE=parts`. Use `MODEL=htdemucs MODE=drums` to fetch only
the faster model. Each Python environment is installed from its macOS ARM64
lock. See the [quickstart](../README.md) for prerequisites and cache locations.

## Processing and outputs

The pipeline decodes a stereo 44.1 kHz floating-point passage with two seconds
of context on each available side, then applies shared input attenuation only
when needed for headroom. First-stage Demucs produces drums/bass/vocals/other.
Optional neural DrumSep receives the padded drums and outputs kick, snare,
cymbals and toms. The results are trimmed back to the requested song interval;
near the end of a file, the actual available duration is recorded.

The default separation chain pairs fine-tuned Demucs with neural DrumSep.
The faster HTDemucs variant is available for listening comparisons.

`Results.md` links the preserved float stems and short playback WAVs;
`chat-audio.md` contains ready-to-use absolute-path audio embeds. Present the
relevant embeds in chat: the user's document preview did not show audio
players. `listening.json` records gain changes for the playback copies, which
are not perfectly loudness-matched. `analysis.md` and `analysis.json` now
measure the estimated drums, with original-song timestamps, rather than the
full mix when separation is enabled. The numeric analysis remains mono at
22.05 kHz; source and stem audio remain stereo at 44.1 kHz.

## Reuse and failure recovery

Stages are stored under each song's `separations/`. A cache key includes the
source hash, model/settings, requested interval, padding, device, relevant
package versions, FFmpeg version, pinned Demucs revision and hashes, and worker code hash. Neural DrumSep also includes its
checkpoint SHA-256 and parent drum output hash. Completed stages record file
hashes and are reused only when all files validate. File locks prevent two
processes from building the same stage simultaneously.

Unfinished work and failed attempts remain in uniquely named work folders.
They are never treated as complete. Retry the same command to reuse completed
stages and rerun unfinished ones. Corrupted completed entries are retained as
`*-invalid-*` and replaced with fresh work. Analysis reports get a new folder
on every run, even when expensive separation is reused. Do not delete or
change old findings to repair a cache.

A model/device failure is recorded in `separation.log`; retry with `--device
cpu` when the error actually indicates an accelerator compatibility issue.
Do not call separation artifacts clean originals or confirmed samples.

## Tests and known scope

`make test` runs offline checks for local audio, original-song offsets, URL
validation, file identity, note preservation, sample provenance, stereo and
padding, cache reuse/corruption and interruption recovery. Reference-song
inference and subjective listening comparisons are separate validations.

This release does not search for the cleanest one-shot, infer exact sample
identity, or automatically assign a separation-quality score. Findings are saved by the agent after discussing them;
the numeric script does not invent conclusions from model labels.
