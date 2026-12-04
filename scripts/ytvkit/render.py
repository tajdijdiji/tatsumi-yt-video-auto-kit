"""編集指示書（edit.json）どおりに書き出す。

流れ: 点検 → 区間ごとに切り出し（映像と音を別ファイル・フレーム単位で長さをそろえる）
      → つなぐ → 字幕・テロップ・見出し → BGM（声で自動的に下げる）・効果音 → 音量そろえ
      → メタデータ削除 → 予定と実物の長さを照合 → レポート
"""
import os
import shutil
import time

from . import srt as srtmod
from .common import (KitError, ensure_dir, filter_script_args, find_font, fmt_sec, link_font,
                     measure, probe, read_json, resolve, run_ffmpeg, say, write_text)

LAYOUTS = ("fit", "fill", "blur")
TELOP_STYLES = ("accent", "box", "lower", "center")


# ---------------------------------------------------------------- 点検

def load_and_check(spec_path):
    """指示書を読み、問題を (errors, warnings) で返す。clips に計算済みの値を足す。"""
    spec = read_json(spec_path)
    base = os.path.dirname(os.path.abspath(spec_path))
    errors, warnings = [], []
    size = spec.get("size", [1920, 1080])
    fps = float(spec.get("fps", 30))
    if not (isinstance(size, list) and len(size) == 2 and all(isinstance(x, int) and x > 0 and x % 2 == 0 for x in size)):
        errors.append('size は [横, 縦] の偶数で書きます（例 [1920, 1080] / ショートは [1080, 1920]）')
        size = [1920, 1080]
    layout = spec.get("layout", "fit")
    if layout not in LAYOUTS:
        errors.append("layout は {} のどれかです（いまは {}）".format(" / ".join(LAYOUTS), layout))
    clips = spec.get("clips") or []
    if not clips:
        errors.append("clips が空です。最低1つの区間が要ります")
    probes = {}
    total = 0.0
    for i, c in enumerate(clips, 1):
        src = resolve(base, c.get("src"))
        if not src or not os.path.isfile(src):
            errors.append("clips[{}] の素材がありません: {}".format(i, c.get("src")))
            continue
        if src not in probes:
            probes[src] = probe(src)
        p = probes[src]
        c["_src_abs"] = src
        c["_probe"] = p
        if p["is_image"]:
            dur = float(c.get("duration", 0))
            if dur <= 0:
                errors.append("clips[{}] は画像なので duration（秒）が要ります".format(i))
                continue
            c["_in"] = 0.0
        else:
            a = float(c.get("in", 0))
            b = float(c.get("out", p["duration"] or 0))
            if b <= a:
                errors.append("clips[{}] の out({}) が in({}) 以下です".format(i, b, a))
                continue
            if p["duration"] and b > p["duration"] + 0.05:
                errors.append("clips[{}] の out({:.2f}) が素材の長さ({:.2f})を超えています".format(i, b, p["duration"]))
                continue
            dur = b - a
            c["_in"] = a
        frames = max(1, int(round(dur * fps)))
        c["_frames"] = frames
        c["_dur"] = frames / fps
        if c["_dur"] < 0.2:
            warnings.append("clips[{}] が {:.2f} 秒しかありません（ちらつきの原因）".format(i, c["_dur"]))
        if c.get("audio"):
            ap = resolve(base, c["audio"])
            if not os.path.isfile(ap):
                errors.append("clips[{}] の audio がありません: {}".format(i, c["audio"]))
            c["_audio_abs"] = ap
        total += c["_dur"]
    spec["_total"] = total

    cap = spec.get("captions")
    if cap:
        p = resolve(base, cap.get("srt"))
        if not p or not os.path.isfile(p):
            errors.append("captions.srt がありません: {}".format(cap.get("srt")))
        elif cap.get("timeline", "output") not in ("output", "source"):
            errors.append('captions.timeline は "output"（つないだ後の時刻）か "source"（元素材の時刻）です')
    for i, t in enumerate(spec.get("telops") or [], 1):
        if not t.get("text"):
            errors.append("telops[{}] に text がありません".format(i))
        s, e = float(t.get("start", 0)), float(t.get("end", 0))
        if e <= s:
            errors.append("telops[{}] の end が start 以下です".format(i))
        if total and s >= total:
            errors.append("telops[{}] の start({}) が動画の長さ({:.2f})を超えています".format(i, s, total))
        if t.get("style", "accent") not in TELOP_STYLES:
            errors.append("telops[{}] の style は {} のどれかです".format(i, " / ".join(TELOP_STYLES)))
    bgm = spec.get("bgm")
    if bgm:
        p = resolve(base, bgm.get("src"))
        if not p or not os.path.isfile(p):
            errors.append("bgm.src がありません: {}".format(bgm.get("src")))
        v = float(bgm.get("volume", 0.12))
        if v > 0.4:
            warnings.append("bgm.volume={} は大きめです。声が聞き取りにくくなります（目安 0.08〜0.2）".format(v))
    for i, s in enumerate(spec.get("sfx") or [], 1):
        p = resolve(base, s.get("src"))
        if not p or not os.path.isfile(p):
            errors.append("sfx[{}] がありません: {}".format(i, s.get("src")))
        if total and float(s.get("at", 0)) >= total:
            errors.append("sfx[{}] の at が動画の長さを超えています".format(i))
    if not spec.get("output"):
        errors.append('output（書き出し先。例 "out/final.mp4"）がありません')
    return spec, base, errors, warnings


# ---------------------------------------------------------------- 文字の重ね

class TextLayer:
    """drawtext の行を集める。文字はファイル経由で渡す（記号の書き換え不要）。"""

    def __init__(self, work, fontname):
        self.work = work
        self.font = fontname
        self.items = []
        self.n = 0

    def add(self, text, size, x, y, color="white", border=0, border_color="black",
            box=None, start=None, end=None):
        self.n += 1
        name = "t{:04d}.txt".format(self.n)
        with open(os.path.join(self.work, name), "w", encoding="utf-8") as f:
            f.write(text)
        parts = ["fontfile={}".format(self.font), "textfile={}".format(name), "expansion=none",
                 "fontsize={}".format(int(size)), "fontcolor={}".format(color),
                 "x={}".format(x), "y={}".format(y)]
        if border:
            parts += ["borderw={}".format(int(border)), "bordercolor={}".format(border_color)]
        if box:
            parts += ["box=1", "boxcolor={}".format(box), "boxborderw={}".format(int(size * 0.28))]
        if start is not None:
            parts.append("enable='between(t,{:.3f},{:.3f})'".format(start, end))
        self.items.append("drawtext=" + ":".join(parts))


def caption_defaults(W, H):
    vertical = H > W
    size = int(round((W * 0.062) if vertical else (H * 0.052)))
    width = 14 if vertical else 24
    return size, width


def add_captions(layer, cues, W, H, cap):
    size_d, _ = caption_defaults(W, H)
    size = int(cap.get("size", size_d))
    style = cap.get("style", "white")
    lh = size * 1.32
    vertical = H > W
    pos = cap.get("position", "lower" if vertical else "bottom")
    base_y = {"bottom": H * 0.93, "lower": H * 0.80, "center": H * 0.62}.get(pos, H * 0.93)
    color = {"white": "white", "yellow": "0xFFE14D", "box": "white"}.get(style, "white")
    box = "black@0.55" if style == "box" else None
    for c in cues:
        lines = c["text"].split("\n")
        n = len(lines)
        for j, line in enumerate(lines):
            y = int(base_y - (n - j) * lh)
            layer.add(line, size, "(w-text_w)/2", y, color=color,
                      border=0 if box else max(3, size * 0.11), box=box, start=c["start"], end=c["end"])


def add_telop(layer, t, W, H, cap_size):
    style = t.get("style", "accent")
    big = H > W
    size = int(t.get("size", cap_size * (1.25 if style != "lower" else 0.95)))
    width = int(t.get("width", 12 if big else 18))
    lines = srtmod.wrap_jp(t["text"], width, 3)
    lh = size * 1.3
    s, e = float(t["start"]), float(t["end"])
    for j, line in enumerate(lines):
        if style == "accent":
            layer.add(line, size, "(w-text_w)/2", int(H * 0.07 + j * lh), color="0xFFE14D",
                      border=max(4, size * 0.13), start=s, end=e)
        elif style == "box":
            layer.add(line, size, "(w-text_w)/2", int(H * 0.08 + j * lh * 1.25), color="white",
                      box="0xE53935@0.95", start=s, end=e)
        elif style == "center":
            top = H / 2 - len(lines) * lh / 2
            layer.add(line, size, "(w-text_w)/2", int(top + j * lh), color="white",
                      border=max(4, size * 0.13), start=s, end=e)
        else:  # lower（左下の見出し）
            layer.add(line, size, int(W * 0.05), int(H * 0.64 + j * lh * 1.25), color="white",
                      box="black@0.6", start=s, end=e)


def add_header(layer, hd, W, H):
    size = int(hd.get("size", W * 0.075 if H > W else H * 0.075))
    lines = srtmod.wrap_jp(hd["text"], int(hd.get("width", 11 if H > W else 20)), 3)
    lh = size * 1.32
    top = H * (0.1 if H > W else 0.05)
    for j, line in enumerate(lines):
        layer.add(line, size, "(w-text_w)/2", int(top + j * lh * 1.12), color=hd.get("color", "white"),
                  box=hd.get("box", "black@0.7"))


# ---------------------------------------------------------------- 書き出し

def _vchain(layout, W, H, fps, crop_x=0.5):
    if layout == "fill":
        return ("[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
                "crop={W}:{H}:(iw-{W})*{cx}:(ih-{H})/2,setsar=1,fps={fps},format=yuv420p[v]").format(
                    W=W, H=H, fps=fps, cx=crop_x)
    if layout == "blur":
        return ("[0:v]split[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                "boxblur=24:2,eq=brightness=-0.08[bg];[b]scale={W}:{H}:force_original_aspect_ratio=decrease[fg];"
                "[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,fps={fps},format=yuv420p[v]").format(W=W, H=H, fps=fps)
    return ("[0:v]scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,"
            "setsar=1,fps={fps},format=yuv420p[v]").format(W=W, H=H, fps=fps)


def cut_segment(i, c, W, H, fps, layout, work):
    p = c["_probe"]
    dur = c["_dur"]
    args = []
    if p["is_image"]:
        args += ["-loop", "1", "-framerate", str(fps), "-t", "{:.4f}".format(dur + 0.5), "-i", c["_src_abs"]]
    else:
        args += ["-ss", "{:.4f}".format(c["_in"]), "-t", "{:.4f}".format(dur + 0.5), "-i", c["_src_abs"]]
    vol = float(c.get("volume", 1.0))
    if c.get("_audio_abs"):
        args += ["-i", c["_audio_abs"]]
        a_in = "[1:a]"
    elif p["has_audio"] and not c.get("mute") and not p["is_image"]:
        a_in = "[0:a]"
    else:
        args += ["-f", "lavfi", "-t", "{:.4f}".format(dur + 0.5), "-i", "anullsrc=r=48000:cl=stereo"]
        a_in = "[1:a]"
    fade = min(0.015, dur / 4)
    fc = _vchain(layout, W, H, fps, float(c.get("crop_x", 0.5))) + ";" + (
        "{a}aresample=48000,aformat=sample_fmts=s16:channel_layouts=stereo,volume={vol},"
        "apad,atrim=0:{d:.6f},afade=t=in:d={f:.3f},afade=t=out:st={fo:.6f}:d={f:.3f}[a]").format(
            a=a_in, vol=vol, d=dur, f=fade, fo=dur - fade)
    v_out = os.path.join(work, "seg{:04d}.mp4".format(i))
    a_out = os.path.join(work, "seg{:04d}.wav".format(i))
    args += ["-filter_complex", fc,
             "-map", "[v]", "-frames:v", str(c["_frames"]), "-an", "-c:v", "libx264", "-preset", "veryfast",
             "-crf", "18", "-r", str(fps), v_out,
             "-map", "[a]", "-vn", "-c:a", "pcm_s16le", a_out]
    run_ffmpeg(args, what="区間{}の切り出し".format(i))
    return v_out, a_out


def _concat(files, out, work, name):
    lst = os.path.join(work, name)
    with open(lst, "w", encoding="utf-8") as f:
        for p in files:
            f.write("file '{}'\n".format(os.path.basename(p)))
    run_ffmpeg(["-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out], cwd=work, what="つなぎ")


def render(spec_path, keep_work=False):
    t0 = time.time()
    spec, base, errors, warnings = load_and_check(spec_path)
    for w in warnings:
        say("注意: " + w)
    if errors:
        raise KitError("指示書に問題があります（書き出していません）:\n- " + "\n- ".join(errors))
    W, H = spec.get("size", [1920, 1080])
    fps = float(spec.get("fps", 30))
    fps_s = ("{:.3f}".format(fps)).rstrip("0").rstrip(".")
    layout = spec.get("layout", "fit")
    out = resolve(base, spec["output"])
    ensure_dir(os.path.dirname(out))
    work = ensure_dir(os.path.join(os.path.dirname(out), ".work_" + os.path.splitext(os.path.basename(out))[0]))
    for name in os.listdir(work):
        fp = os.path.join(work, name)
        if os.path.isfile(fp) or os.path.islink(fp):
            os.remove(fp)
    clips = [c for c in spec["clips"] if "_dur" in c]
    total = spec["_total"]

    say("1/4 切り出し: {} 区間（合計 {}）".format(len(clips), fmt_sec(total)))
    vfiles, afiles = [], []
    for i, c in enumerate(clips, 1):
        v, a = cut_segment(i, c, W, H, fps_s, layout, work)
        vfiles.append(v)
        afiles.append(a)
    say("2/4 つなぎ")
    joined_v = os.path.join(work, "joined.mp4")
    voice = os.path.join(work, "voice.wav")
    _concat(vfiles, joined_v, work, "v.txt")
    _concat(afiles, voice, work, "a.txt")

    say("3/4 文字・音")
    font = link_font(find_font(spec.get("font")), work)
    layer = TextLayer(work, font)
    cap_size, _ = caption_defaults(W, H)
    n_caps = 0
    cap = spec.get("captions")
    if cap:
        cap_size = int(cap.get("size", cap_size))
        cues = srtmod.read_srt(resolve(base, cap["srt"]))
        if cap.get("timeline", "output") == "source":
            # 元素材の時刻の字幕は、その素材の区間にだけ付け替える（差し込み素材には付けない）
            if cap.get("source"):
                src_abs = resolve(base, cap["source"])
            else:
                counts = {}
                for c in clips:
                    counts[c["_src_abs"]] = counts.get(c["_src_abs"], 0) + c["_dur"]
                src_abs = max(counts, key=counts.get)
            cues = srtmod.remap_cues(cues, clips, src=src_abs)
        width = int(cap.get("width", caption_defaults(W, H)[1]))
        cues = srtmod.fix_cues(cues, width=width, max_lines=int(cap.get("max_lines", 2)),
                               fillers=bool(cap.get("remove_fillers", False)))
        cues = [c for c in cues if c["start"] < total]
        write_text(os.path.join(os.path.dirname(out), os.path.splitext(os.path.basename(out))[0] + ".srt"),
                   srtmod.to_srt(cues))
        add_captions(layer, cues, W, H, cap)
        n_caps = len(cues)
    if spec.get("header"):
        add_header(layer, spec["header"], W, H)
    for t in spec.get("telops") or []:
        add_telop(layer, t, W, H, cap_size)

    inputs = ["-i", joined_v, "-i", voice]
    vf = "[0:v]" + (",".join(layer.items) if layer.items else "null") + "[vout]"
    VIN = "[1:a]aformat=sample_rates=48000:channel_layouts=stereo,"
    achain = [VIN + "anull[voice]"]
    mix = ["[voice]"]
    idx = 2
    bgm = spec.get("bgm")
    if bgm:
        inputs += ["-stream_loop", "-1", "-i", resolve(base, bgm["src"])]
        fo = float(bgm.get("fade_out", 2.0))
        fi = float(bgm.get("fade_in", 0.5))
        achain.append("[{i}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{T:.4f},volume={v},"
                      "afade=t=in:d={fi},afade=t=out:st={st:.4f}:d={fo}[bgm0]".format(
                          i=idx, T=total, v=float(bgm.get("volume", 0.12)), fi=fi, fo=fo, st=max(0, total - fo)))
        if bgm.get("duck", True):
            achain[0] = VIN + "asplit=2[voice][sc]"
            achain.append("[bgm0][sc]sidechaincompress=threshold=0.03:ratio=6:attack=15:release=350[bgm]")
        else:
            achain.append("[bgm0]anull[bgm]")
        mix.append("[bgm]")
        idx += 1
    for k, s in enumerate(spec.get("sfx") or []):
        inputs += ["-i", resolve(base, s["src"])]
        ms = int(round(float(s["at"]) * 1000))
        achain.append("[{i}:a]aresample=48000,aformat=channel_layouts=stereo,volume={v},adelay={ms}|{ms}[s{k}]".format(
            i=idx, v=float(s.get("volume", 0.7)), ms=ms, k=k))
        mix.append("[s{}]".format(k))
        idx += 1
    if len(mix) > 1:
        achain.append("{}amix=inputs={}:duration=first:normalize=0[mix]".format("".join(mix), len(mix)))
        last = "[mix]"
    else:
        last = "[voice]"
    ln = spec.get("loudnorm", True)
    if ln:
        target = float(ln.get("target", -14)) if isinstance(ln, dict) else -14.0
        achain.append("{}loudnorm=I={}:TP=-1.5:LRA=11,aresample=48000,aformat=channel_layouts=stereo,atrim=0:{:.4f}[aout]".format(last, target, total))
    else:
        achain.append("{}aformat=channel_layouts=stereo,atrim=0:{:.4f}[aout]".format(last, total))
    fc_path = os.path.join(work, "final_filter.txt")
    write_text(fc_path, vf + ";\n" + ";\n".join(achain))
    tmp_out = os.path.join(work, "final_tmp.mp4")
    run_ffmpeg(inputs + filter_script_args("final_filter.txt") +
               ["-map", "[vout]", "-map", "[aout]", "-t", "{:.4f}".format(total),
                "-c:v", "libx264", "-preset", spec.get("preset", "medium"), "-crf", str(spec.get("crf", 20)),
                "-pix_fmt", "yuv420p", "-r", fps_s, "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                "-map_metadata", "-1", "-map_chapters", "-1", "-movflags", "+faststart", tmp_out],
               cwd=work, what="最終の書き出し")

    say("4/4 照合")
    m = measure(tmp_out)
    tol = max(0.1, 2.0 / fps)
    checks = []

    def chk(name, val, ok):
        checks.append((name, val, ok))

    chk("全体の長さ", m["container"], m["container"] is not None and abs(m["container"] - total) <= tol)
    chk("映像の長さ", m["video"], m["video"] is not None and abs(m["video"] - total) <= tol)
    chk("音声の長さ", m["audio"], m["audio"] is not None and abs(m["audio"] - total) <= tol)
    ok = all(c[2] for c in checks)
    final = out if ok else os.path.splitext(out)[0] + "_NG.mp4"
    for stale in (out, os.path.splitext(out)[0] + "_NG.mp4"):
        if os.path.exists(stale):
            os.remove(stale)
    shutil.move(tmp_out, final)

    thumb_path = None
    if spec.get("thumbnail") and ok:
        from .thumb import make_thumb
        th = spec["thumbnail"]
        thumb_path = resolve(base, th.get("output", os.path.splitext(spec["output"])[0] + "_thumb.jpg"))
        # 字幕・テロップを重ねる前の映像から作る（サムネの文字と重ならないように）
        make_thumb(joined_v, thumb_path, at=float(th.get("at", 1.0)), text=th.get("text", ""),
                   font=spec.get("font"), style=th.get("style", "yellow"))

    report = os.path.splitext(out)[0] + "_report.md"
    lines = ["# 書き出しレポート", "",
             "- 判定: **{}**".format("OK" if ok else "NG（長さが予定と合いません。ファイル名に _NG を付けました）"),
             "- 測った時刻: {}".format(time.strftime("%Y-%m-%d %H:%M:%S")),
             "- 指示書: {}".format(os.path.abspath(spec_path)),
             "- 書き出し先: {}".format(final),
             "- 画面: {}x{} / {}fps / 並べ方 {}".format(W, H, fps_s, layout),
             "- 区間: {} 個 / 字幕: {} 個 / テロップ: {} 個 / 効果音: {} 個 / BGM: {}".format(
                 len(clips), n_caps, len(spec.get("telops") or []), len(spec.get("sfx") or []), "あり" if bgm else "なし"),
             "", "## 長さの照合（予定 {}・許容 ±{:.2f}秒）".format(fmt_sec(total), tol), ""]
    for name, val, good in checks:
        lines.append("- {}: {} … {}".format(name, fmt_sec(val), "OK" if good else "NG"))
    if thumb_path:
        lines += ["", "- サムネ: {}".format(thumb_path)]
    if warnings:
        lines += ["", "## 注意", ""] + ["- " + w for w in warnings]
    lines += ["", "## 人の目で見るところ", "",
              "- 字幕の誤字（特に固有名詞・数字）", "- カットの継ぎ目で言葉が切れていないか",
              "- BGM・効果音・画像の利用条件（自分で用意したものだけ）",
              "", "かかった時間: {:.1f} 秒".format(time.time() - t0)]
    write_text(report, "\n".join(lines) + "\n")
    if not keep_work:
        shutil.rmtree(work, ignore_errors=True)
    say("{} {}\nレポート: {}".format("OK" if ok else "NG", final, report))
    return ok, final, report
