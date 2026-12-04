---
name: video-setup
description: >
  動画編集キットの準備と動作確認。ffmpeg・日本語フォント・文字起こし（任意）を確かめ、サンプル素材で全工程を通して PASS/FAIL を出す。
  作業フォルダ（raw/ bgm/ se/ narration/）も作る。「セットアップして」「準備できてる？」「動くか確かめて」「selftest」
  「作業フォルダを作って」と言われたとき、または他のスキルで ffmpeg やフォントのエラーが出たときに使う。
---

# video-setup（準備と動作確認）

キットのコマンドはすべて `python3 "$KIT/scripts/ytv.py" <コマンド>` で動きます。
`$KIT` はこのリポジトリの**絶対パス**です。最初に `pwd` で確かめて、以降は絶対パスで書きます。

## 手順

1. 環境チェック
   ```
   python3 "$KIT/scripts/ytv.py" doctor
   ```
   NG が出たら、表示された案内どおりに直す（ffmpeg の入れ方・フォントの場所）。直せないときは、エラー全文を要約せずにご本人に見せる。

2. 通しの確認（2〜3分）
   ```
   python3 "$KIT/scripts/ytv.py" selftest --dir "$HOME/ytv-selftest"
   ```
   8工程（サンプル素材 → 無音カット → 字幕・テロップ・BGM・効果音つき書き出し → 点検 → 解説動画 → 縦型ショート → 点検）が全部 PASS になるかを**終了コード**で確かめる（0 = PASS）。パイプ（| tail など）を通さずに終了コードを取る。

3. 実物を見る
   `$HOME/ytv-selftest/out/final.mp4` と `final_thumb.jpg` から静止画を1枚ずつ取り出して、字幕・テロップの文字が化けていないか目で確かめる。
   ```
   ffmpeg -y -ss 4 -i "$HOME/ytv-selftest/out/final.mp4" -frames:v 1 "$HOME/ytv-selftest/check.jpg"
   ```

4. 本番の作業フォルダを作る
   ```
   python3 "$KIT/scripts/ytv.py" init "$HOME/videos/<動画の名前>"
   ```
   raw/ に撮った素材、bgm/ se/ に利用条件を確かめた音、narration/ に録った声（scene01.wav ...）を入れてもらう。

## 任意：文字起こし（faster-whisper）
```
python3 -m pip install -r "$KIT/requirements-whisper.txt"
```
入れるかどうかはご本人に聞く（数百MBのモデルを初回にダウンロードするため）。入れない場合も、他の工程は全部動く。

## 報告
- doctor の結果（NG があればその行の原文）
- selftest の PASS 数と終了コード、測った時刻
- 静止画で見た結果
