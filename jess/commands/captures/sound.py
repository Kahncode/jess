"""
A recording cut in pieces (tech §6.3), each short enough for a provider to answer in time.

Each cut is in the quietest moment of the piece's last seconds, so between two words, and the pieces follow each other
with nothing left out or said twice. The same recording is always cut the same way: a try goes on where the last ended.
"""

import io
import sys
import wave
from array import array
from collections.abc import Generator, Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import av
from av.error import FFmpegError, InvalidDataError

if TYPE_CHECKING:
    from av.audio.frame import AudioFrame

# What speech models listen at
RATE = 16_000
_WIDTH = 2
# Providers have a minute to answer (OpenRouter), and take less than a second for several of sound
PIECE_SECONDS = 120
# Where a cut is looked for, at the end of a piece: people pause more often than that
SEARCH_SECONDS = 30
# A cut is in the middle of the quietest 300 ms, compared by steps of 20 ms
_STEP = RATE // 50
_QUIET_STEPS = 15


class UnreadableRecordingError(Exception):
    """It holds no sound that can be read."""


def pieces(path: Path, reader: str) -> Generator[tuple[bytes, float]]:
    """
    The recording's sound as WAV files with their lengths in seconds, one at a time: it is never whole in memory.

    `reader`: the only kind of file it is read as. It blocks: take each piece in a thread.
    """
    held, most = bytearray(), PIECE_SECONDS * RATE * _WIDTH
    empty = True
    for sound in _sound(path, reader):
        empty = False
        held += sound
        while len(held) >= most:
            end = _cut(held[:most])
            yield _wav(held[:end])
            del held[:end]
    if empty:
        raise UnreadableRecordingError
    if held:
        yield _wav(held)


def _sound(path: Path, reader: str) -> Iterator[bytes]:
    """The samples as they are read, at one rate and in one channel."""
    resampler = av.AudioResampler(format="s16", layout="mono", rate=RATE)
    try:
        # An open file, so the reader opens nothing else, whatever the file says
        with path.open("rb") as file, av.open(file, "r", format=reader) as container:
            if not container.streams.audio:
                raise UnreadableRecordingError
            for packet in container.demux(container.streams.audio[0]):
                try:
                    frames = packet.decode()
                except InvalidDataError:
                    continue  # a damaged moment: the rest can still be read
                for frame in frames:
                    yield from _samples(resampler, frame)
            yield from _samples(resampler, None)
    except FFmpegError:
        raise UnreadableRecordingError from None


def _samples(resampler: av.AudioResampler, frame: AudioFrame | None) -> Iterator[bytes]:
    for each in resampler.resample(frame):
        if each.samples:
            yield bytes(each.planes[0])[: each.samples * _WIDTH]


def _cut(held: bytearray) -> int:
    """Where to cut, in bytes: the middle of the quietest moment of the last seconds."""
    first = len(held) - SEARCH_SECONDS * RATE * _WIDTH
    samples = array("h", bytes(held[first:]))
    loudness = [sum(map(abs, samples[at : at + _STEP])) for at in range(0, len(samples) - _STEP + 1, _STEP)]
    quietest = min(range(len(loudness) - _QUIET_STEPS + 1), key=lambda at: sum(loudness[at : at + _QUIET_STEPS]))
    return first + (quietest * _STEP + _QUIET_STEPS * _STEP // 2) * _WIDTH


def _wav(samples: bytearray) -> tuple[bytes, float]:
    if sys.byteorder == "big":
        swapped = array("h", bytes(samples))
        swapped.byteswap()
        samples = bytearray(swapped.tobytes())
    file = io.BytesIO()
    with wave.open(file, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(_WIDTH)
        out.setframerate(RATE)
        out.writeframes(samples)
    return file.getvalue(), len(samples) / _WIDTH / RATE
