"""無音を探して「残す区間」の下書き（edit.json）を作る＝ジェットカット。

言い間違い・言い直しは音だけでは分かりません。下書きを文字起こしと並べて、
Claude と人が「切る所・残す所」を決めて直す前提です。
"""
import os
import re

from .common import KitError, ffmpeg_stderr, fmt_sec, probe, say, write_json


def detect_silence(src, noise="-35dB", min_sil=0.6):
    err = ffmpeg_stderr(["-i", src, "-vn", "-af",
                         "silencedetect=noise={}:d={}".format(noise, min_sil), "-f", "null", "-"])
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", err)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", err)]
    sil = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else None
        sil.append((max(0.0, s), e))
    return sil


def keep_ranges(duration, silences, pad=0.12, min_keep=0.3):
    keeps = []
    cur = 0.0
    for s, e in silences:
        if s > cur:
            keeps.append([cur, s])
        cur = e if e is not None else duration
    if cur < duration:
        keeps.append([cur, duration])
    out = []
    for a, b in keeps:
        a, b = max(0.0, a - pad), min(duration, b + pad)
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [[round(a, 3), round(b, 3)] for a, b in out if b - a >= min_keep]


def make_cut_plan(src, out_json, noise="-35dB", min_sil=0.6, pad=0.12, size=None, fps=None):
    info = probe(src)
    if not info["has_audio"]:
        raise KitError("この素材には音声がありません。無音カットは使えません: {}".format(src))
    dur = info["duration"]
    sil = detect_silence(src, noise, min_sil)
    keeps = keep_ranges(dur, sil, pad)
    if not keeps:
        raise KitError("話している区間が見つかりませんでした。--noise を -45dB など小さくして試してください")
    base = os.path.dirname(os.path.abspath(out_json))
    rel = os.path.relpath(os.path.abspath(src), base)
    vertical = (info["height"] or 0) > (info["width"] or 1)
    spec = {
        "_memo": "無音カットの下書き。言い直しは文字起こしと照らして clips を消す/直す。",
        "output": "out/final.mp4",
        "size": size or ([1080, 1920] if vertical else [1920, 1080]),
        "fps": fps or (round(info["fps"]) if info["fps"] else 30),
        "layout": "fit",
        "clips": [{"src": rel, "in": a, "out": b} for a, b in keeps],
    }
    write_json(out_json, spec)
    kept = sum(b - a for a, b in keeps)
    say("元の長さ {} → 残す長さ {}（{:.0f}% 短縮・{} 区間）".format(
        fmt_sec(dur), fmt_sec(kept), 100 * (1 - kept / dur) if dur else 0, len(keeps)))
    say("下書き: {}".format(out_json))
    return spec
