# Chords, bass, and played notes

Use this workflow for a progression, key, voicing, bass line, or notes played in a keyboard video. Identify the requested output first: chord symbols, actual bass pitches, exact voicings, and song identity require different evidence.

## Choose an appropriate engine

Inspect existing reports, installed tools, and the source interval before installing or rerunning anything. Prefer a dedicated note transcriber for exact piano pitches and a chord recognizer for harmonic labels. Preserve their raw outputs separately.

- Piano recordings: Aria-AMT or Transkun are useful note-to-MIDI candidates. Piano specialization does not establish accuracy on electric piano, organ, or a full band.
- Full mixes or electric keyboards: evaluate an instrument-aware transcriber such as MuScriptor. Instrument conditioning can help. Its official distribution requires Hugging Face access and model-license acceptance; check availability before making it a dependency. NeuralNote v2 provides a local AU/standalone interface to MuScriptor.
- Chord labels: use a recognizer with the vocabulary the question needs. ChordMini's local BTC/ChordNet models use 170 classes, including seventh qualities, but do not encode inversions. Basic major/minor classifiers cannot distinguish D7 from Dmaj7. ChordFormer and segment-based recognition are further candidates, subject to weights and runtime availability.
- Logic Chord ID can analyze audio or MIDI regions and provides a useful draft. Record the region's source offset and actual tempo alignment. Active cycle ranges can limit the material transferred to the Chord track.
- Separation is optional. Compare raw audio with the selected stem; stems can erase notes or introduce false attacks. A piano stem is not a left-hand stem.

Primary implementations: [Aria-AMT](https://github.com/EleutherAI/aria-amt), [Transkun](https://github.com/Yujia-Yan/Transkun), [MuScriptor](https://github.com/muscriptor/muscriptor), [NeuralNote](https://github.com/DamRsn/NeuralNote), [ChordMini](https://github.com/ptnghia-j/ChordMini), [ChordFormer](https://github.com/mwaseemrandhawa/ChordFormer).

These transcription and recognition engines are external integrations with their own model access, dependencies, and terms. This repository does not bundle their weights or make exact chord transcription a supported `make analyze` mode. Inspect any local installation and its provenance before reuse; compatibility is not a general accuracy guarantee.

## Interpret evidence over time

Keep original-file seconds as the common clock; account for every crop and model window. Preserve timing and octave in note events. MIDI velocity is not confidence. Never silently fill gaps or drop raw events while cleaning the display.

Combine staggered bass and shell attacks within a harmonic event. Do not interpret every passing melody note or sustained tail as a new chord. Keep played bass, inferred root, and tonal key separate. A rootless dyad can have several harmonic interpretations: F#–C supports both D7 and Ab7 contexts. Report the observed notes even when the chord name remains ambiguous.

Use model agreement to locate review passages, not as a calibrated probability. Teacher/student models and raw/stem runs share errors. Let an LLM compare measured evidence and explain candidates; do not allow music-theory expectations to invent missing pitches. If another pass adds no discriminating evidence, change method or report the specific ambiguity.

## Keyboard video

Calibrate keyboard orientation, visible key geometry, and audio/video synchronization before assigning pitches or hands. Use changes across frames to distinguish contact, key depression, and hovering. Top-view research results do not establish performance on cropped, oblique, occluded phone footage. Hidden keys remain unknown.

## Validate and deliver

Backend execution proves compatibility, not musical accuracy. Evaluate note onsets against aligned reference MIDI and chord names against reviewed annotations. State vocabulary, timing tolerance, coverage, and whether bass/inversions were scored. An upstream development fixture or a synthetic test does not establish performance on the user's recording.

See [measured validation results](validation-results.md) for the tested methods and their limits, including failed confidence calibration, a blinded assistant-selection pilot, and cross-performance retrieval.

Deliver the requested musical result alongside an editable MIDI/CSV or chord timeline, relevant source times, model/version, and concise uncertainty. Separate raw predictions from reviewed corrections. When no trustworthy answer is available, identify the missing evidence and the next useful tool instead of giving another unsupported progression.

## Let the user hear the result

For an audio-derived progression or voicing the user wants to check, provide a click-to-play comparison when practical. Use [harmony-preview.md](harmony-preview.md) for the lightweight `chordplay` CLI or interactive A/B player. Keep original audio, detected-note replay, and simple chord-example voicings labeled separately. Include the generated A/B WAV for a no-setup first listen, and retain MIDI for Logic. Playback and user ear judgments help review hypotheses; they do not replace independently aligned reference evaluation.
