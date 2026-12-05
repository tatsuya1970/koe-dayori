"""faster-whisper で、録音（WAV）を日本語の文字にする。"""

import logging
import threading
import time
import wave
from dataclasses import dataclass

from app import config

log = logging.getLogger(__name__)

_model = None
_lock = threading.Lock()  # 起動時の先読みと、送り係が同時に読み込まないように


@dataclass
class Transcript:
    text: str
    duration: float        # 録音の長さ（秒）
    speech_seconds: float  # 話していた長さ（無音を除く）
    unclear: bool          # 聞き取りにくかったところがある
    elapsed: float         # 文字起こしにかかった秒数


def _get_model():
    """モデルを読み込む（1回だけ）。

    11/7：手元にあるモデルを、Hugging Face に問い合わせずに使う。問い合わせると、
    この Wi-Fi（IPv6 が外に出ない）では数十秒〜5分以上待たされ、8秒の録音の文字起こしに 79.5 秒かかった。
    手元から読めば 1.8 秒。手元にないとき（初めて動かすとき）だけダウンロードする。
    """
    global _model
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel
            started = time.monotonic()
            try:
                _model = WhisperModel(config.WHISPER_MODEL, device="cpu", compute_type="int8",
                                      local_files_only=True)
            except Exception as e:
                log.info("手元に文字起こしのモデルがないので、ダウンロードします（%s）: %s", config.WHISPER_MODEL, e)
                _model = WhisperModel(config.WHISPER_MODEL, device="cpu", compute_type="int8")
            log.info("文字起こしのモデルを読み込みました（%s、%.1f秒）", config.WHISPER_MODEL, time.monotonic() - started)
    return _model


def preload():
    """起動時に裏で読み込んでおき、最初に話した1回目を待たせない。"""
    threading.Thread(target=_get_model, name="stt-preload", daemon=True).start()


TOKENS_PER_SECOND = 12  # 日本語を速く話しても 1 秒あたりこれより少ない（余裕を見た値）
WINDOW_SECONDS = 30      # whisper は 30 秒ずつ区切って文字にする。上限はこの1区切りごとにかかる


def max_tokens(seconds):
    """録音の長さから、1区切りで書き出してよい文字（トークン）の上限を決める。

    12/5：お便りを聞いて置いたときの 2 秒の雑音で、文字起こしが同じ言葉を繰り返し書き続け、
    100 秒たっても終わらなかった（CPU 340%）。長さに見合わないほど書かせない。
    """
    return int(min(seconds, WINDOW_SECONDS) * TOKENS_PER_SECOND) + 16


def _seconds(wav_path):
    with wave.open(str(wav_path), "rb") as r:
        return r.getnframes() / r.getframerate()


def transcribe(wav_path):
    started = time.monotonic()
    segments, info = _get_model().transcribe(
        str(wav_path),
        language="ja",
        vad_filter=True,  # 無音を飛ばす。何も話さず置いたときを見分けるのにも使う
        beam_size=5,
        # 12/5：雑音で空回りしないように。温度を上げてのやり直し（既定は 6 段）と、前の文につられるのを止める
        temperature=0.0,
        condition_on_previous_text=False,
        max_new_tokens=max_tokens(_seconds(wav_path)),
    )
    segments = list(segments)
    for s in segments:  # 12/5：周りの話し声・雑音が文字になった。見分ける手がかりを残す
        log.info("区間 %.1f〜%.1f秒 自信 %.2f 無音らしさ %.2f 圧縮率 %.2f: %s",
                 s.start, s.end, s.avg_logprob, s.no_speech_prob, s.compression_ratio, s.text)

    text = "".join(s.text for s in segments).strip()
    speech = sum(s.end - s.start for s in segments)
    # 自信のない区間（平均の対数確率が低い、または無音らしい）があれば「聞き取りにくい」とする
    unclear = any(s.avg_logprob < -1.0 or s.no_speech_prob > 0.6 for s in segments)

    return Transcript(
        text=text,
        duration=info.duration,
        speech_seconds=speech,
        unclear=unclear,
        elapsed=time.monotonic() - started,
    )
