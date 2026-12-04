"""自分の長い動画から、縦型ショートを切り出す。

shorts.json の書き方は examples/shorts.example.json を見てください。
区間ごとに指示書（short_01.json ...）を作り、1本ずつ書き出して長さを照合します。
"""
import os

from .common import KitError, ensure_dir, read_json, resolve, say, write_json

MAX_SHORT = 180.0  # YouTube ショートの上限（公式ヘルプ。変わることがあるので投稿前に確認）


def build_shorts(spec_path, only=None):
    from .render import render
    sp = read_json(spec_path)
    base = os.path.dirname(os.path.abspath(spec_path))
    src = resolve(base, sp.get("src"))
    if not src or not os.path.isfile(src):
        raise KitError("shorts.json の src（元の長い動画）がありません: {}".format(sp.get("src")))
    items = sp.get("items") or []
    if not items:
        raise KitError("items が空です。shorts-suggest で候補を出し、選んだ区間を items に書いてください")
    out_dir = ensure_dir(resolve(base, sp.get("out_dir", "out/shorts")))
    results = []
    for n, it in enumerate(items, 1):
        if only and n not in only:
            continue
        a, b = float(it["in"]), float(it["out"])
        if b - a > MAX_SHORT:
            raise KitError("items[{}] が {:.0f} 秒あります。ショートは {:.0f} 秒以内にしてください".format(n, b - a, MAX_SHORT))
        spec = {
            "output": "short_{:02d}.mp4".format(n),
            "size": sp.get("size", [1080, 1920]),
            "fps": sp.get("fps", 30),
            "layout": it.get("layout", sp.get("layout", "blur")),
            "clips": [{"src": os.path.relpath(src, out_dir), "in": a, "out": b, "crop_x": it.get("crop_x", 0.5)}],
            "telops": it.get("telops", []),
        }
        if it.get("title"):
            spec["header"] = {"text": it["title"]}
        if sp.get("srt"):
            spec["captions"] = {"srt": os.path.relpath(resolve(base, sp["srt"]), out_dir), "timeline": "source",
                                "style": sp.get("caption_style", "white")}
        if sp.get("bgm"):
            bgm = dict(sp["bgm"])
            bgm["src"] = os.path.relpath(resolve(base, bgm["src"]), out_dir)
            spec["bgm"] = bgm
        if sp.get("font"):
            spec["font"] = sp["font"]
        if it.get("thumbnail_text") or sp.get("thumbnail", False):
            spec["thumbnail"] = {"at": 0.5, "text": it.get("thumbnail_text", "")}
        jp = os.path.join(out_dir, "short_{:02d}.json".format(n))
        write_json(jp, spec)
        say("--- ショート {}/{}（{:.1f}〜{:.1f} 秒）".format(n, len(items), a, b))
        results.append(render(jp))
    ng = [r for r in results if not r[0]]
    say("ショート {} 本 書き出し / NG {} 本".format(len(results), len(ng)))
    return not ng
