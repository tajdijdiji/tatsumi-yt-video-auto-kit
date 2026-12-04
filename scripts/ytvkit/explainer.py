"""台本（script.md）から、顔出しなしの解説動画を作る。

script.md の書き方:
  # 動画のタイトル        ← 最初の場面（タイトル画面）。下にナレーションを書ける
  ## 見出し               ← 1場面 = 1枚のスライド
  - 画面に出す箇条書き     ← 「- 」で始まる行（最大4行）
  ナレーション本文         ← それ以外の行。読み上げ＋字幕になる

声の出し方（--voice）:
  files  自分で録った声（narration/scene01.wav, scene02.wav ...）。いちばんおすすめ
  say    Mac に入っている読み上げ（Kyoko など）。下書き・確認用
  none   声なし（文字数から長さを決める）。台本の流れを見るだけのとき
"""
import os
import re
import shutil
import subprocess

from . import srt as srtmod
from .common import (KitError, ensure_dir, find_font, link_font, probe, resolve, run_ffmpeg, say,
                     write_json, write_text)

THEMES = {
    "light": {"bg": "0xF7F7F2", "fg": "0x1F2933", "accent": "0x2F80ED", "sub": "0x6B7785"},
    "dark": {"bg": "0x14171C", "fg": "0xF2F4F7", "accent": "0xFFC845", "sub": "0x9AA4B2"},
}


def parse_script(text):
    title = None
    scenes = []
    cur = None
    for raw in text.replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        if re.match(r"^<!--.*-->$", line.strip()):
            continue
        if line.startswith("# ") and title is None:
            title = line[2:].strip()
            cur = {"heading": title, "bullets": [], "narration": [], "is_title": True}
            scenes.append(cur)
        elif line.startswith("## "):
            cur = {"heading": line[3:].strip(), "bullets": [], "narration": [], "is_title": False}
            scenes.append(cur)
        elif cur is None:
            continue
        elif re.match(r"^\s*[-・*]\s+", line):
            cur["bullets"].append(re.sub(r"^\s*[-・*]\s+", "", line).strip())
        elif line.strip():
            cur["narration"].append(line.strip())
    scenes = [s for s in scenes if s["narration"] or s["bullets"] or s["is_title"]]
    for s in scenes:
        s["narration"] = "".join(s["narration"])
    if not scenes:
        raise KitError("台本に場面がありません。「# タイトル」と「## 見出し」で書いてください")
    return title or "untitled", scenes


def make_slide(scene, idx, total, out_png, W, H, theme, fontfile, work):
    t = THEMES.get(theme, THEMES["light"])
    vertical = H > W
    f = []

    def text(name, s, size, x, y, color):
        p = os.path.join(work, name)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(s)
        f.append("drawtext=fontfile={}:textfile={}:expansion=none:fontsize={}:fontcolor={}:x={}:y={}".format(
            fontfile, name, int(size), color, x, y))

    pre = "s{:02d}_".format(idx)
    if scene["is_title"]:
        size = int((W * 0.085) if vertical else (H * 0.095))
        lines = srtmod.wrap_jp(scene["heading"], 9 if vertical else 16, 3)
        lh = size * 1.35
        top = H / 2 - lh * len(lines) / 2
        f.append("drawbox=x={}:y={}:w={}:h=10:color={}:t=fill".format(int(W * 0.5 - W * 0.08), int(top - 60), int(W * 0.16), t["accent"]))
        for j, l in enumerate(lines):
            text(pre + "h{}.txt".format(j), l, size, "(w-text_w)/2", int(top + j * lh), t["fg"])
    else:
        hs = int((W * 0.068) if vertical else (H * 0.078))
        x0 = int(W * 0.08)
        y0 = int(H * (0.12 if vertical else 0.13))
        hl = srtmod.wrap_jp(scene["heading"], 13 if vertical else 22, 2)
        f.append("drawbox=x={}:y={}:w=14:h={}:color={}:t=fill".format(x0, y0, int(hs * 1.3 * len(hl) - hs * 0.3), t["accent"]))
        for j, l in enumerate(hl):
            text(pre + "h{}.txt".format(j), l, hs, x0 + 40, int(y0 + j * hs * 1.3), t["fg"])
        bs = int(hs * 0.72)
        by = int(y0 + hs * 1.3 * len(hl) + (H * 0.07))
        row = 0
        for k, b in enumerate(scene["bullets"][:4]):
            bl = srtmod.wrap_jp(b, 15 if vertical else 28, 2)
            f.append("drawbox=x={}:y={}:w={}:h={}:color={}:t=fill".format(
                x0 + 46, int(by + row * bs * 1.45 + bs * 0.35), int(bs * 0.32), int(bs * 0.32), t["accent"]))
            for j, l in enumerate(bl):
                text(pre + "b{}_{}.txt".format(k, j), l, bs, x0 + 46 + int(bs * 0.7), int(by + row * bs * 1.45), t["fg"])
                row += 1
            row += 0.35
    text(pre + "p.txt", "{:02d} / {:02d}".format(idx, total), int(min(W, H) * 0.028),
         "w-text_w-{}".format(int(W * 0.05)), "h-text_h-{}".format(int(H * 0.04)), t["sub"])
    run_ffmpeg(["-f", "lavfi", "-i", "color=c={}:s={}x{}".format(t["bg"], W, H), "-vf", ",".join(f),
                "-frames:v", "1", "-update", "1", out_png], cwd=work, what="スライド{}".format(idx))


def narrate(scene, idx, mode, narr_dir, voice_name, work, rate=None):
    """場面の声ファイルと長さを返す。声が無いときは (None, 長さ)。"""
    if mode == "files":
        for ext in ("wav", "m4a", "mp3", "aiff", "flac"):
            p = os.path.join(narr_dir, "scene{:02d}.{}".format(idx, ext))
            if os.path.isfile(p):
                return p, probe(p)["duration"]
        raise KitError("声のファイルがありません: {}/scene{:02d}.wav（m4a・mp3 も可）".format(narr_dir, idx))
    text = scene["narration"]
    if mode == "say" and text:
        if not shutil.which("say"):
            raise KitError("say コマンドは Mac 専用です。--voice files（自分の声）か --voice none を使ってください")
        tf = os.path.join(work, "n{:02d}.txt".format(idx))
        write_text(tf, text)
        out = os.path.join(work, "n{:02d}.aiff".format(idx))
        cmd = ["say", "-v", voice_name, "-o", out, "-f", tf]
        if rate:
            cmd += ["-r", str(rate)]
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode != 0 or not os.path.isfile(out):
            raise KitError("say が失敗しました（声 {}）。`say -v '?' | grep ja_JP` で使える声を確かめてください。\n{}".format(
                voice_name, p.stderr.strip()))
        return out, probe(out)["duration"]
    # none: 1秒 7 文字の目安
    return None, max(2.5, len(text) / 7.0)


def build_explainer(script_path, out_dir, voice="say", voice_name="Kyoko", narr_dir=None, size=(1920, 1080),
                    theme="light", bgm=None, render_now=True, rate=None, font=None):
    from .render import render
    with open(script_path, encoding="utf-8") as fh:
        title, scenes = parse_script(fh.read())
    out_dir = os.path.abspath(out_dir)
    ensure_dir(out_dir)
    assets = ensure_dir(os.path.join(out_dir, "assets"))
    work = assets
    W, H = size
    fontfile = link_font(find_font(font or os.environ.get("YTV_FONT")), work)
    narr_dir = os.path.abspath(narr_dir) if narr_dir else os.path.join(os.path.dirname(os.path.abspath(script_path)), "narration")
    clips, cues = [], []
    t = 0.0
    fps = 30
    for i, sc in enumerate(scenes, 1):
        png = os.path.join(assets, "slide{:02d}.png".format(i))
        make_slide(sc, i, len(scenes), png, W, H, theme, fontfile, work)
        audio, adur = narrate(sc, i, voice, narr_dir, voice_name, work, rate)
        lead, tail = 0.3, 0.5
        dur = round((adur + lead + tail) * fps) / fps
        clip = {"src": os.path.relpath(png, out_dir), "duration": round(dur, 3)}
        if audio:
            # 頭に少し間をあけた声ファイルを作る
            padded = os.path.join(assets, "voice{:02d}.wav".format(i))
            run_ffmpeg(["-i", audio, "-af", "adelay={}|{},aresample=48000".format(int(lead * 1000), int(lead * 1000)),
                        "-ac", "2", padded], what="声の整え")
            clip["audio"] = os.path.relpath(padded, out_dir)
        clips.append(clip)
        if sc["narration"]:
            cues += srtmod.timed_sentences(sc["narration"], t + lead, t + lead + adur,
                                           width=14 if H > W else 24)
        t += dur
    srt_path = os.path.join(out_dir, "captions.srt")
    write_text(srt_path, srtmod.to_srt(cues))
    safe = re.sub(r"[^\w\-]+", "_", title)[:40].strip("_") or "explainer"
    spec = {
        "_memo": "台本 {} から自動で作った指示書。直して render し直せます".format(os.path.basename(script_path)),
        "output": "{}.mp4".format(safe),
        "size": [W, H], "fps": fps, "layout": "fit",
        "clips": clips,
        "captions": {"srt": "captions.srt", "timeline": "output", "style": "box"},
        # タイトル画面と文字が重ならないよう、2枚目のスライドからサムネを作る
        "thumbnail": {"at": round(clips[0]["duration"] + 0.5, 2) if len(clips) > 1 else 0.5, "text": title},
    }
    if font:
        spec["font"] = font
    if bgm:
        spec["bgm"] = {"src": os.path.abspath(bgm), "volume": 0.1, "duck": True}
    spec_path = os.path.join(out_dir, "edit.json")
    write_json(spec_path, spec)
    say("台本 → {} 場面・予定 {:.1f} 秒・字幕 {} 個\n指示書: {}".format(len(scenes), t, len(cues), spec_path))
    if render_now:
        return render(spec_path)
    return True, spec_path, None
