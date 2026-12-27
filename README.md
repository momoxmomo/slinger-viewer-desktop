# SlingerViewer(デスクトップ版)

Slingbox M1/M2 + [Slinger](https://github.com/GerryDazoo/Slinger) サーバーの映像を見ながら、ソニーのブルーレイレコーダーを家のLAN経由で操作するアプリです。
BDZ-EW510 と Windows 11 で確認しています。スマホ版は [slinger-viewer-android](https://github.com/momoxmomo/slinger-viewer-android) です。

| タブ | できること |
|---|---|
| チャンネル | 押すと選局。右クリックで編集・削除、つかんで動かすと並べ替え(地デジは宮城県の局だけ) |
| リモコン | レコーダーのリモコン |
| 録画 | 予約・おまかせの変更と取り消し、録画の再生・説明・保護・改名・削除。予約と録画はまとめて選んで削除でき、HDD・外付けの残り容量を表示 |

## 番組表について

番組表(EPG)の取得と表示は入っていません。このため、新しい録画予約はレコーダー本体や純正のサービスで行います。

## 使い方

1. Python 3.10以上(64bit)と [VLC](https://www.videolan.org/vlc/)(64bit)を入れる
2. `run.bat` をダブルクリック(exe にするなら `build.bat`。Linux の Fedora / Ubuntu 系は `bash linux/install.sh`。Fedora は先に RPM Fusion の登録が必要。Linux で Slinger の映像が出るかは未確認)
3. 映像の下の帯の「設定」で、Slinger サーバーのIPを入れ、「レコーダーを自動で探す」を押す
4. レコーダーに断られるときは、レコーダーの「ホームサーバー設定」でこのPCを登録する

- 映像を見られるのは同時に1台だけです
- 電源を切ってしばらくたったレコーダーは接続を断ります。家のLANでは Wake on LAN で自動的に起こします(一度つながったあとから使えます)
- Slinger のHTTPには認証がありません。ポートをインターネットに公開せず、外出先からは Tailscale などを使ってください
- `config_SLINGBOXES_example.ini` は、通常用とデータ節約用の映像を切り替えるための Slinger の設定例です
- 設定は `%APPDATA%\SlingerViewer`(Linux は `~/.config/SlingerViewer`)に保存されます
- 試験: `python -m unittest discover tests`

`build.bat` で作った exe には VLC の部品が入ります。人に配るときは VLC のライセンス(LGPL/GPL)に従ってください。

## 参考・関連

- [Slinger](https://github.com/GerryDazoo/Slinger): Slingboxの映像を配信するサーバー(別途必要)
- [hiroaki0923/bdzbridge](https://github.com/hiroaki0923/bdzbridge)(MIT): レコーダーとの通信形式の文書を参考にしました

ソニー、Slingboxなどの各社とは関係のない、個人が作った非公式のアプリです。動作は保証しません。
