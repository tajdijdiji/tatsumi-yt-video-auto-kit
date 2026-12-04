---
name: auto-captions
description: >
  動画の文字起こしから日本語字幕（.srt）を作り、読みやすく折り返し、誤字を見直して、動画に焼き込む。
  「字幕をつけて」「文字起こしして」「テロップを全文で」「字幕を直して」「srt を作って」と言われたときに使う。
---

# auto-captions（文字起こし → 字幕）

## 1 文字起こし（手元のパソコンで動く faster-whisper。追加料金なし）
```
python3 "$KIT/scripts/ytv.py" transcribe <素材> --out <作業>/raw.srt --prompt "たつみ, Claude Code, YouTube"
```
- `--prompt` に固有名詞（人名・商品名・専門用語）を並べると、表記が正しくなりやすい
- `--model` は small が既定。精度を上げたいときは medium / large-v3（遅く・重くなる）
- 入っていないときは video-setup の「任意：文字起こし」を案内する。試すだけなら `--dry-run`

## 2 見直し（caption-proofreader に任せてよい）
.srt を読んで、次だけを直す。**言っていないことは足さない。**
- 固有名詞・数字・英単語の誤り（--prompt に入れた表記にそろえる）
- 同音異義語（「機能/昨日」「以上/異常」など）
- 句読点
直した所は「元 → 直した後」の一覧でご本人に見せる。

## 3 読みやすく整える
```
python3 "$KIT/scripts/ytv.py" srt-fix <作業>/raw.srt --out <作業>/raw_fixed.srt --width 24 --remove-fillers
```
- 1行の文字数: 横長 24 前後 / 縦長ショート 14 前後
- 2行を超える字幕は自動で分け、時間を文字数で配る
- `--remove-fillers` で「えー」「あのー」などを字幕から消す（音は消えない）

## 4 動画に焼き込む
edit.json に書く:
```
"captions": {"srt": "raw_fixed.srt", "timeline": "source", "style": "white"}
```
- timeline: `source` = 元素材の時刻（カット後に自動で付け替え）/ `output` = つないだ後の時刻
- style: `white`（白文字・黒縁）/ `yellow` / `box`（半透明の帯）
- 書き出すと、つないだ後の時刻の .srt も out/ にできる。YouTube に字幕ファイルとして上げることもできる（焼き込みと二重にならないよう、どちらか片方に）
