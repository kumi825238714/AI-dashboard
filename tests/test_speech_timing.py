import base64
import hashlib
import io
import struct
import unittest
import wave
from unittest.mock import patch

from intelligence import speech_timing


class SpeechTimingTests(unittest.TestCase):
    def setUp(self):
        # A fixture waveform checks DSP/container handling, not whether a speaker read the line.
        output = io.BytesIO()
        with wave.open(output, 'wb') as w:
            w.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
            w.writeframes(struct.pack('<hh', -1200, 1200) * 8001)
        self.audio = output.getvalue()
        self.shots = [{'shot_id': 'a', 'narration': '首镜头只演示一步。'}, {'shot_id': 'b', 'narration': ''}]
        self.record = {'shot_id': 'a', 'audio_base64': base64.b64encode(self.audio).decode(),
                       'narration_sha256': hashlib.sha256(self.shots[0]['narration'].encode()).hexdigest()}

    def test_real_frames_round_up_and_text_fingerprint(self):
        result, = speech_timing.measure(self.shots, [self.record])
        self.assertEqual((result['method'],result['duration_ms']),('human_recording',1001))
        self.assertEqual(result['evidence']['frames'],16002)
        self.assertEqual(result['evidence']['audio_sha256'],hashlib.sha256(self.audio).hexdigest())
        for change in ({'shot_id':'b'}, {'narration_sha256':'yesterday'}, {'duration_ms':200}):
            with self.assertRaises(ValueError):
                speech_timing.measure(self.shots, [dict(self.record, **change)])

    def test_incomplete_silent_corrupt_and_duplicate_recordings(self):
        for raw in (self.audio[:-2], self.audio[:44] + b'\0' * (len(self.audio)-44), b'not wave'):
            with self.assertRaises(ValueError):
                speech_timing.measure(self.shots, [dict(self.record,audio_base64=base64.b64encode(raw).decode())])
        with self.assertRaises(ValueError):
            speech_timing.measure(self.shots, [self.record, self.record])
        with self.assertRaises(ValueError):
            speech_timing.measure(self.shots, [])
        self.assertEqual(speech_timing.measure(self.shots[1:]), [])

    def test_missing_voice_requires_a_recording(self):
        with patch('intelligence.speech_timing.subprocess.run',side_effect=FileNotFoundError()):
            with self.assertRaisesRegex(ValueError,'试读'):
                speech_timing.measure(self.shots)
        with self.assertRaisesRegex(ValueError,'控制标记'):
            speech_timing.measure([{'shot_id':'1','narration':'[[rate 500]]'}])
