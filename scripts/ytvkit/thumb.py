"""サムネ画像を作る（動画の1コマ か 画像 から）。

YouTube のカスタムサムネ（公式ヘルプ「カスタムサムネイルを追加する」answer/72431 を 2026-12 に確認）:
横幅 640px 以上・JPG / GIF / PNG。ファイルの上限は上げる端末で違い、スマホから上げるときは 2MB。
ここでは、どの端末からでも上げられるよう 1280x720 の JPG を 2MB 以下で作ります。
カスタムサムネには、YouTube アカウントの確認（電話番号など）が要ります。
"""
import os
import shutil
import tempfile

from . import srt as srtmod
from .common import KitError, ensure_dir, find_font, link_font, probe, run_ffmpeg, say

LIMIT = 2 * 1024 * 1024
STYLES = {
    # 行ごとの色（交互）, 縁取り
    "yellow": (["white", "0xFFE14D"], "black"),
    "red": (["white", "0xFF3B30"], "black"),
    "white": (["white", "white"], "black"),
}


def make_thumb(src, out, at=1.0, text="", font=None, style="yellow", dim=True):
    info = probe(src)
    ensure_dir(os.path.dirname(os.path.abspath(out)))
    work = tempfile.mkdtemp(prefix="ytv_thumb_")
    try:
        fontname = link_font(find_font(font), work)
        lines = []
        for part in [p for p in text.replace("|", "\n").split("\n") if p.strip()]:
            lines += srtmod.wrap_jp(part.strip(), 9, 3)
        lines = lines[:3]
        size = {0: 0, 1: 150, 2: 128, 3: 104}[len(lines)]
        colors, border = STYLES.get(style, STYLES["yellow"])
        filters = ["scale=1280:720:force_original_aspect_ratio=increase", "crop=1280:720", "setsar=1"]
        if lines and dim:
            filters.append("drawbox=x=0:y=ih*0.42:w=iw:h=ih*0.58:color=black@0.35:t=fill")
        lh = size * 1.18
        top = 720 - 40 - lh * len(lines)
        for j, line in enumerate(lines):
            name = "l{}.txt".format(j)
            with open(os.path.join(work, name), "w", encoding="utf-8") as f:
                f.write(line)
            filters.append(
                "drawtext=fontfile={f}:textfile={t}:expansion=none:fontsize={s}:fontcolor={c}:"
                "borderw={b}:bordercolor={bc}:x=(w-text_w)/2:y={y}".format(
                    f=fontname, t=name, s=size, c=colors[j % 2], b=int(size * 0.09), bc=border, y=int(top + j * lh)))
        vf = ",".join(filters)
        args = []
        if info["is_image"]:
            args += ["-i", os.path.abspath(src)]
        else:
            dur = info["duration"] or 0
            t = min(max(0.0, at), max(0.0, dur - 0.1))
            args += ["-ss", "{:.3f}".format(t), "-i", os.path.abspath(src)]
        tmp = os.path.join(work, "thumb.jpg")
        for q in (2, 3, 5, 8, 12):
            run_ffmpeg(args + ["-vf", vf, "-frames:v", "1", "-q:v", str(q), "-update", "1", tmp], cwd=work, what="サムネ作成")
            if os.path.getsize(tmp) <= LIMIT:
                break
        if os.path.getsize(tmp) > LIMIT:
            raise KitError("サムネが 2MB 以下になりませんでした。元画像を小さくしてやり直してください")
        shutil.move(tmp, out)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    size_kb = os.path.getsize(out) / 1024
    say("サムネ: {}（1280x720 / {:.0f}KB / 2MB 以下）".format(out, size_kb))
    return out
