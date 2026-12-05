"""受話器を置いたあとの音を録音から切る（12/5：置いたあとの声が入って送られた）。"""

import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path
from unittest import mock

from app import audio, config

RATE = 16000


def make_wav(path, seconds):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"\x01\x00" * int(seconds * RATE))


def length(path):
    with wave.open(str(path), "rb") as r:
        return r.getnframes() / r.getframerate()


class CutWavTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.wav = Path(self.dir.name) / "voice.wav"

    def tearDown(self):
        self.dir.cleanup()

    def test_cuts_tail(self):
        make_wav(self.wav, 3.0)
        self.assertAlmostEqual(audio.cut_wav(self.wav, 1.5), 1.5, places=3)
        self.assertAlmostEqual(length(self.wav), 1.5, places=3)

    def test_longer_than_recording_keeps_all(self):
        make_wav(self.wav, 1.0)
        self.assertAlmostEqual(audio.cut_wav(self.wav, 5.0), 1.0, places=3)
        self.assertAlmostEqual(length(self.wav), 1.0, places=3)

    def test_wrong_header_length(self):
        """arecord を止めたとき、見出しの長さが書き直されていない WAV（実機で 67108秒と出た）。"""
        make_wav(self.wav, 3.0)
        raw = bytearray(self.wav.read_bytes())
        raw[40:44] = (0x7FFFFFFF).to_bytes(4, "little")  # data の長さを最大に
        self.wav.write_bytes(bytes(raw))
        with self.assertLogs(audio.log, "INFO") as logs:
            self.assertAlmostEqual(audio.cut_wav(self.wav, 1.5), 1.5, places=3)
        self.assertIn("3.0秒 → 1.5秒", logs.output[0])
        self.assertAlmostEqual(length(self.wav), 1.5, places=3)

    def test_negative_keeps_nothing(self):
        make_wav(self.wav, 1.0)
        self.assertEqual(audio.cut_wav(self.wav, -0.5), 0)
        self.assertEqual(length(self.wav), 0)


class FakeArecord:
    """arecord の代わり。止められたら（SIGINT）、録った長さの WAV を書く。"""

    def __init__(self, path, seconds):
        self.path, self.seconds, self.returncode = path, seconds, None

    def poll(self):
        return self.returncode

    def send_signal(self, sig):
        make_wav(self.path, self.seconds)
        self.returncode = 0

    def wait(self, timeout=None):
        return self.returncode


class RecordCutTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.wav = Path(self.dir.name) / "voice.wav"
        self.a = audio.Audio.__new__(audio.Audio)  # 音のファイルを作らずに使う
        self.a.handset_rec = "default"

    def tearDown(self):
        self.dir.cleanup()

    def record(self, seconds, placed_offset):
        """録音を始めてすぐ受話器を置いたことにする。録音 seconds 秒・置いた瞬間は始まりから placed_offset 秒。"""
        stop = threading.Event()
        stop.set()
        start = time.monotonic()
        with mock.patch.object(audio.subprocess, "Popen", return_value=FakeArecord(self.wav, seconds)), \
                mock.patch.object(audio.time, "monotonic", return_value=start):
            return self.a.record(self.wav, stop, limit=60, placed_at=lambda: start + placed_offset)

    def test_cuts_after_placed(self):
        self.assertEqual(self.record(seconds=3.0, placed_offset=2.0), "hangup")
        self.assertAlmostEqual(length(self.wav), 2.0 - config.HOOK_CUT_MARGIN_SECONDS, places=3)

    def test_nothing_left_is_empty(self):
        self.assertEqual(self.record(seconds=1.0, placed_offset=0.2), "empty")


if __name__ == "__main__":
    unittest.main()
