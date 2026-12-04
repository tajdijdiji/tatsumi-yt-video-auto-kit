"""納品前の点検。人に渡す前・投稿前に必ず通す。

NG（直すまで渡さない）と 注意（人が判断する）を分けて出します。
終了コード: 0 = NG なし / 2 = NG あり
"""
import json
import os
import re
import time

from .common import ffmpeg_stderr, fmt_sec, measure, probe, say, write_text

SAFE_TAGS = {"major_brand", "minor_version", "compatible_brands", "encoder", "duration"}


def loudness(path, target=-14.0):
    err = ffmpeg_stderr(["-i", path, "-vn", "-af",
                         "loudnorm=I={}:TP=-1.5:LRA=11:print_format=json".format(target), "-f", "null", "-"])
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", err, re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
        return {"I": float(d["input_i"]), "TP": float(d["input_tp"]), "LRA": float(d["input_lra"])}
    except (ValueError, KeyError):
        return None


def black_parts(path, min_d=1.0):
    err = ffmpeg_stderr(["-i", path, "-an", "-vf", "blackdetect=d={}:pix_th=0.10".format(min_d), "-f", "null", "-"])
    return [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", err)]


def silent_parts(path, min_d=3.0):
    err = ffmpeg_stderr(["-i", path, "-vn", "-af", "silencedetect=noise=-50dB:d={}".format(min_d), "-f", "null", "-"])
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", err)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", err)]
    return list(zip(starts, ends + [None] * (len(starts) - len(ends))))


def qc_image(path):
    info = probe(path)
    ng, warn = [], []
    size = info["size_bytes"]
    if size > 2 * 1024 * 1024:
        warn.append("2MB を超えています（{:.1f}MB）。スマホからは上げられません（上限は端末で違う。公式ヘルプで確認）".format(size / 1048576))
    if (info["width"] or 0) < 640:
        ng.append("横幅が 640px 未満です（{}px）".format(info["width"]))
    if info["width"] and info["height"] and abs(info["width"] / info["height"] - 16 / 9) > 0.02:
        warn.append("16:9 ではありません（{}x{}）。動画と同じ 16:9 が無難です".format(info["width"], info["height"]))
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".gif"):
        ng.append("形式 {} は使えません（JPG / GIF / PNG）".format(ext))
    rows = ["- 画像: {}x{} / {:.0f}KB".format(info["width"], info["height"], size / 1024)]
    return ng, warn, rows


def qc_video(path, expect=None, target=-14.0):
    ng, warn, rows = [], [], []
    m = measure(path)
    info = m["info"]
    vertical = (info["height"] or 0) > (info["width"] or 0)
    rows.append("- 画面: {}x{} / {}fps / {:.1f}MB".format(
        info["width"], info["height"], info["fps"], info["size_bytes"] / 1048576))
    rows.append("- 長さ: 全体 {} / 映像 {} / 音声 {}".format(
        fmt_sec(m["container"]), fmt_sec(m["video"]), fmt_sec(m["audio"])))
    if not info["has_video"]:
        ng.append("映像がありません")
    if not info["has_audio"]:
        ng.append("音声がありません（無音の動画にする場合も、無音の音声トラックを入れるのが安全）")
    if m["video"] and m["audio"] and abs(m["video"] - m["audio"]) > 0.15:
        ng.append("映像と音声の長さが {:.2f} 秒ずれています".format(abs(m["video"] - m["audio"])))
    if expect is not None and m["container"] is not None and abs(m["container"] - expect) > 0.15:
        ng.append("予定 {} と実物 {} が合いません".format(fmt_sec(expect), fmt_sec(m["container"])))
    if vertical and m["container"] and m["container"] > 180:
        warn.append("縦長で {:.0f} 秒あります。ショートは 3 分以内（公式ヘルプ answer/15424877。変わることがあるので投稿前に確認）".format(m["container"]))
    if info["has_audio"]:
        ld = loudness(path, target)
        if ld:
            rows.append("- 音量: {:.1f} LUFS（目標 {}）/ ピーク {:.1f} dBTP / 幅 {:.1f} LU".format(ld["I"], target, ld["TP"], ld["LRA"]))
            if ld["TP"] > -0.1:
                ng.append("音が割れている可能性（ピーク {:.1f} dBTP）。loudnorm を入れて書き出し直す".format(ld["TP"]))
            if abs(ld["I"] - target) > 2.5:
                warn.append("音量が目標から {:+.1f} LU 離れています".format(ld["I"] - target))
        for s, e in silent_parts(path):
            warn.append("3秒以上の無音: {}〜{}".format(fmt_sec(s), fmt_sec(e) if e else "最後"))
    for s, e in black_parts(path):
        warn.append("1秒以上の真っ黒な画面: {}〜{}".format(fmt_sec(s), fmt_sec(e)))
    extra = [t for t in info["tags"] if t not in SAFE_TAGS]
    if extra:
        warn.append("メタデータが残っています: {}（撮影場所・日時などが入っていないか確認。render で書き出すと消えます）".format(", ".join(extra)))
    return ng, warn, rows


def run_qc(path, expect=None, target=-14.0, report=None):
    path = os.path.abspath(path)
    is_img = os.path.splitext(path)[1].lower() in (".jpg", ".jpeg", ".png", ".gif", ".webp")
    ng, warn, rows = qc_image(path) if is_img else qc_video(path, expect, target)
    lines = ["# 点検レポート", "", "- ファイル: {}".format(path),
             "- 測った時刻: {}".format(time.strftime("%Y-%m-%d %H:%M:%S")),
             "- 判定: **{}**".format("OK" if not ng else "NG（{} 件）".format(len(ng))), ""] + rows
    lines += ["", "## NG（直すまで渡さない）", ""] + (["- " + x for x in ng] or ["- なし"])
    lines += ["", "## 注意（人が判断する）", ""] + (["- " + x for x in warn] or ["- なし"])
    lines += ["", "## 機械では分からないこと", "",
              "- 字幕の誤字・言い間違い", "- 他人の映像・音楽・画像が入っていないか",
              "- 実在の人に見える合成（声・顔）がある場合、YouTube の「改変・合成コンテンツ」の開示が要るか"]
    text = "\n".join(lines) + "\n"
    report = report or os.path.splitext(path)[0] + "_qc.md"
    write_text(report, text)
    say(text)
    say("レポート: {}".format(report))
    return not ng
