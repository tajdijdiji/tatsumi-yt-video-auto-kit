---
name: thumbnail-make
description: >
  動画の1コマや画像から、YouTube のサムネ（1280x720・JPG・2MB以下）を作り、文字案も出す。
  「サムネを作って」「サムネの文字を考えて」「サムネ案を3つ」と言われたときに使う。
---

# thumbnail-make（サムネ）

## 1 文字案（3案）
動画の内容（台本や字幕）から、次の条件で3案出してご本人に選んでもらう。
- 9字×2行まで。1行目＝何の話、2行目＝いちばん強い言葉（黄色になる）
- タイトルと同じ言葉を繰り返さない
- 動画に無いことを書かない（釣りサムネは YouTube のポリシーで問題になる）

## 2 コマを選ぶ
表情や画面がはっきりした瞬間の秒数を、静止画を何枚か取り出して選ぶ。
```
for t in 3 10 25 40; do ffmpeg -y -loglevel error -ss $t -i <動画> -frames:v 1 -vf scale=640:-1 <作業>/pick_$t.jpg; done
```

## 3 作る
```
python3 "$KIT/scripts/ytv.py" thumb <動画か画像> --at 10 --text "動画編集を|自動にする" --out <作業>/out/thumb.jpg
```
- `|` で改行。`--style yellow|red|white`
- 字幕・テロップを焼き込む前の素材から作る（edit.json の thumbnail を使えば自動でそうなる）

## 4 確かめる
```
python3 "$KIT/scripts/ytv.py" qc <作業>/out/thumb.jpg
```
スマホの小さな画面で読めるか、320px に縮めた画像でも確かめる。
カスタムサムネを YouTube に上げるには、アカウントの確認（電話番号など）が要る。
