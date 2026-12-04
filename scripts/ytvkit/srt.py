"""字幕（.srt）の読み書き・日本語の折り返し・カット後の時刻への付け替え・ショート候補探し。"""
import re

from .common import KitError

# ---------------------------------------------------------------- 読み書き

_TS = r"(\d+):(\d+):(\d+)[,.](\d+)"


def _ts(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")[:3]) / 1000.0


def parse_srt(text):
    cues = []
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("﻿", "").strip())
    for b in blocks:
        lines = [l for l in b.split("\n")]
        idx = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if idx is None:
            continue
        m = re.search(_TS + r"\s*-->\s*" + _TS, lines[idx])
        if not m:
            continue
        g = m.groups()
        start, end = _ts(*g[:4]), _ts(*g[4:])
        body = "\n".join(l.strip() for l in lines[idx + 1:] if l.strip())
        if body and end > start:
            cues.append({"start": start, "end": end, "text": body})
    return cues


def read_srt(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return parse_srt(f.read())
    except FileNotFoundError:
        raise KitError("字幕ファイルがありません: {}".format(path))


def _fmt(t):
    t = max(0.0, t)
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "{:02d}:{:02d}:{:02d},{:03d}".format(h, m, s, ms)


def to_srt(cues):
    out = []
    for i, c in enumerate(cues, 1):
        out.append("{}\n{} --> {}\n{}\n".format(i, _fmt(c["start"]), _fmt(c["end"]), c["text"]))
    return "\n".join(out)


# ---------------------------------------------------------------- 日本語の折り返し

_PUNCT_AFTER = "、。，．！？!?）」』】…"
_PARTICLES = ("は", "が", "を", "に", "で", "と", "も", "の", "へ", "や", "から", "まで", "けど", "ので", "ため", "って")
_NO_LINE_START = "、。，．！？!?）」』】ーっゃゅょぁぃぅぇぉッャュョ…"


def _break_score(text, i, target):
    """text[:i] と text[i:] で切るときの良さ（大きいほど良い）。"""
    if i <= 0 or i >= len(text):
        return -1e9
    score = -abs(i - target) * 1.0
    prev, nxt = text[i - 1], text[i]
    if prev in _PUNCT_AFTER:
        score += 8
    elif prev == " " or nxt == " ":
        # 英語の単語どうしの間（Claude Code など）では切らない
        around = text[max(0, i - 2):i + 2].replace(" ", "")
        score += -8 if re.fullmatch(r"[A-Za-z0-9]+", around or "-") else 6
    else:
        for p in _PARTICLES:
            if text[:i].endswith(p):
                score += 5 if p in ("を", "は", "が") or len(p) > 1 else 3
                break
    if nxt in _NO_LINE_START:
        score -= 20
    if nxt in "をにでがはへとも" and prev not in _PUNCT_AFTER:
        score -= 6  # 助詞から行を始めない
    # 英数字やカタカナの途中で切らない
    if re.match(r"[A-Za-z0-9]", prev) and re.match(r"[A-Za-z0-9]", nxt):
        score -= 20
    if re.match(r"[ァ-ヶー]", prev) and re.match(r"[ァ-ヶー]", nxt):
        score -= 10
    if re.match(r"[一-龥]", prev) and re.match(r"[一-龥]", nxt):
        score -= 6
    return score


def wrap_jp(text, width=16, max_lines=2):
    """1行 width 字以内で、意味の切れ目で折り返す。行数が max_lines を超えるときは
    その旨を返す（呼び出し側で字幕を分ける）。"""
    text = re.sub(r"\s*\n\s*", "", text).strip()
    lines = []
    rest = text
    while len(rest) > width:
        target = min(width, max(len(rest) // 2, len(rest) - width)) if len(rest) <= width * 2 else width
        best_i, best = width, -1e9
        for i in range(max(1, width // 3), width + 1):
            s = _break_score(rest, i, target)
            if s > best:
                best, best_i = s, i
        lines.append(rest[:best_i].strip())
        rest = rest[best_i:].strip()
    if rest:
        lines.append(rest)
    return lines


FILLERS = ["えーと", "えっと", "えー", "あのー", "あの、", "そのー", "まあ、", "なんか、", "うーん", "ええと"]


def remove_fillers(text):
    for f in FILLERS:
        text = text.replace(f, "")
    return re.sub(r"^[、,\s]+", "", text).strip()


def fix_cues(cues, width=16, max_lines=2, min_dur=0.8, fillers=False, gap=0.0):
    """折り返し・長すぎる字幕の分割・短すぎる字幕の延長・空字幕の削除。"""
    out = []
    for c in cues:
        text = remove_fillers(c["text"]) if fillers else c["text"]
        text = re.sub(r"\s*\n\s*", "", text).strip()
        if not text:
            continue
        lines = wrap_jp(text, width, max_lines)
        if len(lines) <= max_lines:
            out.append({"start": c["start"], "end": c["end"], "text": "\n".join(lines)})
            continue
        # 長い：max_lines 行ずつに分け、文字数の割合で時間を配る
        chunks = ["".join(lines[i:i + max_lines]) for i in range(0, len(lines), max_lines)]
        total = sum(len(x) for x in chunks)
        t = c["start"]
        dur = c["end"] - c["start"]
        for ch in chunks:
            d = dur * len(ch) / total
            out.append({"start": t, "end": t + d, "text": "\n".join(wrap_jp(ch, width, max_lines))})
            t += d
    # 短すぎるものを次の字幕の手前まで伸ばす
    for i, c in enumerate(out):
        nxt = out[i + 1]["start"] if i + 1 < len(out) else None
        if c["end"] - c["start"] < min_dur:
            want = c["start"] + min_dur
            c["end"] = min(want, nxt - gap) if nxt is not None else want
        if nxt is not None and c["end"] > nxt - gap:
            c["end"] = max(c["start"] + 0.05, nxt - gap)
    return out


# ---------------------------------------------------------------- 付け替え

def remap_cues(cues, clips, src=None):
    """元素材の時刻で書いた字幕を、カットしてつないだ後の時刻に付け替える。
    clips: [{"src","in","out"}...] の順につながっていると考える。
    src を指定すると、その素材の区間だけを対象にする。"""
    out = []
    offset = 0.0
    for clip in clips:
        dur = clip["_dur"]
        if src is None or clip.get("_src_abs") == src:
            a, b = clip["_in"], clip["_in"] + dur
            for c in cues:
                s, e = max(c["start"], a), min(c["end"], b)
                if e - s >= 0.15:
                    out.append({"start": offset + (s - a), "end": offset + (e - a), "text": c["text"]})
        offset += dur
    # 隣り合う同じ文はつなげる（カットの継ぎ目で切れた字幕）
    merged = []
    for c in out:
        if merged and merged[-1]["text"] == c["text"] and c["start"] - merged[-1]["end"] < 0.05:
            merged[-1]["end"] = c["end"]
        else:
            merged.append(dict(c))
    return merged


# ---------------------------------------------------------------- 文に分ける

def split_sentences(text):
    text = re.sub(r"\s+", "", text)
    parts = re.findall(r"[^。！？!?]+[。！？!?]*", text)
    return [p for p in parts if p.strip()]


def timed_sentences(text, start, end, width=16, max_lines=2):
    """ナレーション本文を文に分け、文字数の割合で時間を配った字幕を作る。"""
    sents = split_sentences(text)
    # 長い文は読点でさらに分ける
    pieces = []
    for s in sents:
        if len(s) > width * max_lines:
            buf = ""
            for part in re.findall(r"[^、]+、?", s):
                if len(buf) + len(part) > width * max_lines and buf:
                    pieces.append(buf)
                    buf = part
                else:
                    buf += part
            if buf:
                pieces.append(buf)
        else:
            pieces.append(s)
    total = sum(len(p) for p in pieces) or 1
    t = start
    cues = []
    for p in pieces:
        d = (end - start) * len(p) / total
        cues.append({"start": t, "end": t + d, "text": p.rstrip("。")})
        t += d
    return fix_cues(cues, width, max_lines)


# ---------------------------------------------------------------- ショート候補

def suggest_windows(cues, min_len=20.0, max_len=58.0, top=8):
    """字幕の切れ目にそろえた min_len〜max_len 秒の区間を作り、
    話の密度（1秒あたりの文字数）と文の終わりで並べる。最後に選ぶのは人（Claude）。"""
    wins = []
    n = len(cues)
    for i in range(n):
        chars = 0
        for j in range(i, n):
            chars += len(cues[j]["text"])
            length = cues[j]["end"] - cues[i]["start"]
            if length > max_len:
                break
            if length >= min_len:
                ends_well = cues[j]["text"].rstrip().endswith(tuple("。！？!?")) or (
                    j + 1 < n and cues[j + 1]["start"] - cues[j]["end"] > 0.6)
                score = chars / length + (1.5 if ends_well else 0)
                wins.append({"in": round(cues[i]["start"], 2), "out": round(cues[j]["end"], 2),
                             "length": round(length, 1), "score": round(score, 2),
                             "text": "".join(c["text"].replace("\n", "") for c in cues[i:j + 1])})
    wins.sort(key=lambda w: -w["score"])
    chosen = []
    for w in wins:
        if all(w["out"] <= c["in"] or w["in"] >= c["out"] for c in chosen):
            chosen.append(w)
        if len(chosen) >= top:
            break
    return sorted(chosen, key=lambda w: w["in"])
