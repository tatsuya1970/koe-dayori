"""録音の声の大きさ（dBFS）を測る。

12/5：スピーカーフォンは部屋じゅうの音を拾う。コワーキングスペースで、何も話さず置いたのに
周りの話し声が文字になり、【至急】で送られた。手元で話した声と、離れた人の声を大きさで見分けるために測る。
"""

import array
import math
import wave

FRAME_SECONDS = 0.1
TOP_RATIO = 0.1  # 大きいほうから 1 割の区切りの平均。話した部分の大きさの目安


def loudness(wav_path):
    """0.1 秒ごとの大きさ（dBFS）のうち、大きいほう 1 割の平均（小数1桁）。音がなければ -90。

    読めない WAV のときは None（大きさで判断しない）。
    """
    try:
        with wave.open(str(wav_path), "rb") as r:
            if r.getsampwidth() != 2:
                return None
            step = max(1, int(r.getframerate() * FRAME_SECONDS)) * r.getnchannels()
            samples = array.array("h", r.readframes(r.getnframes()))
    except (OSError, EOFError, wave.Error):
        return None
    levels = []
    for i in range(0, len(samples) - step + 1, step):
        chunk = samples[i:i + step]
        rms = math.sqrt(sum(x * x for x in chunk) / step)
        levels.append(20 * math.log10(rms / 32768) if rms > 0 else -90.0)
    if not levels:
        return -90.0
    levels.sort(reverse=True)
    top = levels[:max(1, int(len(levels) * TOP_RATIO))]
    return round(sum(top) / len(top), 1)
