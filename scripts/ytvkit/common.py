"""共通の道具：ffmpeg の呼び出し・長さの測定・フォント探し・.env 読み込み。

Python 標準ライブラリだけで動きます（3.8 以上）。
"""
import json
import os
import re
import shutil
import subprocess
import sys

KIT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


class KitError(Exception):
    """利用者に見せるエラー。メッセージは日本語で、次にやることを書く。"""


# ---------------------------------------------------------------- .env

def load_env():
    """KIT_ROOT/.env を読み、まだ無い環境変数だけ入れる（上書きしない）。"""
    path = os.path.join(KIT_ROOT, ".env")
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and v and k not in os.environ:
                os.environ[k] = v


# ---------------------------------------------------------------- ffmpeg

def ffmpeg_bin():
    exe = os.environ.get("YTV_FFMPEG") or shutil.which("ffmpeg")
    if not exe:
        raise KitError(
            "ffmpeg が見つかりません。\n"
            "  Mac:     brew install ffmpeg\n"
            "  Windows: winget install Gyan.FFmpeg\n"
            "  Linux:   sudo apt install ffmpeg\n"
            "入れたあと、ターミナルを開き直してください。")
    return exe


_VERSION = None


def ffmpeg_major():
    global _VERSION
    if _VERSION is None:
        out = subprocess.run([ffmpeg_bin(), "-version"], capture_output=True, text=True).stdout
        m = re.search(r"ffmpeg version n?(\d+)", out)
        _VERSION = int(m.group(1)) if m else 6
    return _VERSION


def filter_script_args(path):
    """長いフィルタをファイルで渡す引数。ffmpeg 7 以降と 6 以前で書き方が違う。"""
    if ffmpeg_major() >= 7:
        return ["-/filter_complex", path]
    return ["-filter_complex_script", path]


def run_ffmpeg(args, cwd=None, what="ffmpeg"):
    cmd = [ffmpeg_bin(), "-hide_banner", "-nostdin", "-y"] + args
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if p.returncode != 0:
        tail = "\n".join(p.stderr.strip().splitlines()[-25:])
        raise KitError("{} が失敗しました（終了コード {}）。\n--- ffmpeg の出力（最後の25行・原文） ---\n{}".format(
            what, p.returncode, tail))
    return p


def ffmpeg_stderr(args, cwd=None):
    """失敗してもよい呼び出し（情報を読むだけ）。stderr を返す。"""
    cmd = [ffmpeg_bin(), "-hide_banner", "-nostdin"] + args
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return p.stderr


def has_filter(name):
    out = subprocess.run([ffmpeg_bin(), "-hide_banner", "-filters"], capture_output=True, text=True).stdout
    return re.search(r"^\s*\S+\s+{}\s".format(re.escape(name)), out, re.M) is not None


# ---------------------------------------------------------------- 測る

def _hms(s):
    h, m, sec = s.split(":")
    return int(h) * 3600 + int(m) * 60 + float(sec)


def probe(path):
    """ffprobe を使わず ffmpeg -i の表示から読む。"""
    if not os.path.isfile(path):
        raise KitError("ファイルがありません: {}".format(path))
    err = ffmpeg_stderr(["-i", path])
    info = {"path": path, "duration": None, "width": None, "height": None, "fps": None,
            "has_video": False, "has_audio": False, "is_image": False,
            "size_bytes": os.path.getsize(path), "tags": []}
    m = re.search(r"Duration: (\d+:\d+:\d+(?:\.\d+)?)", err)
    if m:
        info["duration"] = _hms(m.group(1))
    for line in err.splitlines():
        if "Stream #" in line and "Video:" in line and not info["has_video"]:
            info["has_video"] = True
            m = re.search(r"(\d{2,5})x(\d{2,5})", line)
            if m:
                info["width"], info["height"] = int(m.group(1)), int(m.group(2))
            m = re.search(r"([\d.]+) fps", line)
            if m:
                info["fps"] = float(m.group(1))
            if re.search(r"Video: (png|mjpeg|webp|bmp|tiff)", line) and (info["duration"] in (None, 0.04)):
                info["is_image"] = True
            if "attached pic" in line:
                info["has_video"] = False
        if "Stream #" in line and "Audio:" in line:
            info["has_audio"] = True
    # メタデータ（ファイル全体の欄）を拾う
    meta = re.search(r"Metadata:\n((?:\s{4}\S.*\n)+)", err)
    if meta:
        for line in meta.group(1).splitlines():
            k = line.strip().split(":", 1)[0].strip()
            if k:
                info["tags"].append(k)
    ext = os.path.splitext(path)[1].lower()
    if ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        info["is_image"] = True
    return info


def stream_duration(path, kind, fps=None):
    """映像(v)か音声(a)だけを最後までデコードし、実際の長さを秒で返す。無ければ None。
    映像は「フレーム数 ÷ fps」で数える（最後のコマの長さまで含めるため）。"""
    err = ffmpeg_stderr(["-i", path, "-map", "0:{}:0".format(kind), "-f", "null", "-"])
    if kind == "v" and fps:
        frames = re.findall(r"frame=\s*(\d+)", err)
        if frames:
            return int(frames[-1]) / fps
    times = re.findall(r"time=(\d+:\d+:\d+\.\d+)", err)
    if not times:
        return None
    return _hms(times[-1])


def measure(path):
    """全体・映像・音声の長さ。'できました' の前に必ず使う。"""
    info = probe(path)
    return {
        "container": info["duration"],
        "video": stream_duration(path, "v", info["fps"]) if info["has_video"] else None,
        "audio": stream_duration(path, "a") if info["has_audio"] else None,
        "info": info,
    }


# ---------------------------------------------------------------- フォント

FONT_CANDIDATES = [
    # Mac
    "/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc",
    "/System/Library/Fonts/ヒラギノ角ゴシック W7.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    # Windows
    "C:/Windows/Fonts/YuGothB.ttc",
    "C:/Windows/Fonts/meiryob.ttc",
    "C:/Windows/Fonts/meiryo.ttc",
    "C:/Windows/Fonts/msgothic.ttc",
    # Linux（sudo apt install fonts-noto-cjk）
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Bold.ttc",
]


def find_font(arg=None):
    for cand in [arg, os.environ.get("YTV_FONT")] + FONT_CANDIDATES:
        if cand and os.path.isfile(cand):
            return cand
    raise KitError(
        "日本語フォントが見つかりません。.env の YTV_FONT にフォントファイルの絶対パスを書いてください。\n"
        "  例（Linux）: sudo apt install fonts-noto-cjk のあと\n"
        "  YTV_FONT=/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc")


def link_font(font, work):
    """フォントを作業フォルダに font.<拡張子> として置く。
    ffmpeg のフィルタにパスを書くときの記号の問題（: や ' や日本語）を避けるため。"""
    ext = os.path.splitext(font)[1] or ".ttf"
    dst = os.path.join(work, "font" + ext)
    if not os.path.exists(dst):
        try:
            os.symlink(font, dst)
        except (OSError, NotImplementedError):
            shutil.copyfile(font, dst)
    return "font" + ext


# ---------------------------------------------------------------- 小物

def parse_time(v):
    """10 / 10.5 / "1:23.4" / "01:02:03.5" を秒に。"""
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if ":" in s:
        parts = [float(x) for x in s.split(":")]
        sec = 0.0
        for p in parts:
            sec = sec * 60 + p
        return sec
    return float(s)


def fmt_sec(sec):
    if sec is None:
        return "-"
    m, s = divmod(sec, 60)
    return "{}:{:05.2f}".format(int(m), s)


def ensure_dir(path):
    os.makedirs(path, exist_ok=True)
    return path


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise KitError("ファイルがありません: {}".format(path))
    except json.JSONDecodeError as e:
        raise KitError("JSON の書き方に誤りがあります: {}（{}行目 {}文字目: {}）".format(path, e.lineno, e.colno, e.msg))


def write_json(path, data):
    ensure_dir(os.path.dirname(os.path.abspath(path)))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def write_text(path, text):
    ensure_dir(os.path.dirname(os.path.abspath(path)))
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def resolve(base_dir, p):
    if p is None:
        return None
    p = os.path.expanduser(str(p))
    return p if os.path.isabs(p) else os.path.normpath(os.path.join(base_dir, p))


def say(msg):
    print(msg, flush=True)


def warn(msg):
    print("注意: " + msg, file=sys.stderr, flush=True)
