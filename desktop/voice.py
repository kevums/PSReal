"""Local speech recognition and NPC voice synthesis for the companion."""

import array
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
from functools import lru_cache
from pathlib import Path


RATE = 16000
RACES = {"argonian": "a", "breton": "b", "dark elf": "d", "high elf": "h", "imperial": "i",
         "khajiit": "k", "nord": "n", "orc": "o", "redguard": "r", "wood elf": "w"}


class VoiceError(RuntimeError):
    pass


def run(args, text=None):
    try:
        return subprocess.run(args, input=text, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              encoding="utf-8", errors="replace", timeout=75, check=True,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                              env=dict(os.environ, PYTHONUTF8="1")).stdout
    except subprocess.CalledProcessError as exc:
        detail = " ".join((exc.stderr or exc.stdout or "").strip().splitlines()[-2:])[:300]
        raise VoiceError(f"{Path(args[0]).name} failed. {detail}") from exc
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise VoiceError(f"Unable to run {Path(args[0]).name}: {exc}") from exc


def wave_samples(data, seconds, exact_rate=False):
    """Accept bounded, complete PCM only. The canonical output format has a 44-byte header."""
    if len(data) > seconds * (RATE if exact_rate else 96000) * 2 + 4096:
        raise VoiceError("Speech recording exceeds the duration limit.")
    try:
        with wave.open(io.BytesIO(data)) as wav:
            rate, frames = wav.getframerate(), wav.getnframes()
            if (not 8000 <= rate <= 96000 or exact_rate and rate != RATE or wav.getsampwidth() != 2
                    or wav.getnchannels() != 1 or not 0 < frames <= seconds * rate):
                raise VoiceError("Expected a bounded mono, signed 16-bit PCM WAV recording.")
            pcm = wav.readframes(frames)
            if len(pcm) != frames * 2:
                raise VoiceError("The speech recording was incomplete.")
    except (EOFError, wave.Error, struct.error) as exc:
        raise VoiceError("Invalid WAV recording.") from exc
    return rate, pcm


def console_wave(data):
    rate, pcm = wave_samples(data, 45)
    if rate != RATE:
        samples = array.array("h", pcm)
        if sys.byteorder != "little":
            samples.byteswap()
        result = array.array("h")
        for i in range(len(samples) * RATE // rate):
            lo, fraction = divmod(i * rate, RATE)
            hi = min(lo + 1, len(samples) - 1)
            result.append(samples[lo] + (samples[hi] - samples[lo]) * fraction // RATE)
        if sys.byteorder != "little":
            result.byteswap()
        pcm = result.tobytes()
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", ""))
        wav.writeframes(pcm)
    return out.getvalue()


def speech_tempo(wav, percent):
    """Shorten speech with overlapping pitch-aligned frames, preserving the console PCM format."""
    if percent == 100:
        return wav
    if not 100 <= percent <= 135:
        raise VoiceError("Speech rate must be between 100 and 135 percent.")
    _, pcm = wave_samples(wav, 45, exact_rate=True)
    samples = array.array("h", pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    hop = RATE // 50
    target = len(samples) * 100 // percent
    if target < 3 * hop:
        return wav
    result = samples[:2*hop]
    for out in range(hop, target-hop, hop):
        center = out*percent//100
        # Match the current waveform before crossfading; keep the input clock independent of each match.
        lo,hi = max(0,center-72), min(len(samples)-2*hop,center+72)
        if hi < lo:
            break
        tail = result[out:out+hop:12]
        def error(pos):
            return sum(abs(a-b) for a,b in zip(tail,samples[pos:pos+hop:12]))
        pos = min(range(lo,hi+1,3),key=error)
        for i in range(hop):
            result[out+i] = ((hop-i)*result[out+i]+i*samples[pos+i])//hop
        result.extend(samples[pos+hop:pos+2*hop])
    # The final partial hop carries the end of the utterance.
    if len(result)<target:
        result.extend(samples[-(target-len(result)):])
    result=result[:target]
    if sys.byteorder != "little":
        result.byteswap()
    out=io.BytesIO()
    with wave.open(out,"wb") as writer:
        writer.setparams((1,2,RATE,0,"NONE",""));writer.writeframes(result.tobytes())
    return out.getvalue()


@lru_cache(maxsize=8)
def decoded_reference(ffmpeg, clip, modified, size):
    """Reuse the bounded mono reference across new lines by the same NPC."""
    with tempfile.TemporaryDirectory() as tmp:
        dest=Path(tmp)/"reference.wav"
        run([ffmpeg,"-nostdin","-v","error","-i",clip,"-ac","1","-ar","16000",
             "-c:a","pcm_s16le","-t","16",dest])
        return dest.read_bytes()


def voice_infos(plugin):
    """Read the native actor, voice filename and matching subtitle of TES3 INFO records."""
    with plugin.open("rb") as stream:
        while header := stream.read(16):
            if len(header) != 16:
                raise VoiceError(f"Incomplete record in {plugin.name}.")
            tag, size = struct.unpack_from("<4sI", header)
            if tag != b"INFO":
                stream.seek(size, 1)
                continue
            if size > 2**20:
                raise VoiceError(f"Oversized dialogue record in {plugin.name}.")
            data, offset, fields = stream.read(size), 0, {}
            while offset < size:
                if offset + 8 > len(data):
                    raise VoiceError(f"Incomplete dialogue record in {plugin.name}.")
                name, count = struct.unpack_from("<4sI", data, offset)
                offset += 8
                if count > len(data) - offset:
                    raise VoiceError(f"Invalid dialogue field in {plugin.name}.")
                if name in (b"ONAM", b"SNAM", b"NAME", b"DELE"):
                    fields[name] = data[offset:offset+count].rstrip(b"\0").decode("cp1252", "replace")
                offset += count
            if fields.get(b"SNAM") and fields.get(b"NAME") and b"DELE" not in fields:
                yield fields.get(b"ONAM", "").casefold(), fields[b"SNAM"].replace("\\", "/").casefold(), fields[b"NAME"]


@lru_cache(maxsize=2)
def game_references(data_files):
    if not data_files:
        raise VoiceError("Select the Morrowind Data Files folder for the NPC voices.")
    root = Path(data_files)
    sound = next((p for p in root.iterdir() if p.name.casefold() == "sound"), None)
    folder = next((p for p in sound.iterdir() if p.name.casefold() == "vo"), None) if sound else None
    if not folder:
        raise VoiceError("The selected folder has no Sound/Vo voice files.")
    clips = {p.relative_to(sound).as_posix().casefold(): p for p in folder.rglob("*")
             if p.suffix.casefold() in (".mp3", ".wav", ".ogg")}
    plugins = {p.name.casefold(): p for p in root.iterdir() if p.suffix.casefold() == ".esm"}
    choices = {}
    for name in ("morrowind.esm", "tribunal.esm", "bloodmoon.esm"):
        if name not in plugins:
            continue
        for actor, filename, transcript in voice_infos(plugins[name]):
            clip = clips.get(filename)
            if not clip:
                continue
            parts = filename.split("/")
            if actor:
                key = "id:" + actor
            elif len(parts) == 4 and clip.stem.casefold().startswith("hlo_"):
                key = f"shared:{parts[1]}/{parts[2]}"
            else:
                continue
            # A full sentence supplies cleaner conditioning than a greeting grunt or a battle cry.
            length = len(transcript.split())
            if length < 3 or length > 32 or "%" in transcript or "[" in transcript:
                continue
            score = (abs(length - 15), filename)
            if key not in choices or score < choices[key][0]:
                choices[key] = (score, clip, transcript)
    return {k: (clip, text) for k, (_, clip, text) in choices.items()}


def _path(base, name):
    if not isinstance(name, str) or not name.strip():
        raise VoiceError("The selected voice map has a missing file path.")
    return (base / Path(name).expanduser()).resolve()


class VoiceEngine:
    def __init__(self, whisper_cli="", whisper_model="", piper_cli="", voice_map="", pocket_cli="", data_files=""):
        self.whisper_cli, self.whisper_model = whisper_cli, whisper_model
        self.piper_cli, self.voice_map = piper_cli, voice_map
        self.pocket_cli, self.data_files = pocket_cli, data_files

    def transcribe(self, wav):
        _, pcm = wave_samples(wav, 16, exact_rate=True)
        if len(pcm) < RATE // 4 or not any(pcm):
            raise VoiceError("No speech was detected.")
        if not self.whisper_cli or not self.whisper_model:
            raise VoiceError("Select whisper-cli and its English speech model.")
        with tempfile.TemporaryDirectory() as tmp:
            source, out = Path(tmp) / "turn.wav", Path(tmp) / "turn"
            source.write_bytes(wav)
            if Path(self.whisper_cli).stem == "sherpa-onnx-offline":
                encoder = Path(self.whisper_model)
                prefix, suffix = encoder.name.split("-encoder", 1) if "-encoder" in encoder.name else ("", "")
                if not prefix or not suffix.endswith(".onnx"):
                    raise VoiceError("Select the Whisper ONNX encoder installed with sherpa-onnx.")
                output = run([self.whisper_cli, f"--whisper-encoder={encoder}",
                    f"--whisper-decoder={encoder.with_name(prefix + '-decoder' + suffix)}",
                    f"--tokens={encoder.with_name(prefix + '-tokens.txt')}", "--num-threads=4", source])
                try:
                    text = str(json.loads(output)["text"]).strip()
                except (KeyError, TypeError, ValueError) as exc:
                    raise VoiceError("The speech recognizer returned an invalid transcript.") from exc
            else:
                run([self.whisper_cli, "-m", self.whisper_model, "-f", source, "-l", "en", "-nt", "-otxt", "-of", out])
                result = out.with_suffix(".txt")
                text = " ".join(result.read_text("utf-8").split()) if result.is_file() else ""
        if not text or text.startswith("[") and text.endswith("]"):
            raise VoiceError("No speech was detected.")
        return text

    def synthesize(self, npc, reply):
        if not isinstance(reply, str) or not 0 < len(reply.strip()) <= 2048:
            raise VoiceError("The NPC reply is empty or too long to speak.")
        try:
            manifest = {}
            base = Path.cwd()
            if self.voice_map:
                mapping = Path(self.voice_map)
                manifest = json.loads(mapping.read_text(encoding="utf-8-sig"))
                base = mapping.resolve().parent
            if not isinstance(manifest, dict):
                raise VoiceError("The voice map must be a JSON object.")
            race = str(npc.get("race", "")).casefold()
            sex = str(npc.get("sex", "")).casefold()
            npc_id = str(npc.get("base_id") or npc.get("id", "")).casefold()
            keys = [f"id:{npc_id}", f"{race}/{sex}", "default"]
            selected = next((manifest[key] for key in keys if key in manifest), {})
            if not isinstance(selected, dict):
                raise VoiceError("Each NPC voice entry must be a JSON object.")
            with tempfile.TemporaryDirectory() as tmp:
                dest = Path(tmp) / "reply.wav"
                if "model" in selected:
                    if not self.piper_cli:
                        raise VoiceError("Select a Piper executable for this NPC voice model.")
                    model = _path(base, selected["model"])
                    args = [self.piper_cli, "-m", model, "-f", dest]
                    if "speaker" in selected:
                        args.extend(["-s", str(int(selected["speaker"]))])
                    run(args, text=reply)
                else:
                    zipvoice = manifest.get("zipvoice")
                    if not self.pocket_cli and not zipvoice:
                        raise VoiceError("Set up the native voices or select an NPC voice map.")
                    if "reference" in selected:
                        clip = _path(base, selected["reference"])
                        transcript = selected.get("transcript", "")
                    else:
                        refs = game_references(self.data_files)
                        shared = "shared:" + RACES.get(race, "?") + "/" + {"male":"m", "female":"f", "m":"m", "f":"f"}.get(sex, "?")
                        reference = refs.get(keys[0]) or refs.get(shared)
                        if not reference:
                            raise VoiceError("This NPC has no installed voice reference. Add one to the voice map.")
                        clip, transcript = reference
                    if not clip.is_file():
                        raise VoiceError("The reference audio file for this NPC is missing.")
                    if zipvoice:
                        self._zipvoice(zipvoice, base, clip, transcript, reply, dest)
                    else:
                        run([self.pocket_cli, "generate", "--voice", clip, "--output-path", dest, "--text", "-"], text=reply)
                if not dest.is_file() or dest.stat().st_size > 9_000_000:
                    raise VoiceError("The speech engine produced no usable audio.")
                return console_wave(dest.read_bytes())
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise VoiceError(f"Could not read the NPC voice settings or audio: {exc}") from exc

    def _zipvoice(self, spec, base, clip, transcript, reply, dest):
        model = _path(base, spec["model_dir"])
        ffmpeg = spec.get("ffmpeg") or shutil.which("ffmpeg") or next((str(p) for p in (
            Path("/opt/homebrew/bin/ffmpeg"), Path("/usr/local/bin/ffmpeg")) if p.is_file()), None)
        source = dest.with_name("reference.wav")
        if clip.suffix.casefold() == ".wav" and transcript:
            source = clip
        elif ffmpeg:
            stat=clip.stat()
            source.write_bytes(decoded_reference(str(ffmpeg),clip,stat.st_mtime_ns,stat.st_size))
        else:
            raise VoiceError("Install FFmpeg for MP3 references, or map a mono PCM WAV and its transcript.")
        transcript = transcript or self.transcribe(source.read_bytes())
        files = {"encoder": "encoder.int8.onnx", "decoder": "decoder.int8.onnx", "data-dir": "espeak-ng-data",
                 "lexicon": "lexicon.txt", "tokens": "tokens.txt", "vocoder": "vocos_24khz.onnx"}
        args = [_path(base, spec["cli"]), *(f"--zipvoice-{key}={model / name}" for key, name in files.items()),
                f"--reference-audio={source}", f"--reference-text={transcript}", "--num-steps=4", "--num-threads=4",
                f"--output-filename={dest}", reply]
        run(args)
