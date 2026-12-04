"""試し用の素材を作る（自分の素材が無くても、全工程を通して試せる）。

作るもの（すべてこのキットで合成。著作権の心配なし）:
  raw/talk.mp4      話している風の動画（Mac は say の声、それ以外は「ピー」音）
  raw/talk.srt      その字幕（元素材の時刻）
  bgm/sample_bgm.wav  テスト用の和音
  se/pop.wav ding.wav whoosh.wav  効果音
  script.md         解説動画の台本の見本
"""
import os
import shutil
import subprocess

from . import srt as srtmod
from .common import KIT_ROOT, ensure_dir, link_font, find_font, probe, run_ffmpeg, say, write_text

PHRASES = [
    "こんにちは。今日は動画編集を自動にする方法を話します。",
    "ポイントは三つです。",
    "一つ目は、無音の部分を自動で詰めることです。",
    "二つ目は、字幕を自動でつけることです。",
    "三つ目は、書き出したあとに長さと音量を点検することです。",
    "では、さっそくやってみましょう。",
]
GAPS = [1.4, 0.9, 2.2, 1.1, 1.6]

SFX = {
    "pop": "aevalsrc='0.6*sin(2*PI*(900-700*t/0.09)*t)*exp(-t*40)':d=0.12",
    "ding": "aevalsrc='0.35*sin(2*PI*1320*t)*exp(-t*6)+0.2*sin(2*PI*1980*t)*exp(-t*8)':d=0.8",
    "whoosh": "anoisesrc=d=0.45:c=pink:a=0.5,afade=t=in:d=0.25,afade=t=out:st=0.25:d=0.2,highpass=f=600",
}


def make_sfx(kind, out):
    ensure_dir(os.path.dirname(os.path.abspath(out)))
    run_ffmpeg(["-f", "lavfi", "-i", SFX[kind], "-ar", "48000", "-ac", "2", out], what="効果音 " + kind)
    return out


def make_sample(dest, use_say=True):
    dest = os.path.abspath(dest)
    raw = ensure_dir(os.path.join(dest, "raw"))
    work = ensure_dir(os.path.join(dest, ".sample_work"))
    have_say = use_say and shutil.which("say") is not None
    parts, cues = [], []
    t = 0.6
    parts.append(("sil", 0.6))
    for i, ph in enumerate(PHRASES):
        if have_say:
            aiff = os.path.join(work, "p{}.aiff".format(i))
            subprocess.run(["say", "-v", "Kyoko", "-o", aiff, ph], check=True)
            d = probe(aiff)["duration"]
            parts.append(("file", aiff))
        else:
            d = max(1.0, len(ph) / 7.0)
            parts.append(("tone", d))
        cues.append({"start": t, "end": t + d, "text": ph})
        t += d
        g = GAPS[i] if i < len(GAPS) else 0.8
        parts.append(("sil", g))
        t += g
    total = t
    # 音をつなぐ
    files = []
    for k, (kind, v) in enumerate(parts):
        p = os.path.join(work, "a{:02d}.wav".format(k))
        if kind == "file":
            run_ffmpeg(["-i", v, "-ar", "48000", "-ac", "2", p])
        elif kind == "tone":
            run_ffmpeg(["-f", "lavfi", "-i", "sine=f=520:d={:.3f}".format(v), "-af", "volume=0.3", "-ar", "48000", "-ac", "2", p])
        else:
            run_ffmpeg(["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "{:.3f}".format(v), p])
        files.append(p)
    lst = os.path.join(work, "list.txt")
    write_text(lst, "".join("file '{}'\n".format(os.path.basename(f)) for f in files))
    voice = os.path.join(work, "voice.wav")
    run_ffmpeg(["-f", "concat", "-safe", "0", "-i", "list.txt", "-c", "copy", voice], cwd=work)
    font = link_font(find_font(), work)
    write_text(os.path.join(work, "label.txt"), "サンプル素材（このキットで合成）")
    run_ffmpeg(["-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d={:.3f}".format(total), "-i", voice,
                "-vf", "drawtext=fontfile={}:textfile=label.txt:expansion=none:fontsize=64:fontcolor=white:"
                       "box=1:boxcolor=black@0.6:boxborderw=20:x=(w-text_w)/2:y=h*0.12".format(font),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "160k", "-shortest", os.path.join(raw, "talk.mp4")], cwd=work, what="サンプル動画")
    write_text(os.path.join(raw, "talk.srt"), srtmod.to_srt(cues))
    # BGM（テスト用の和音。本番では利用条件を確かめた曲を使う）
    bgm = os.path.join(ensure_dir(os.path.join(dest, "bgm")), "sample_bgm.wav")
    run_ffmpeg(["-f", "lavfi", "-i",
                "aevalsrc='0.08*sin(2*PI*220*t)*(0.6+0.4*sin(2*PI*0.5*t))+0.06*sin(2*PI*277.2*t)+0.06*sin(2*PI*329.6*t)':d=20:s=48000",
                "-ac", "2", bgm], what="BGM")
    for k in SFX:
        make_sfx(k, os.path.join(dest, "se", k + ".wav"))
    shutil.copyfile(os.path.join(KIT_ROOT, "examples", "script.example.md"), os.path.join(dest, "script.md"))
    shutil.rmtree(work, ignore_errors=True)
    say("サンプル素材を作りました: {}\n  raw/talk.mp4（{:.1f} 秒・声 {}）/ raw/talk.srt / bgm/ / se/ / script.md".format(
        dest, total, "say" if have_say else "ピー音"))
    return dest
