import io
import math
import struct
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from voice import VoiceEngine, VoiceError, console_wave, game_references, wave_samples, speech_tempo


def recording(rate=16000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", ""))
        wav.writeframes(b"\xff\x1f" * (rate//2))
    return buf.getvalue()


class VoiceTests(unittest.TestCase):
    def test_sample_format(self):
        wav = console_wave(recording(24000))
        self.assertEqual(len(wav), 44 + 16000)
        self.assertEqual(wave_samples(wav, 16, exact_rate=True)[1], b"\xff\x1f"*8000)
        for data in (wav[:-1], wav[:17], b"invalid"):
            with self.assertRaises(VoiceError):
                wave_samples(data, 16)

    def test_tempo_shortens_speech_without_raising_the_pitch(self):
        tone=io.BytesIO()
        with wave.open(tone,'wb') as writer:
            writer.setparams((1,2,16000,0,'NONE',''))
            writer.writeframes(b''.join(struct.pack('<h',round(10000*math.sin(2*math.pi*160*i/16000))) for i in range(32000)))
        original=tone.getvalue()
        self.assertEqual(speech_tempo(original,100),original)
        sped=speech_tempo(original,125)
        _,pcm=wave_samples(sped,3,exact_rate=True)
        values=struct.unpack('<'+'h'*(len(pcm)//2),pcm)
        self.assertEqual(len(values),25600)
        crossings=sum(a<=0<b for a,b in zip(values,values[1:]))
        self.assertAlmostEqual(crossings/1.6,160,delta=4)

    def test_actor_match_and_race_fallback(self):
        def info(**fields):
            subrecords = b"".join(struct.pack("<4sI", k.encode(), len(v)) + v for k, v in fields.items())
            return struct.pack("<4sIII", b"INFO", len(subrecords), 0, 0) + subrecords

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "Sound/Vo/d/m"
            folder.mkdir(parents=True)
            (folder / "Hlo_001.mp3").touch()
            (folder / "unique.mp3").touch()
            (root / "Morrowind.esm").write_bytes(
                info(SNAM=b"Vo\\D\\M\\Hlo_001.mp3", NAME=b"Hello there traveler.")
                + info(ONAM=b"Modded ID", SNAM=b"Vo\\d\\m\\unique.mp3", NAME=b"Welcome to the tradehouse."))
            refs = game_references(tmp)
            self.assertEqual(refs["shared:d/m"][1], "Hello there traveler.")
            self.assertEqual(refs["id:modded id"][0].name, "unique.mp3")
            engine = VoiceEngine(pocket_cli="pocket-tts", data_files=tmp)
            def capture(args, text):
                self.assertEqual(Path(args[args.index("--voice")+1]).name, "unique.mp3")
                Path(args[args.index("--output-path")+1]).write_bytes(recording(24000))
            with patch("voice.run", side_effect=capture):
                self.assertEqual(engine.synthesize(dict(id="Modded ID", race="Dark Elf", sex="male"), "Hello."), recording())

    def test_whisper_empty_result(self):
        def no_speech(args):
            Path(args[-1]).with_suffix(".txt").write_text("[BLANK_AUDIO]", encoding="utf-8")
        with patch("voice.run", side_effect=no_speech), self.assertRaises(VoiceError):
            VoiceEngine("whisper", "model").transcribe(recording())
