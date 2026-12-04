"""文字起こし → .srt（手元のパソコンで動く faster-whisper を使う。追加の料金なし）。

入れ方: python3 -m pip install -r requirements-whisper.txt
初回はモデルを自動でダウンロードします（small で数百MB）。
入っていないとき・試すだけのときは --dry-run（見本の字幕を書き出す）を使えます。
"""
import os
import shutil
import time

from . import srt as srtmod
from .common import KIT_ROOT, KitError, say, write_text


def transcribe(src, out_srt, model="small", language="ja", prompt=None, width=24, dry_run=False):
    if dry_run:
        sample = os.path.join(KIT_ROOT, "examples", "captions.example.srt")
        shutil.copyfile(sample, out_srt)
        say("dry-run: 見本の字幕を書き出しました（本物の文字起こしではありません）: {}".format(out_srt))
        return out_srt
    try:
        from faster_whisper import WhisperModel  # noqa
    except ImportError:
        raise KitError(
            "faster-whisper が入っていません。次を実行してから、もう一度どうぞ:\n"
            "  python3 -m pip install -r {}\n"
            "（試すだけなら --dry-run を付けると見本の字幕で先へ進めます）".format(
                os.path.join(KIT_ROOT, "requirements-whisper.txt")))
    if not os.path.isfile(src):
        raise KitError("ファイルがありません: {}".format(src))
    t0 = time.time()
    say("文字起こし中（モデル {}）… 初回はモデルのダウンロードがあります".format(model))
    m = WhisperModel(model, device="auto", compute_type="int8")
    segments, info = m.transcribe(src, language=language, vad_filter=True, initial_prompt=prompt)
    cues = [{"start": s.start, "end": s.end, "text": s.text.strip()} for s in segments if s.text.strip()]
    cues = srtmod.fix_cues(cues, width=width)
    write_text(out_srt, srtmod.to_srt(cues))
    say("字幕 {} 個を書き出しました（{:.0f} 秒）: {}".format(len(cues), time.time() - t0, out_srt))
    say("※ 固有名詞・数字・専門用語は誤りやすいので、必ず人か caption-proofreader が見直してください")
    return out_srt
