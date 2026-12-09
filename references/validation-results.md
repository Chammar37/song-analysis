# Measured validation results

Local experiments through December 8, 2026 guide method selection. These are small, task-specific evaluations, not general accuracy promises or calibrated confidence for a new recording. Experimental backend runtimes remain separate from this repository's supported analysis CLI.

## Timed notes and chord labels

Five note-transcription settings and four direct chord recognizers were tested on four earlier scenarios: a bossa keyboard video, a short played figure, a Nord patch recording, and a jazz-ensemble ending. Inputs, timed outputs, failures, separation variants and codec/gain comparisons were retained. These recordings have no independently aligned chord-name reference, so model agreement and stability were not reported as accuracy.

On one 119-second recorded acoustic-piano performance with 600 captured reference MIDI notes, Transkun matched 597 with zero extras at a 50 ms onset tolerance: F1 99.75%. Aria matched 598 with four extras: F1 99.50%. This scores note attacks, not note endings, pedal, sustained voicings or chord roots. The [Saarland Music Data](https://www.audiolabs-erlangen.de/resources/MIR/SMD/midi) performance is a public benchmark; exclusion from every model's training data is unknown. Piano results do not establish performance on electric keyboards or full mixes.

The actual Chordino package was tested separately from the custom chroma baseline. On normalized synthetic controls, its strict root/seventh/bass label score was 100% for seventh chords, 0% for inversions and 100% for staggered bass/shell attacks. These figures describe three constructed fixtures. A correct chord label does not recover the player's exact voicing. Four fresh Logic Chord ID audio-region trials also produced reviewable drafts, with unresolved differences in qualities and boundaries.

## Agreement and assistant corrections

A further test used eight microphone recordings from [GuitarSet v1.1.0](https://zenodo.org/records/3371780): four player-00 recordings for fitting and four player-05 recordings for testing, with shared bossa, jazz, funk and rock exercise families. Five chord engines produced 40 outputs. The dataset's performed labels are semi-automatic, with roots and boundaries informed by lead sheets; they are not independent adjudications of every rootless voicing. Public-benchmark training overlap is unknown.

The fixed target matched root, encoded pitch-class set and bass pitch class, ignoring octave and reducing extended degrees to pitch classes. Equal weighting was applied to recordings, not a claim that adjacent frames are independent examples.

An isotonic correctness estimate was fitted from support by four model families. BTC and ChordNet counted once and abstained as a family when they disagreed. Held-out Brier score worsened from 0.2193 for the naive support baseline to 0.2227 after fitting. Bin-based calibration error improved, illustrating why selecting one favorable calibration metric is insufficient. The fitted rule accepted nothing at the predeclared 0.8 or 0.9 thresholds. It was not promoted or applied to the unlabeled user recordings.

In a separate blinded pilot, the assistant selected retained backend timelines for 28 fixed four-second windows across the four test recordings, changing 11 windows from the SheetSage2 baseline. Decisions were committed before reference scoring. Mean joint-label match decreased by 0.224 percentage points. This single selection pass did not improve the target; it does not reproduce the published LLM ensemble method or establish a general language-model ranking.

Use disagreements to direct audition. These experiments do not support automatically rewriting a chart based on plausibility or attaching correctness percentages to model votes.

## Discovery is different from same-recording retrieval

The earlier MFCC, mean-chroma and MuQ-MuLan tests retrieved four codec-altered copies from a four-item catalog. That checked the retrieval plumbing and did not test cover identification.

A harder test used four fixed queries from [Covers80](https://labrosa.ee.columbia.edu/projects/coversongs/covers80/) against all 80 candidate performances. Each correct candidate was another performance of the same work, with 79 other works as distractors. All inputs used their first 30 seconds, fixed before extraction; this is not the published full-track benchmark protocol.

| Representation | Correct first | Correct in top five |
|---|---:|---:|
| MFCC mean | 0/4 | 0/4 |
| Chroma mean | 0/4 | 0/4 |
| MuQ-MuLan | 0/4 | 3/4 |
| Custom temporal-chroma local alignment | 1/4 | 2/4 |

These results support candidate ranking, not identification from the highest similarity. The four earlier user scenarios were also ranked against this catalog, with no accuracy score because their true identity in it is unknown. Dataset overlap with embedding-model training is unverified. No test identifies the missing bossa backing or establishes a remembered-song match.

## Availability and scope

V2N geometry checks failed on four passages from the one cropped, occluded keyboard video; model inference was not run. They are not four independent camera tests. MuScriptor's engine was tested through the NeuralNote conversion, while the actual NeuralNote GUI/plugin workflow was not evaluated. Hosted alternatives were researched for availability; no paid account, user-audio upload or cloud transcription score is implied.

The supported practical route remains timed note evidence, a separate chord draft, and easy playback review. Keep root interpretation, bass pitch, chord quality and actual note voicing separate. Negative validation results are outcomes to retain, not reasons to relabel agreement as truth.
