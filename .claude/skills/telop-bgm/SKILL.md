---
name: telop-bgm
description: >
  動画に強調テロップ・BGM・効果音を入れる。字幕（.srt）を読んで強調すべき所を選び、edit.json の telops・bgm・sfx を書く。
  「テロップを入れて」「強調して」「BGMをつけて」「効果音を入れて」「見やすくして」「メリハリをつけて」と言われたときに使う。
---

# telop-bgm（テロップ・BGM・効果音）

## テロップ（強調の文字）
字幕（つないだ後の時刻の .srt。render 後に out/<名前>.srt ができる）を読み、次の所だけに置く。
- 結論・数字・「ポイントは3つ」のような区切り
- 30〜60秒に1つが目安。出しすぎると全部が弱くなる
- 1つ 2〜4 秒・12字以内

```
"telops": [
  {"text": "ポイントは3つ", "start": 12.0, "end": 15.0, "style": "accent"},
  {"text": "無音は自動で詰める", "start": 20.5, "end": 23.5, "style": "box"},
  {"text": "第1章 準備", "start": 30.0, "end": 34.0, "style": "lower"}
]
```
style: `accent`（上・黄色の大きな文字）/ `box`（上・赤い帯）/ `lower`（左下の見出し）/ `center`（真ん中）

## BGM
```
"bgm": {"src": "bgm/曲.mp3", "volume": 0.12, "duck": true, "fade_in": 0.5, "fade_out": 2}
```
- `duck: true` で、話している間は BGM が自動で下がる
- 音量の目安 0.08〜0.2。曲が短ければ自動でくり返す
- **使ってよい曲かを必ず確かめる**：YouTube Studio の「オーディオ ライブラリ」の曲、または利用条件で YouTube 利用が許されている曲。出典と条件を handoff_sheet.md に書く

## 効果音
```
"sfx": [{"src": "se/pop.wav", "at": 12.0, "volume": 0.7}]
```
- テロップが出る瞬間・場面転換だけに置く
- 自分で作る（権利の心配なし）: `python3 "$KIT/scripts/ytv.py" sfx --kind pop|ding|whoosh --out se/pop.wav`

## 音量
書き出しでは、全体の音量を loudnorm で -14 LUFS にそろえる（よく使われる目安の値で、YouTube が公表した数値ではない）。
変えるとき: `"loudnorm": {"target": -16}`、使わないとき: `"loudnorm": false`

## 確かめる
`check` → `render` → `qc`。テロップが字幕と重なっていないか、静止画で確かめる。
