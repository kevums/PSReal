"""Bring a finished speech clip to one loudness (v4.94, the console asks with the header X-PSReal-Level: 1).

Cached clips stay as the speech engine made them; only the copy that is sent changes. Loudness is the RMS of the spoken
parts (50 ms blocks within 25 dB of the loudest one). Where the raised clip would pass -1 dBFS, a short gain dip with
10 ms to either side keeps the peak below it; nothing is clipped."""
import array
import io
import math
import sys
import wave

TARGET = -18.0      # dBFS of the spoken parts; the game's own greetings measure -17.4
CEILING = 10 ** (-1 / 20) * 32768
MOST = 12.0         # dB; quieter or louder clips than this are not speech as we know it


def samples_of(clip):
    with wave.open(io.BytesIO(clip)) as reader:
        if (reader.getnchannels(), reader.getsampwidth()) != (1, 2):
            raise ValueError("mono 16-bit speech expected")
        rate = reader.getframerate()
        values = array.array("h")
        values.frombytes(reader.readframes(reader.getnframes()))
    if sys.byteorder != "little":
        values.byteswap()
    return rate, values


def loudness(rate, values):
    """RMS of the spoken blocks in dBFS, None for silence."""
    size = max(1, rate // 20)
    blocks = [sum(v * v for v in values[i:i + size]) / size for i in range(0, len(values) - size + 1, size)]
    top = max(blocks, default=0)
    if top < 32 * 32:   # below -60 dBFS
        return None
    spoken = [b for b in blocks if b > top * 10 ** -2.5]
    return 10 * math.log10(sum(spoken) / len(spoken) / 32768 ** 2)


def level(clip, target=TARGET):
    rate, values = samples_of(clip)
    now = loudness(rate, values)
    if now is None:
        return clip
    gain = 10 ** (max(-MOST, min(MOST, target - now)) / 20)
    size = max(1, rate // 500)      # 2 ms blocks
    need = []
    for i in range(0, len(values), size):
        block = values[i:i + size]
        peak = max(max(block), -min(block)) * gain
        need.append(CEILING / peak if peak > CEILING else 1.0)
    if min(need) < 1.0:
        # Lowest gain within three blocks, then the mean of five: at every block and at the next one's start no more
        # than the block itself needs, so the line between the two values is safe too.
        low = [min(need[max(0, i - 3):i + 4]) for i in range(len(need))]
        soft = []
        for i in range(len(low)):
            around = [low[min(len(low) - 1, max(0, j))] for j in range(i - 2, i + 3)]
            soft.append(gain * sum(around) / 5)
        soft.append(soft[-1])
        for b in range(len(need)):
            first, step = soft[b], (soft[b + 1] - soft[b]) / size
            start = b * size
            for i in range(start, min(start + size, len(values))):
                values[i] = round(values[i] * (first + step * (i - start)))
    else:
        for i, v in enumerate(values):
            values[i] = round(v * gain)
    if sys.byteorder != "little":
        values.byteswap()
    out = io.BytesIO()
    with wave.open(out, "wb") as writer:
        writer.setparams((1, 2, rate, 0, "NONE", ""))
        writer.writeframes(values.tobytes())
    return out.getvalue()


def deliver(clip, wanted):
    """The clip as the console asked for it; as it is when it cannot be measured."""
    if not wanted:
        return clip
    try:
        return level(clip)
    except (ValueError, EOFError, wave.Error):
        return clip
