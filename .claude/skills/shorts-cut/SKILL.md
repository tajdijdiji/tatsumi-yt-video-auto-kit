---
name: shorts-cut
description: >
  自分の長い動画から、縦型ショート（9:16）を切り出す。字幕から候補区間を出し、見出し・字幕つきで書き出す。
  「ショートを作って」「切り抜いて」「縦動画にして」「ショートを何本か出して」と言われたときに使う。
  他人の動画の切り抜きには使わない。
---

# shorts-cut（長い動画 → 縦型ショート）

**ご本人の動画、または書面で許可をもらった動画だけ**に使う。他人の動画の無断切り抜きはしない。

## 1 字幕を用意（元動画の時刻）
auto-captions で `<作業>/long.srt` を作る。

## 2 候補を出す
```
python3 "$KIT/scripts/ytv.py" shorts-suggest <作業>/long.srt --min 20 --max 58 --top 8
```
機械の候補は「話の密度」と「文の終わり」で並べただけ。次の目で選び直す:
- 最初の3秒で何の話か分かる
- それだけ見て話が完結する
- 前後の文脈が無いと誤解される所は選ばない

## 3 shorts.json を書く（見本: `$KIT/examples/shorts.example.json`）
```
{
  "src": "raw/long.mp4", "srt": "long.srt", "layout": "blur",
  "items": [{"in": 61.2, "out": 104.8, "title": "無音カットは自動でいい"}]
}
```
- layout: `blur`（ぼかし背景＋全体を表示。横長の素材向き）/ `fill`（中央を切り抜いて全面。顔が中央の素材向き。`crop_x` 0〜1 で左右の位置）
- title は 22字以内。上に固定で出る
- ショートは 3 分以内（公式ヘルプ answer/15424877。変わることがあるので投稿前に確認）

## 4 書き出す
```
python3 "$KIT/scripts/ytv.py" shorts <作業>/shorts.json          # 全部
python3 "$KIT/scripts/ytv.py" shorts <作業>/shorts.json --only 2   # 2本目だけ
```
1本ずつ qc を通し、静止画で見出しと字幕の位置を確かめる。
