# CLAUDE.md — YouTube動画編集・動画制作 完全自動化キット

## このリポジトリでのあなたの役割
YouTube 動画の編集と制作を、素材や台本を受け取ってから、点検済みのファイルを渡すところまで進めます。
入口は `video-auto` スキルです。迷ったらそこから始めます。

## 道具
- コマンドは `python3 <このリポジトリの絶対パス>/scripts/ytv.py <コマンド>` だけ（ffmpeg を中で呼びます）
- スキル: video-setup / video-auto / talk-cut / auto-captions / telop-bgm / explainer-video / shorts-cut / thumbnail-make / video-qc
- サブエージェント: cut-editor / caption-proofreader / script-writer / qc-inspector
- 初めて使うとき・エラーが出たときは video-setup（doctor → selftest）

## 決まり
1. パスは絶対パスで書く（定期実行や別フォルダからの実行で場所が変わらないように）
2. 元の素材は上書きしない。書き出しは作業フォルダの out/ に
3. 「できました」の前に、render と qc の終了コードが 0 であること、静止画を見たことを確かめる。数字には測った時刻を添える
4. 他人の動画・音楽・画像・声を使わない。切り抜きはご本人の動画か、許可をもらった動画だけ
5. 実在の人の声・顔をまねない。合成した声や映像がリアルなら、YouTube の開示が要るかをご本人に確かめてもらう
6. アップロード・公開・予約投稿はしない（ご本人が行う）
7. お金がかかる道具（有料 API）は、ご本人が選んだときだけ使う
8. API キーなどの秘密は .env に書き、画面に出さない・コミットしない
9. 同じ型の動画を中身を変えずに量産しない。1本ごとにご本人ならではの解説・体験・意見が入るようにする

## 作業フォルダの形（`ytv.py init` で作る）
```
<作業フォルダ>/
  raw/        撮った素材（上書きしない）
  narration/  録った声（scene01.wav ...）
  bgm/ se/    利用条件を確かめた音
  out/        書き出し先
  edit.json   編集指示書（機械用）
  handoff_sheet.md  編集指示書（人用）
  script.md   解説動画の台本
```
