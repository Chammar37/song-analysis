#!/usr/bin/env python3
"""Offline contract tests. These do not evaluate the neural model's musical accuracy."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from scipy.io import wavfile

import listen_music as listening


class ListeningTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_window_coverage_and_original_offsets(self):
        ranges = list(listening.window_ranges(501, 67, 30, 2))
        self.assertEqual(ranges, [(501, 30), (529, 30), (557, 11)])
        self.assertEqual(ranges[-1][0]+ranges[-1][1], 568)
        tail = list(listening.window_ranges(0, 30.2, 30, 0))
        self.assertGreaterEqual(tail[-1][1], .5)
        self.assertAlmostEqual(sum(tail[-1]), 30.2)
        for args in [(0, 4, 2, 2), (float('nan'), 4, 30, 2), (-1, 4, 30, 2), (0, 0, 30, 2), (0, 4, 2, 1.99)]:
            with self.assertRaises(ValueError):
                list(listening.window_ranges(*args))

    def test_quiet_intervals_and_antiphase(self):
        t = np.arange(listening.SR*3)/listening.SR
        left = .2*np.sin(2*np.pi*440*t)
        audio = np.stack([left, -left], axis=1)
        measured, _ = listening.measurements(audio, 100)
        self.assertGreater(measured['rms_dbfs'], -20)
        self.assertEqual(measured['quiet_intervals'], [])
        audio[listening.SR:round(1.6*listening.SR)] = 0
        measured, _ = listening.measurements(audio, 100)
        self.assertEqual(measured['quiet_intervals'], [{'start_seconds': 101., 'end_seconds': 101.6}])

    def test_decoder_preserves_stereo_and_trims_end(self):
        t = np.arange(listening.SR*3)/listening.SR
        source = self.root/'source.wav'
        wavfile.write(source, listening.SR, np.stack([.2*np.sin(300*t), .1*np.sin(500*t)], axis=1).astype('float32'))
        decoded = listening.decode_stereo(source, 2, 5)
        self.assertEqual(decoded.shape, (listening.SR, 2))
        self.assertFalse(np.allclose(decoded[:, 0], decoded[:, 1]))

    def test_monophonic_pitch_recovers_known_notes_with_offsets(self):
        t = np.arange(listening.SR)/listening.SR
        tones = [.15*np.sin(2*np.pi*hz*t) for hz in [261.6256, 246.9417, 207.6523]]
        signal = np.concatenate(tones)
        audio = np.stack([signal, signal], axis=1).astype('float32')
        summary, rows = listening.monophonic_pitch(audio, 40)
        self.assertEqual([x['note'] for x in summary['pitch_segments']], ['C4', 'B3', 'G#3'])
        self.assertGreaterEqual(summary['pitch_segments'][0]['start_seconds'], 40)
        self.assertLessEqual(summary['pitch_segments'][-1]['end_seconds'], 43)
        self.assertGreater(len(rows), 200)

    def test_model_call_receives_audio_and_retains_uncertainty(self):
        class FakeModel:
            def generate(self, path, **kwargs):
                self.path = path
                self.kwargs = kwargs
                return SimpleNamespace(text='<think>private reasoning</think>Repeated keyboard tones.',
                                       generation_tokens=8, total_time=.5)
        model = FakeModel()
        response = listening.interpret(model, self.root/'excerpt.wav', 'What repeats?', 512)
        self.assertEqual(model.path, str(self.root/'excerpt.wav'))
        self.assertEqual(model.kwargs['temperature'], 0)
        self.assertEqual(response['text'], 'Repeated keyboard tones.')
        self.assertFalse(response['verified_transcription'])
        self.assertIn('relative', response['timestamp_basis'])
        self.assertEqual(listening.clean_response('<think>unfinished reasoning'), '')

    def test_local_loader_sets_offline_flags(self):
        with patch('mlx_audio.stt.utils.load_model') as load:
            listening.load_local_model({'path': str(self.root)})
            load.assert_called_once_with(self.root, strict=True)
        self.assertEqual(listening.os.environ['HF_HUB_OFFLINE'], '1')
        self.assertEqual(listening.os.environ['TRANSFORMERS_OFFLINE'], '1')

    def test_silent_cli_skips_model_and_preserves_existing_report(self):
        source = self.root/'silence.wav'
        wavfile.write(source, listening.SR, np.zeros((listening.SR*2, 2), dtype='float32'))
        record = {'repo': listening.MODEL_REPO, 'revision': listening.MODEL_REVISION}
        out = self.root/'result'
        argv = [str(source), '--library', str(self.root/'library'), '--out', str(out)]
        with patch.object(listening, 'model_record', return_value=record), \
                patch.object(listening, 'package_versions', return_value={}), \
                patch.object(listening, 'load_local_model') as model:
            listening.main(argv)
            model.assert_not_called()
            report = json.loads((out/'listening.json').read_text())
            self.assertEqual(report['status'], 'complete')
            self.assertFalse(report['direct_assistant_audition'])
            self.assertNotIn('interpretation', report['windows'][0])
            before = (out/'listening.json').read_bytes()
            with self.assertRaises(SystemExit):
                listening.main(argv)
            self.assertEqual(before, (out/'listening.json').read_bytes())

    def test_model_failure_keeps_partial_evidence(self):
        source = self.root/'tone.wav'
        t = np.arange(listening.SR*2)/listening.SR
        wavfile.write(source, listening.SR, np.stack([.1*np.sin(440*t)]*2, axis=1).astype('float32'))
        out = self.root/'result'
        with patch.object(listening, 'model_record', return_value={'repo': 'test', 'revision': 'test'}), \
                patch.object(listening, 'package_versions', return_value={}), \
                patch.object(listening, 'load_local_model', side_effect=RuntimeError('fixture failure')):
            with self.assertRaises(SystemExit):
                listening.main([str(source), '--library', str(self.root/'library'), '--out', str(out)])
        report = json.loads((out/'listening.json').read_text())
        self.assertEqual(report['status'], 'partial')
        self.assertIn('fixture failure', report['windows'][0]['error'])
        self.assertTrue((out/'excerpt-001.wav').is_file())
        self.assertTrue((out/'evidence-001.png').is_file())


if __name__ == '__main__':
    unittest.main()
