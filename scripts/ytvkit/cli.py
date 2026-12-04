"""コマンドの入り口。各コマンドは終了コードで結果を返す（0 = OK / 1 = エラー / 2 = NG）。"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import time

from . import srt as srtmod
from .common import (KIT_ROOT, KitError, ensure_dir, ffmpeg_bin, find_font, fmt_sec, has_filter, load_env,
                     probe, read_json, say, write_json, write_text)


def cmd_doctor(a):
    ok = True
    say("Python: {}".format(sys.version.split()[0]))
    if sys.version_info < (3, 8):
        say("  NG: Python 3.8 以上が要ります")
        ok = False
    try:
        say("ffmpeg: {}".format(ffmpeg_bin()))
        for f in ("drawtext", "silencedetect", "loudnorm", "sidechaincompress", "blackdetect"):
            good = has_filter(f)
            say("  {:<18} {}".format(f, "OK" if good else "NG（この ffmpeg では使えません）"))
            ok = ok and good
    except KitError as e:
        say("NG: " + str(e))
        ok = False
    try:
        say("日本語フォント: {}".format(find_font()))
    except KitError as e:
        say("NG: " + str(e))
        ok = False
    say("読み上げ say（Mac・任意）: {}".format("あり" if shutil.which("say") else "なし（--voice files か none を使う）"))
    try:
        import faster_whisper  # noqa
        say("文字起こし faster-whisper（任意）: あり")
    except ImportError:
        say("文字起こし faster-whisper（任意）: なし → 使うときは python3 -m pip install -r requirements-whisper.txt")
    say("\n結果: {}".format("OK（selftest で通しの確認ができます）" if ok else "NG があります。上の案内どおり直してください"))
    return 0 if ok else 1


def cmd_init(a):
    d = os.path.abspath(a.dir)
    for sub in ("raw", "bgm", "se", "out", "narration"):
        ensure_dir(os.path.join(d, sub))
    for src, dst in (("templates/handoff_sheet.md", "handoff_sheet.md"),
                     ("examples/edit.example.json", "edit.json"),
                     ("examples/script.example.md", "script.md")):
        p = os.path.join(d, dst)
        if not os.path.exists(p):
            shutil.copyfile(os.path.join(KIT_ROOT, src), p)
    say("作業フォルダを作りました: {}\n  raw/ に撮った素材、bgm/ se/ に利用条件を確かめた音、narration/ に録った声を入れてください".format(d))
    return 0


def cmd_sample(a):
    from .sample import make_sample
    make_sample(a.dir, use_say=not a.no_voice)
    return 0


def cmd_probe(a):
    for f in a.files:
        i = probe(f)
        say("{}  長さ {} / {}x{} / {}fps / 音声 {} / {:.1f}MB".format(
            os.path.basename(f), fmt_sec(i["duration"]), i["width"], i["height"], i["fps"],
            "あり" if i["has_audio"] else "なし", i["size_bytes"] / 1048576))
    return 0


def cmd_silence(a):
    from .cut import make_cut_plan
    make_cut_plan(a.src, a.out, noise=a.noise, min_sil=a.min, pad=a.pad)
    return 0


def cmd_transcribe(a):
    from .transcribe import transcribe
    transcribe(a.src, a.out, model=a.model, prompt=a.prompt, width=a.width, dry_run=a.dry_run)
    return 0


def cmd_srt_fix(a):
    cues = srtmod.read_srt(a.src)
    fixed = srtmod.fix_cues(cues, width=a.width, max_lines=a.lines, fillers=a.remove_fillers)
    write_text(a.out, srtmod.to_srt(fixed))
    say("字幕 {} 個 → {} 個（1行 {} 字・{} 行まで）: {}".format(len(cues), len(fixed), a.width, a.lines, a.out))
    return 0


def cmd_shorts_suggest(a):
    cues = srtmod.read_srt(a.srt)
    wins = srtmod.suggest_windows(cues, a.min, a.max, a.top)
    if a.json:
        write_json(a.json, wins)
    for n, w in enumerate(wins, 1):
        say("候補{}  {:.1f}〜{:.1f}（{:.0f}秒・密度 {}）\n  {}".format(n, w["in"], w["out"], w["length"], w["score"], w["text"][:120]))
    say("\n※ 機械の候補です。「最初の3秒で引き込めるか」「それだけで話が完結するか」で選んでください")
    return 0


def cmd_check(a):
    from .render import load_and_check
    spec, base, errors, warnings = load_and_check(a.spec)
    say("予定の長さ: {}（{} 区間）".format(fmt_sec(spec.get("_total")), len(spec.get("clips") or [])))
    for w in warnings:
        say("注意: " + w)
    for e in errors:
        say("NG: " + e)
    say("結果: {}".format("OK" if not errors else "NG {} 件".format(len(errors))))
    return 0 if not errors else 2


def cmd_render(a):
    from .render import render
    ok, _, _ = render(a.spec, keep_work=a.keep_work)
    return 0 if ok else 2


def cmd_explainer(a):
    from .explainer import build_explainer
    w, h = [int(x) for x in a.size.lower().split("x")]
    ok, _, _ = build_explainer(a.script, a.out, voice=a.voice, voice_name=a.voice_name, narr_dir=a.narration,
                               size=(w, h), theme=a.theme, bgm=a.bgm, render_now=not a.plan_only, rate=a.rate)
    return 0 if ok else 2


def cmd_shorts(a):
    from .shorts import build_shorts
    only = [int(x) for x in a.only.split(",")] if a.only else None
    return 0 if build_shorts(a.spec, only) else 2


def cmd_thumb(a):
    from .thumb import make_thumb
    make_thumb(a.src, a.out, at=a.at, text=a.text, style=a.style)
    return 0


def cmd_qc(a):
    from .qc import run_qc
    return 0 if run_qc(a.file, expect=a.expect, target=a.target) else 2


def cmd_sfx(a):
    from .sample import make_sfx
    make_sfx(a.kind, a.out)
    say("効果音: {}".format(a.out))
    return 0


def cmd_selftest(a):
    """サンプル素材で全工程を通し、実物を測って PASS / FAIL を出す。"""
    from .cut import make_cut_plan
    from .explainer import build_explainer
    from .qc import run_qc
    from .render import render
    from .sample import make_sample
    from .shorts import build_shorts
    d = os.path.abspath(a.dir) if a.dir else tempfile.mkdtemp(prefix="ytv_selftest_")
    results = []

    def step(name, fn):
        t0 = time.time()
        try:
            r = fn()
            good = r is not False
        except KitError as e:
            say(str(e))
            good = False
        results.append((name, good, time.time() - t0))
        say("[{}] {}".format("PASS" if good else "FAIL", name))
        return good

    step("サンプル素材", lambda: make_sample(d, use_say=not a.no_voice))
    step("無音カットの下書き", lambda: make_cut_plan(os.path.join(d, "raw/talk.mp4"), os.path.join(d, "edit.json")))

    def full_edit():
        spec = read_json(os.path.join(d, "edit.json"))
        spec["captions"] = {"srt": "raw/talk.srt", "timeline": "source"}
        spec["telops"] = [{"text": "ポイントは3つ", "start": 3.0, "end": 5.0, "style": "accent"},
                          {"text": "無音カット", "start": 5.5, "end": 7.5, "style": "box"}]
        spec["bgm"] = {"src": "bgm/sample_bgm.wav", "volume": 0.12, "duck": True}
        spec["sfx"] = [{"src": "se/pop.wav", "at": 3.0}, {"src": "se/ding.wav", "at": 5.5, "volume": 0.5}]
        spec["thumbnail"] = {"at": 4.0, "text": "動画編集を|自動にする"}
        write_json(os.path.join(d, "edit.json"), spec)
        ok, _, _ = render(os.path.join(d, "edit.json"))
        return ok
    step("書き出し（カット・字幕・テロップ・BGM・効果音・サムネ）", full_edit)
    step("点検 qc（本編）", lambda: run_qc(os.path.join(d, "out/final.mp4")))
    step("点検 qc（サムネ）", lambda: run_qc(os.path.join(d, "out/final_thumb.jpg")))
    voice = "none" if a.no_voice or not shutil.which("say") else "say"
    step("台本 → 解説動画（声: {}）".format(voice),
         lambda: build_explainer(os.path.join(d, "script.md"), os.path.join(d, "explainer"), voice=voice)[0])

    def shorts():
        cues = srtmod.read_srt(os.path.join(d, "raw/talk.srt"))
        wins = srtmod.suggest_windows(cues, 8, 25, 1)
        if not wins:
            return False
        write_json(os.path.join(d, "shorts.json"), {
            "src": "raw/talk.mp4", "srt": "raw/talk.srt", "layout": "blur",
            "items": [{"in": wins[0]["in"], "out": wins[0]["out"], "title": "動画編集を自動にする3つのコツ"}]})
        return build_shorts(os.path.join(d, "shorts.json"))
    step("縦型ショートの切り出し", shorts)
    step("点検 qc（ショート）", lambda: run_qc(os.path.join(d, "out/shorts/short_01.mp4")))
    bad = [r for r in results if not r[1]]
    say("\n==== selftest {}（{}/{} PASS）  作業フォルダ: {}".format(
        "PASS" if not bad else "FAIL", len(results) - len(bad), len(results), d))
    return 0 if not bad else 2


def main(argv=None):
    load_env()
    p = argparse.ArgumentParser(prog="ytv.py", description="YouTube 動画編集・制作の自動化コマンド（ffmpeg）")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("doctor", help="環境チェック"); s.set_defaults(fn=cmd_doctor)
    s = sub.add_parser("init", help="作業フォルダを作る"); s.add_argument("dir"); s.set_defaults(fn=cmd_init)
    s = sub.add_parser("sample", help="試し用の素材を作る"); s.add_argument("dir")
    s.add_argument("--no-voice", action="store_true"); s.set_defaults(fn=cmd_sample)
    s = sub.add_parser("probe", help="素材の長さ・解像度・音の有無"); s.add_argument("files", nargs="+"); s.set_defaults(fn=cmd_probe)
    s = sub.add_parser("silence", help="無音カットの下書き edit.json を作る"); s.add_argument("src")
    s.add_argument("--out", required=True); s.add_argument("--noise", default="-35dB")
    s.add_argument("--min", type=float, default=0.6, help="この秒数以上の無音を詰める")
    s.add_argument("--pad", type=float, default=0.12, help="話の前後に残す秒数"); s.set_defaults(fn=cmd_silence)
    s = sub.add_parser("transcribe", help="文字起こし → .srt（faster-whisper）"); s.add_argument("src")
    s.add_argument("--out", required=True); s.add_argument("--model", default=os.environ.get("WHISPER_MODEL", "small"))
    s.add_argument("--prompt", help="固有名詞のヒント（例: たつみ, Claude Code）")
    s.add_argument("--width", type=int, default=24); s.add_argument("--dry-run", action="store_true"); s.set_defaults(fn=cmd_transcribe)
    s = sub.add_parser("srt-fix", help="字幕の折り返し・分割・つなぎ言葉の削除"); s.add_argument("src")
    s.add_argument("--out", required=True); s.add_argument("--width", type=int, default=24)
    s.add_argument("--lines", type=int, default=2); s.add_argument("--remove-fillers", action="store_true"); s.set_defaults(fn=cmd_srt_fix)
    s = sub.add_parser("shorts-suggest", help="字幕からショート候補の区間を出す"); s.add_argument("srt")
    s.add_argument("--min", type=float, default=20); s.add_argument("--max", type=float, default=58)
    s.add_argument("--top", type=int, default=8); s.add_argument("--json"); s.set_defaults(fn=cmd_shorts_suggest)
    s = sub.add_parser("check", help="指示書を書き出さずに点検"); s.add_argument("spec"); s.set_defaults(fn=cmd_check)
    s = sub.add_parser("render", help="指示書どおりに書き出す"); s.add_argument("spec")
    s.add_argument("--keep-work", action="store_true"); s.set_defaults(fn=cmd_render)
    s = sub.add_parser("explainer", help="台本 → 顔出しなし解説動画"); s.add_argument("script")
    s.add_argument("--out", required=True); s.add_argument("--voice", choices=["files", "say", "none"], default="say")
    s.add_argument("--voice-name", default=os.environ.get("YTV_SAY_VOICE", "Kyoko"))
    s.add_argument("--rate", type=int); s.add_argument("--narration", help="声のフォルダ（scene01.wav...）")
    s.add_argument("--size", default="1920x1080"); s.add_argument("--theme", choices=["light", "dark"], default="light")
    s.add_argument("--bgm"); s.add_argument("--plan-only", action="store_true"); s.set_defaults(fn=cmd_explainer)
    s = sub.add_parser("shorts", help="shorts.json どおりに縦型ショートを書き出す"); s.add_argument("spec")
    s.add_argument("--only", help="番号だけ（例 1,3）"); s.set_defaults(fn=cmd_shorts)
    s = sub.add_parser("thumb", help="サムネ（1280x720・2MB 以下）"); s.add_argument("src")
    s.add_argument("--out", required=True); s.add_argument("--at", type=float, default=1.0)
    s.add_argument("--text", default=""); s.add_argument("--style", choices=["yellow", "red", "white"], default="yellow")
    s.set_defaults(fn=cmd_thumb)
    s = sub.add_parser("qc", help="納品前の点検"); s.add_argument("file")
    s.add_argument("--expect", type=float); s.add_argument("--target", type=float, default=-14.0); s.set_defaults(fn=cmd_qc)
    s = sub.add_parser("sfx", help="効果音を合成"); s.add_argument("--kind", choices=["pop", "ding", "whoosh"], default="pop")
    s.add_argument("--out", required=True); s.set_defaults(fn=cmd_sfx)
    s = sub.add_parser("selftest", help="サンプルで全工程を通して確認"); s.add_argument("--dir")
    s.add_argument("--no-voice", action="store_true"); s.set_defaults(fn=cmd_selftest)

    a = p.parse_args(argv)
    try:
        return a.fn(a)
    except KitError as e:
        print("エラー: " + str(e), file=sys.stderr)
        return 1
