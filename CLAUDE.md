# ClaudeCodeHack：高齢の親向け 連絡兼見守りガジェット

ハッカソン「Built with Claude Code: Japan 2026」（主催：Cerebral Valley × Anthropic）に出す作品の開発フォルダ。
武村達也の個人事業（Takemura Tech Lab）の案件のひとつ。

## まず読むファイル

- `README.md`：イベント概要、テーマ、審査基準、入賞作から学ぶこと、通信方式、チェックリスト
- `部品リスト.md`：ハードウェアの構成と購入状況
- `仕様書.md`：機能・構成・日程と、「決まったこと」「まだ決まっていないこと」の一覧。決定が変わったらここも更新する

## 締切

- **提出締切は 2026-11-08(日) 20:00 JST**（11/7 夜に本人がイベントページで確認して訂正。前の 11/10 14:00 は誤り）。GitHubのURLとデモ動画が必要
- **開発は 11/8 15:00 まで**。15:00〜20:00 は撮影・動画の編集・提出フォームの案・提出用README
- **（11/7 夜変更）帰省しない**。撮影は自宅で、本人が親（受話器）と家族（LINE）の2役をする。~~11/8〜9に帰省して撮影~~

## 作品の軸（決めたこと）

- **テーマ#2「本来、誰にでも届くべきものを。」で出す**
- **壁の外側にいる具体的なひとり**：スマホを持たず、Wi-Fiもない実家に住む親
- **取り払う壁**：スマホ（操作）、文字入力（LINE）、ネット回線（Wi-Fiがない）
- **売り**：使い慣れた黒電話の受話器を取って話すだけ。家族の返事も受話器から聞ける。Wi-Fiのない家でも動く（製品版はLTEでコンセントに挿すだけ）

## 構成

- **本体**：Raspberry Pi 5（Raspberry Pi OS 64-bit）
- **音声→文字**：Pi上の faster-whisper（Claude APIは音声を直接受け付けないため）
- **要約・判断**：Claude API。役割ごとにサブエージェントに分ける構成を目指す（要約、緊急度の判定、「いつもと違う」の検知、親向けの言葉への言い換え）
- **家族への通知**：LINE Messaging API（LINE Notifyは終了済みなので使わない）
- **見守り**：人感センサー（秋月 SB612B など。あればミリ波 LD2410）
- **通信（11/20変更）**：**SORACOM Onyx（LTE USBドングル、plan-D）が挿さっている間はLTEを優先**し、抜けば自動でWi-Fiに戻る（接続 `soracom` の route-metric 50 ＜ Wi-Fi 600。手順は `deploy/soracom-lte.sh`。ModemManager が要る）。通信はNetworkManager任せで、アプリのコードは通信手段を気にしない。Napter・Harvest は必要になったら入れる。（ハッカソン中はWi-Fiだった）
- **LINEの返信の受け口（12/4変更）**：**Cloudflare Workers**（`https://koe-relay.tatsuya-takemura.workers.dev/callback`、コードは `relay/`）で受けて貯め、Pi が `app/relay.py` で取りに行く（Pi の `.env` は `KOE_INBOX_MODE=relay`、`koe-tunnel` は disable）。Workers の配備と secret は Mac で `npx wrangler@4`。戻し方は README「切り替え」の節。以下は以前の方式：
- ~~LINEの返信の受け口（11/7変更）~~：**Cloudflare Quick Tunnel**（`deploy/koe-tunnel.service`。URLは起動のたびに変わり、`app/tunnel.py` がLINEに登録し直す）。Tailscale Funnel（11/4決定）はLINEからつながらなくなったので受け口から外した（経緯はREADME）。遠隔SSHはTailscaleのまま。ドメインは買わない。**（11/22決定）12月の試作機から、受け口を Cloudflare Workers（workers.dev）に置き、Pi が取りに行く方式に替える**（仕様書 D29）。それまでは `app/tunnel.py` の見張りが、5分つながらなければトンネルを作り直す
- **外側と入出力（11/4変更）**：**古い黒電話（ダイヤル式）を使う。Piは黒電話の外に置く（11/29 本人確認）**。受話器を取って話し、置いたら送る。家族からのお便りは受話器を取ると流れる（留守番電話の方式）。フックスイッチ→GPIO17。**（11/29 本人訂正）黒電話で使うのはフックスイッチだけで、受話器の中にマイクやスピーカーはない。マイクとスピーカー（話す声・お便りの読み上げ・チャイム）はすべてUSBスピーカーフォンが受け持つ**、写真と新着の知らせは手持ちのHDMIモニター。押しボタン（GPIO17）は改造が間に合わないときの予備

## 開発で守ること

- **審査基準（インパクト30・デモ動画25・Claudeの活用25・深さと実行力20）を意識する**。特に次の2つ
  - Claude Codeのサブエージェント、Skills、フック、MCPをどう使ったかを記録しておく（動画とREADMEで見せる）
  - 試行錯誤の過程（誤検知の調整、聞き取りにくい声への対処など）をコミットとログに残す
- **親がそのまま使える形にする**：電源を入れるだけで起動し、通信が切れても自動で復帰する。設定作業を親にさせない
- **秘密情報はGitに入れない**：APIキー、LINEのトークン、SORACOMの認証情報は `.env` に置き、`.gitignore` に入れる
- 権利の扱い：提出物は主催側がマーケティングに使える。月額サービスの核心にあたるノウハウは出しすぎない

## 作業ルール（AI-Company の CLAUDE.md から引き継ぎ）

- ファイルの作成・書き込み・移動・削除は、確認を求めずに実行する
- **シェルコマンドはシンプルに分ける**
  - `&&` や `;` で複数の処理を1行につなげない
  - 波括弧 `{ ... }` や `||` を使った複合コマンドは避ける
  - `cd`、出力のリダイレクト、終了コードの確認は、それぞれ別のコマンドにする
- 回答は日本語で行う

## Mac と Pi の分担（11/4決定）

- **Pi（`~/koe-dayori`）のClaude Code**：実機で動かす作業すべて（コードを書く・動かす、GPIO、音声、LINE、Tailscale、systemd）
- **Mac（`~/projects/ClaudeCodeHack`）のClaude Code**：企画・仕様書・READMEの整理、AI-CompanyのMEMORY.mdへの記録
- 同じリポジトリを両方で触るので、**作業を始める前に `git pull`、区切りごとに `git push`** する
- PiからはDropboxの `AI-Company/MEMORY.md` に書けない。Piで決めた重要なことは `README.md` に書いておき、Mac側で MEMORY.md に写す
- `.env` の鍵は本人が `nano` で書く。チャットに貼らない

## 記録のルール

- 重要な決定（方針の変更、タスクの中止・追加）は、次の2か所に記録する
  - このフォルダの `README.md`
  - `/Users/tatsuya1970/Dropbox/AI-Company/MEMORY.md`（会社全体の決定記録）
- 関係するデイリープラン（`/Users/tatsuya1970/Dropbox/AI-Company/outputs/daily-plan/`）があれば、それも更新する
- このフォルダはDropboxの外にあるので、GitHubにこまめにpushしてバックアップを兼ねる
