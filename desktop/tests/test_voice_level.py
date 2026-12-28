import array
import io
import math
import random
import sys
import unittest
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from voice_level import CEILING, deliver, level, loudness, samples_of


def clip(values, rate=16000):
    out = io.BytesIO()
    with wave.open(out, "wb") as writer:
        writer.setparams((1, 2, rate, 0, "NONE", ""))
        writer.writeframes(array.array("h", values).tobytes())
    return out.getvalue()


def speech(amplitude, seconds=2, crest=1.0, seed=1):
    dice = random.Random(seed)
    values = []
    for i in range(16000 * seconds):
        syllable = max(0.0, math.sin(2 * math.pi * 3 * i / 16000))
        spike = crest if i % 1600 < 8 else 1.0
        value = amplitude * syllable * spike * (math.sin(2 * math.pi * 170 * i / 16000) + 0.2 * dice.uniform(-1, 1))
        values.append(int(max(-32768, min(32767, value))))
    return clip(values)


class LevelTests(unittest.TestCase):
    def test_quiet_and_loud_speech_arrive_at_one_loudness(self):
        for amplitude in (2600, 4000, 9000, 16000):
            original = speech(amplitude)
            result = level(original)
            self.assertEqual(len(result), len(original))
            self.assertAlmostEqual(loudness(*samples_of(result)), -18.0, delta=0.6)

    def test_peaks_stay_below_the_ceiling(self):
        result = samples_of(level(speech(1500, crest=12)))[1]
        self.assertLessEqual(max(max(result), -min(result)), CEILING + 1)

    def test_silence_odd_clips_and_the_switch(self):
        silence = clip([0] * 8000)
        self.assertEqual(level(silence), silence)
        self.assertEqual(level(clip([])), clip([]))
        self.assertEqual(len(level(clip([9000] * 333))), len(clip([0] * 333)))
        original = speech(3000)
        self.assertEqual(deliver(original, False), original)
        self.assertNotEqual(deliver(original, True), original)
        self.assertEqual(deliver(b"not a recording", True), b"not a recording")


if __name__ == "__main__":
    unittest.main()
