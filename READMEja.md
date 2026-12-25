<a id="top"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/readme/hero-light.svg">
    <img src="assets/readme/hero-light.svg" alt="BridgeZX 1.4 Direct Link：PC と ZX Spectrum の間、および Spectrum 同士での Wi-Fi ファイル転送" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/IgnacioMonge/BridgeZX/releases/latest"><img src="https://img.shields.io/badge/release-1.4.0%20%C2%B7%20Direct%20Link-00b4e6?style=flat-square&labelColor=1f2328" alt="Release 1.4.0, Direct Link"></a>
  <img src="https://img.shields.io/badge/desktop-Windows%20%C2%B7%20macOS%20%C2%B7%20Linux-2fbf45?style=flat-square&labelColor=1f2328" alt="Desktop: Windows, macOS and Linux">
  <img src="https://img.shields.io/badge/Spectrum-Classic%20%C2%B7%20Next-e3242b?style=flat-square&labelColor=1f2328" alt="Spectrum: Classic and Next">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-8b98ab?style=flat-square&labelColor=1f2328" alt="License: MIT"></a>
</p>

<p align="center">
  <a href="README.md">English</a> ·
  <a href="READMEsp.md">Español</a> ·
  <a href="READMEfr.md">Français</a> ·
  <a href="READMEde.md">Deutsch</a> ·
  <a href="READMEzh.md">简体中文</a> ·
  <b>日本語</b> ·
  <a href="READMEpl.md">Polski</a>
</p>

<p align="center">
  <a href="https://github.com/IgnacioMonge/BridgeZX/releases/latest"><b>ダウンロード</b></a> ·
  <a href="#quick-start">クイックスタート</a> ·
  <a href="#spectrum-commands">Spectrum のコマンド</a> ·
  <a href="client/README.md">デスクトップクライアントガイド（英語）</a> ·
  <a href="CHANGELOG.md">変更履歴</a>
</p>

<br>

**BridgeZX** は、Wi-Fi を使って PC と ZX Spectrum の SD カードの間、さらには PC を介さず 2 台の Spectrum 同士で直接ファイルを転送します。対象は divMMC または ZX-Uno と ESP モジュールを備えた Classic、および Spectrum Next です。ケーブルもカードの差し替えも不要で、PC ↔ Spectrum のキュー転送も BASIC や Next ブラウザーからの Spectrum ↔ Spectrum 直接送信も行えます。PC 側は Windows・macOS・Linux 向けの Qt アプリと Python CLI、Spectrum 側は小さなドットコマンドです。

<a id="new-in-120--blazing-star"></a>
<a id="new-in-13--round-trip"></a>
<a id="new-in-14--direct-link"></a>

## 1.4 の新機能 — Direct Link

**Direct Link** により、PC を使わず 2 台の Spectrum 同士を Wi-Fi で直接つないでファイルを転送できるようになりました。さらに 1.4 では 4 GiB 上限への拡大、2 枚の SD カード切り替え、Classic の送受信リアルタイム速度グラフ、Next の大幅な高速化と 1.3.0 以降の改善を一括で取り込んでいます。

<p align="center">
  <img src="assets/readme/p2p.webp" alt="Spectrum Next (.brzxn -send) から ZX Spectrum Classic (.brzx) へ [NX] 表示で送る Direct Link 直接転送" width="100%">
</p>
<p align="center"><sub>Direct Link の実キャプチャー（ZEsarUX エミュレーター）：Spectrum Next が <code>.brzxn -send</code> で <code>GAMES/*.TAP</code> を PC なしで Classic へ直接送信します。</sub></p>

### 主な新機能

- **PC なしの Spectrum ↔ Spectrum 直接転送**：双方を `1.4` にすると、`.brzx -send` と `.brzxn -send` が Classic ↔ Next・Classic ↔ Classic・Next ↔ Next のすべての組み合わせで動作します。送信先が PC（`[PC]`）・Classic（`[ZX]`）・Next（`[NX]`）かを自動判定して IP の前に表示し、長い名前や操作全体で重複しない 8.3 別名を自動で整え、`0` バイトの空ファイルや BREAK 時の即時中止にも対応します。
- **最大 4 GiB のファイルとキュー**：両端を更新すると、これまでの 2 MiB 上限がなくなり、1 ファイルまたは最大 999 ファイルのキュー合計で `4,294,967,295` バイト（約 4 GiB）まで双方向に送れます。PC から Classic へ送る 2 GiB 未満の圧縮可能なファイルは転送中に自動で圧縮されます。
- **2 枚の SD カードを切り替え（`D` キー）**：Next KS3、2 枚目のカードを挿した KS1/KS2、2 スロットの divMMC では、待機中に `D` を押すと受信先ドライブ（`C:>`/`D:>` または `hd0`/`hd1`）を切り替えられます。保存先、空き容量、使用量バーが追従し、終了時には元のドライブへ戻ります。
- **Classic のリアルタイム速度グラフ**：これまでの全体プログレスバーを、受信・送信の両方で動く点線目盛り付きリアルタイム速度グラフに置き換えました。PC クライアントとも共有される実際の UART 速度を表示し、1 ページ 10 行、`N` 列ヘッダーを備えます。

### Spectrum Next のさらなる高速化と安定性

- **特に旧 ESP ファームウェアで大幅に高速化**：SD セクターへの直接書き込みと受信バッファの拡大により、標準の ESP-AT 1.2.0.0 を載せた実機 KS2 で **122 KiB/s**（`2.0 MiB` を `16.8 s`）を達成しました。旧 ESP ファームウェア搭載 KS2/KS3 からの送信もハードウェアフロー制御付き 2 Mbaud に引き上げています（4 MiB で **93 KiB/s**、初期の機種は 230400 baud へ安全にフォールバック）。
- **起動時間の短縮と画面・音声の仕上げ**：Next の起動が大きく速くなり、Classic と揃えた 2 段階輝度の `bridgezx` ロゴと `N` 列見出しを採用しました。速度グラフは初期の平坦な区間やパーセント表示のちらつきなく 199 KB/s まで滑らかにスケールし、完了ビープ音はキューの最後に 1 回だけ鳴ります（エラー音は即時）。
- **信頼性の修正**：フラッシュや ROM イメージなど `FF` バイトが長く続くファイルを Next から送っても止まらなくなり、2 Mbaud 受信は ~10 KiB/s に落ち込んだままになることなく復帰します。KS3 での応答のばらつきによるタイムアウトを防ぎ、どの SD ドライブを使っていても Wi-Fi 更新が可能になりました。

### Classic の高速化、安全な操作、デスクトップ版の修正

- **Classic の双方向高速化**：UART 送受信の高速化、アラインされた SD 書き込み、高速な CRC 計算、送信中の SD 先読み、軽いリスト再描画により実転送時間を短縮しました。
- **安全な制御と明確な結果表示**：待機中の BREAK は終了前に確認を求めるようになり、大きなバッチをまたいだ失敗ファイルもすべて最終集計に残ります。キャンセル後も再接続中に直前の進捗を保ち、不明な `-オプション` はフォルダー扱いせず拒否します。失敗したサーバー更新は古い行をきれいに消去し、`.brzxn -fast` は廃止しました（自動モードが対応リンクで 2 Mbaud を使うため、`-safe` のみ残ります）。
- **デスクトップクライアントの修正（macOS を含む）**：最新の macOS で起動直後に終了する問題を修正しました（Qt 6.11.3 を同梱。該当する 1.2.0/1.3.0 は手動で入れ替えてください）。サーバー更新後の再起動確認を複数回リトライし、非圧縮受信開始直後のソケットバッファ由来の過大速度表示を省き、大きなキューを `GB` 単位で表示します。

完全な一覧は[変更履歴](CHANGELOG.md)をご覧ください。

## 主な特長

<table>
  <tr>
    <td width="33%" valign="top">
      <h3>⇄ PC ↔ ZX と ZX ↔ ZX</h3>
      PC ↔ Spectrum はデスクトップや CLI から、Spectrum ↔ Spectrum は <code>-send</code> で PC なしに直接転送します。
    </td>
    <td width="33%" valign="top">
      <h3>▦ 最大 999 ファイル（&lt; 4 GiB）</h3>
      裏のマニフェスト分割数に関係なく、操作・カウンター・進捗率はひとつで、<code>4 GiB - 1 B</code> まで対応します。
    </td>
    <td width="33%" valign="top">
      <h3>✓ 検証済み</h3>
      すべてのファイルを CRC-16 でチェックします。不正なファイルは報告されて削除され、キューの残りはそのまま続行します。
    </td>
  </tr>
  <tr>
    <td width="33%" valign="top">
      <h3>Aa 本来のファイル名</h3>
      Next と esxDOS 0.9.0+ は長いファイル名を維持し、Classic は操作全体で重複しない 8.3 別名を使います。
    </td>
    <td width="33%" valign="top">
      <h3>» どちらも高速</h3>
      Next は直接 SD 書き込みと 2 Mbaud UART、Classic は自動圧縮に対応し、両方でライブグラフと全体 ETA を表示します。
    </td>
    <td width="33%" valign="top">
      <h3>↻ 自動アップデート</h3>
      1.4 以降はデスクトップクライアントが自身と Spectrum サーバーを更新でき、以前のサーバーを <code>.BAK</code> として残します。
    </td>
  </tr>
</table>

## 動作の様子

以下の画面はすべて、1.4.0 ビルドを ZEsarUX エミュレーター上でエミュレートした ESP モジュールとともに動かし、実際のデスクトップクライアントで操作した実キャプチャーです。エミュレーター上の速度は実機の数値ではありません。

<p align="center">
  <img src="assets/readme/classic-round-trip.webp" alt="Qt デスクトップクライアントがフォルダーのキューを ZX Spectrum Classic に送り、その後 Classic が .brzx -send で送り返します" width="100%">
</p>
<p align="center"><sub>PC ↔ Classic、Spectrum を大きく、送信側を左に表示：デスクトップのキューを Classic に送り、その後 <code>.brzx -send</code> でフォルダーツリーを送り返します。</sub></p>

<table>
  <tr>
    <td width="50%" align="center">
      <img src="assets/readme/classic-receive.webp" alt="Classic ZX Spectrum がフォルダーに入った 13 ファイルのキューを受信している様子" width="100%"><br>
      <sub><b>Classic</b> が 7 フォルダーの 13 ファイルを受信（8.3 形式の名前）</sub>
    </td>
    <td width="50%" align="center">
      <img src="assets/readme/next-receive.webp" alt="Spectrum Next が長いファイル名のキューを速度グラフ付きで受信している様子" width="100%"><br>
      <sub><b>Next</b> が長いファイル名で受信し、速度グラフをリアルタイム表示</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="assets/readme/next-send.webp" alt="Spectrum Next が 8 つの TAP ファイルを PC に送信している様子" width="100%"><br>
      <sub><b>Next → PC</b>：<code>.brzxn -send</code> で <code>*.TAP</code> マスクを指定</sub>
    </td>
    <td width="50%" align="center">
      <img src="assets/readme/desktop-receive.png" alt="Spectrum からファイルを受信した後の Qt デスクトップクライアント" width="100%"><br>
      <sub><b>デスクトップ</b>：<i>Receive from Spectrum</i> モード</sub>
    </td>
  </tr>
</table>

<p align="center">
  <img src="assets/readme/round-trip.webp" alt="Qt デスクトップクライアントが Spectrum Next にキューを送信し、続いて Next が .brzxn -send でファイルを送り返す様子" width="100%">
</p>
<p align="center"><sub>PC ↔ Next、Spectrum を大きく、送信側を左に表示：デスクトップのキューを Spectrum Next に送り、その後 <code>.brzxn -send</code> でファイルを送り返します。</sub></p>

<a id="2-what-you-need"></a>

## 必要なもの

| | 要件 |
|---|---|
| **Classic** | divMMC または ZX-Uno と ESP Wi-Fi モジュールを備えた ZX Spectrum |
| **Next** | Spectrum Next。ブラウザーからの操作には NextZXOS 2.07+ が必要 |
| **PC** | Windows・macOS・Linux 用のデスクトップパッケージ、またはソースから実行する場合は Python 3.10+ |
| **ネットワーク** | PC と Spectrum が同じ信頼できるネットワーク上にあること。既定の TCP ポートは `6144` |

各デスクトッププラットフォームのインストール方法は[デスクトップクライアントガイド](client/README.md)に記載しています。

<a id="3-install"></a>
<a id="quick-start"></a>

## クイックスタート

**1 · ダウンロード**：[最新リリース](https://github.com/IgnacioMonge/BridgeZX/releases/latest)から、お使いのマシン用のパッケージを入手します。Classic 用と Next 用のサーバーは別々のパッケージです。ファイルを混在させないでください。

| 内容 | 対象 | ファイル |
|---|---|---|
| Classic サーバー | divMMC / ZX-Uno 搭載の ZX | `BridgeZX-<version>-ZX.zip` |
| Next サーバー | Spectrum Next | `BridgeZX-<version>-Next.zip` |
| デスクトップクライアント | Windows、macOS、Linux | [クライアントガイド](client/README.md)を参照 |

**2 · Spectrum へのインストール**

<details open>
<summary><b>Classic</b> — 両方のファイルを <code>/BIN</code> にコピー</summary>

```text
/BIN/BRZX
/BIN/BRZX.BIN
```

BASIC からレシーバーを起動します。

```basic
.brzx
```

</details>

<details open>
<summary><b>Spectrum Next</b> — ZIP を SD カードのルートに展開</summary>

```text
/DOT/BRZXN
/DOT/BRZXN.BIN
/BRZXMENU.DOT
```

NextZXOS 2.07 以降では、ブラウザーから `BRZXMENU.DOT` を一度開くと送信アクションが追加されます。レシーバーは次のコマンドで起動します。

```basic
.brzxn
```

</details>

**3 · 転送**

- **PC → Spectrum**：デスクトップクライアントで **Send to Spectrum** を選び、Spectrum の画面に表示された IP を入力し、ファイルまたはフォルダーを追加して **Send queue** を押します。
- **Spectrum → PC**：**Receive from Spectrum** を選んで **Enable reception** を押し、Spectrum 上で `.brzx -send 192.168.1.10 "GAME.TAP"`（Classic）または `.brzxn -send 192.168.1.10 "GAME.TAP"`（Next）を実行します。アドレスはお使いの PC のものに置き換えてください。Next ではブラウザーで **seNd to PC** を選ぶこともできます。
- **Spectrum → Spectrum（`Direct Link`）**：受信側の Spectrum で `.brzx` または `.brzxn` を起動し、送信側で `.brzx -send <Spectrum_IP> "GAME.TAP"` または `.brzxn -send <Spectrum_IP> "**/*.tap"` を実行します（PC 不要）。

初めて受信を有効にすると、Windows Defender ファイアウォールまたは macOS のファイアウォールが、BridgeZX による着信接続の受け入れを許可するかどうか尋ねることがあります。プライベートネットワークでは許可してください。許可しないと、Spectrum は接続できないと報告します。

<p align="center">
  <img src="assets/readme/next-ready.png" alt="IP、ポート、保存先、SD カードの使用量を表示した Spectrum Next の待機画面" width="55%">
</p>
<p align="center"><sub>待機画面には、PC で入力する IP とポート、保存先フォルダー、SD カードの使用量が表示されます。</sub></p>

<a id="1-if-you-already-use-11x"></a>
<a id="1-updating-to-121"></a>

## 1.4 へのアップデート

> [!IMPORTANT]
> **1.3.0 からの初回更新は SD カードへ手動コピーが必要です：** `1.4.0` は新しい圧縮サーバー形式へ移行したため、`1.3.0` からネットワーク経由で直接更新できません。先に `1.4.0` デスクトップクライアントをインストールし、**Spectrum 側の両方のファイル**を一度だけ SD カードへコピーしてください。`1.4.0` 以降は、**Check Updates** と `bridgezx update` による Wi-Fi ペア更新が再び利用できます。

- **Classic**：`1.4.0` Classic パッケージの `/BIN/BRZX` と `/BIN/BRZX.BIN`。
- **Spectrum Next**：`1.4.0` Next パッケージの `/DOT/BRZXN` と `/DOT/BRZXN.BIN`。古いインストールが `/BIN` にある場合は、`/DOT` にペアをインストールした後で、古いインストール先の `BRZXN`、`BRZXN.BIN`、`BRZXN.BAK`、`BRZXN.NEW` を削除してください。NextZXOS 2.07+ では ZIP 展開後に `BRZXMENU.DOT` を一度実行してください。

`1.4.0` 導入後は、Qt の **Check Updates** や CLI の `bridgezx update --target classic|next IP` で今後のペアをネットワーク更新できます。

## BridgeZX の使い方

<a id="4-use-the-desktop-client"></a>

### デスクトップクライアント

インストール、キュー、アップデート、コマンドラインについては[デスクトップクライアントガイド](client/README.md)を参照してください。PC から Spectrum へ送信する場合、**On Spectrum** 列には送信前に各ファイルの変換後の正確なパスが表示され、各行にそれぞれの結果が表示されます。受信するには、Spectrum から送信する前に **Receive from Spectrum** と **Enable reception** を選択します。受信したファイルと結果は同じウィンドウに一覧表示されます。

<a id="5-names-and-folders"></a>

### ファイル名とフォルダー

フォルダーはキュー内の構成どおりに SD カード上に作成されます。Spectrum から送信したフォルダーは、PC 上でもサブフォルダー構成が保たれます。

- **Next** は、非対応の文字を変換したうえで長い ASCII 表記を保持します。深い階層の長いファイル名のツリーにも対応します。
- **Classic** は、esxDOS 0.9.0 以降を検出しない限り、パスの各要素を決定的な 8.3 形式の別名に短縮します。検出した場合は Next と同じ動作になります。65 文字を超える名前には引き続き 8.3 形式の別名が使われ、126 文字を超えるパスを含むキューは全体が 8.3 形式の別名で送信されます。

たとえば、`Rainbow Islands.tap` は Classic では `RAINBOW_.TAP` になり、Next では `Rainbow Islands.tap` のままです。esxDOS が名前を拒否した場合、レシーバーはそのファイルのエラーを報告します。

<a id="6-sending-many-files"></a>

### 大量のファイルの送信

PC から Spectrum へ 99 を超えるファイルを送信しても、画面上はひとつの操作として扱われます。クライアントが裏で処理を分割し、Spectrum はカウンター、合計、進捗率をそれぞれひとつに保ちます。分割された部分の間で **Preparing next batch of files...** が一瞬表示されることがありますが、これはつなぎ目であり、別の転送ではありません。

<a id="7-speed-and-remaining-time"></a>

### 速度と残り時間

`VEL` は現在の速度です。`ETA` は現在のファイルだけでなく、**キューに残っているすべて**の残り時間です。Classic では、サーバーとデスクトップのビルドが一致していれば、転送中に適したファイルを圧縮します。SD カード上のファイルは変わらず、十分に圧縮できないファイルはそのまま送られます。数値は UART、ESP のファームウェア、Wi-Fi、SD カードによって変わります。あくまでリアルタイムの計測値であり、保証値ではありません。

Classic 1.4 以降では、PC 側でも `VEL` と最終平均 `AVG` に Classic と同じ UART 受信カウンターが使われ、圧縮後のワイヤーバイト数を計測します。圧縮時はブロックまたはグループごと、非圧縮時はファイル完了時に計測値を返し、展開と SD 書き込みの時間は引き続き `TIME` と `ETA` に含まれます。旧来のレシーバーでは従来どおり総経過時間で計算します。

Classic では、これらの数値の下のグラフが 0.5 秒ごとに、転送速度に応じた高さの縦線を 1 本描きます（受信・送信とも）。いっぱいになるとスクロールします。点線は目盛りのゼロ、中間、上限を示し、上限は表示中の最高速度に合わせて変わります（右側に表示）。ファイルカウンターの横のパーセントはキュー全体の進捗です。

<a id="8-when-a-file-fails"></a>

### ファイルが失敗した場合

各ファイルは書き込み後にチェックされます。不正なファイルには `FAIL` が表示されて SD カードから削除され、キューの残りは続行し、最後の集計でエラー数が示されます。PC 側で取り消した場合やネットワークが切断された場合はクライアントがその旨を表示し、途中で終わった送信を成功として報告することはありません。

- **SD カードが 2 枚ある場合**（Next KS3、2 枚目のカードを付けた KS1/KS2、またはスロットが 2 つある divMMC）：待機中に D を押すと、もう一方のカードで受信します。保存先と使用量バーも切り替わります。バーにはドライブ名が表示されます（Next は `C:>` や `D:>`、Classic は `hd0` や `hd1`）。サーバーの更新は常に BridgeZX を起動したカード（Next では C:）に保存されます。BridgeZX を終了すると元のドライブに戻ります。
- **Next**：BREAK で実行中の転送を取り消します。待機中に BREAK を 2 回押すと NextZXOS のメニューに戻り、ESP は 115200 baud のままになるため、他の Wi-Fi 用ドットコマンドがすぐに使えます。
- **Classic**：待機中に BREAK を 2 回押すと ESP サーバーが停止し、プログラムを保ったまま BASIC に戻ります。大きなプログラムや低い `CLEAR` が RAM 32128–65280 に及んでいる場合、その状態では BREAK は無視されます。代わりに Spectrum をリセットしてください。

<a id="10-port-and-destination-folder"></a>
<a id="spectrum-commands"></a>

## Spectrum のコマンド

```text
.brzx  [-unsafe] [port] [directory]
.brzxn [-safe] [-unsafe] [port] [directory]
.brzx  -send [HOST [PORT]] "PATH|MASK"
.brzxn -send [HOST [PORT]] "PATH|MASK"
.brzx  -send -to HOST [PORT]
.brzxn -send -to HOST [PORT]
.brzxn -select "DIRECTORY"
.brzxn -send HOST
```

```basic
.brzx
.brzx 7000 /GAMES
.brzx -unsafe /SYS
.brzxn -safe 6144 /DOWNLOADS
.brzx -send 192.168.1.10 "GAME.TAP"
.brzxn -send "**/*.tap"
```

### Spectrum からの送信

| `-send` の後に指定するソース | PC にコピーされるファイル |
| --- | --- |
| `"."` | カレントディレクトリとそのサブディレクトリの内容 |
| `"*"` | カレントディレクトリのファイル（拡張子のない名前を含む） |
| `"*.tap"` | カレントディレクトリの TAP ファイル |
| `"**/*.tap"` | ここ及びサブディレクトリの TAP ファイル（相対パス付き） |
| `"GAMES/disk?.trd"` | GAMES 直下の一致するファイル（PC では GAMES の下に保存） |
| `"GAMES/**/README"` | GAMES 以下の任意の場所にある README という名前のファイル |

<details>
<summary><b><code>-send</code> のすべてのルール</b></summary>

- 既定のポートは 6144 です。転送時にポート（1–65535）を明示する場合は、HOST とソースの間に置きます。`-send pc 1942` では最後のトークンはファイル名です。`-send -to pc 1942` では保存するポートです。
- `-send -to HOST [PORT]` は転送を行わずにリスナーのアドレスを保存します。Classic は `/BIN/BRZX.CFG`、Next は `/DOT/BRZXN.CFG` を使います。Next では保存のみを行う `.brzxn -send HOST` も使えます。送信時に宛先を明示した場合も、Next では CFG が更新され、Classic では成功後に更新されます。
- 宛先が保存されている場合、`"GAME.TAP"` や `"GAMES"` のような単純な名前は引用符で囲んでください。単独の `.`、`..`、スラッシュを含むパス、ワイルドカードのパターンは引用符なしでも構いません。空白を含む名前やドライブ指定付きのパスは引用符で囲んでください。
- ASCII の英字は大文字と小文字を区別せずに照合されます。`*` はゼロ文字以上、`?` はファイル名内の任意の一文字に一致します。パターンはパスの最後の要素に適用され、その直前に単独の `**/` を置くとサブディレクトリも対象になります。
- `"GAMES"` のようにディレクトリ名を指定すると、`GAMES/` 以下のツリー全体がコピーされます。ソースはコマンドごとにひとつだけ指定してください。選択結果が空の場合は `No files to send` と表示され、接続前に終了します。
- Classic の `-send` は `BRZX.BIN` から実行され、キーを押すとプログラム、変数、UDG を保ったまま BASIC に戻ります。メモリ 32128–65280 を一時的に借用するため、プログラム、`CLEAR`、スタックがこの領域を使用している場合は `-send needs RAM 32128-65280 free` と表示し、何も変更しません。`BRZX.BIN` が古い場合は `Update BRZX.BIN for -send` と表示されます。

</details>

### Spectrum での受信

<details>
<summary><b>ポート、保存先フォルダー、モード</b></summary>

- 保存先フォルダーは、現在のドライブ上の単一の語で指定します。ドライブ文字とコロンを含むパスは拒否されます。一文字のフォルダー名の後に BASIC 文を続けるには、コロンの前に空白を入れてください（`D :PRINT 1`）。
- 既存のフォルダーは、絶対パスでも相対パスでもそのまま使われます。存在しないフォルダーは作成されます（最後の名前のみ。親フォルダーは存在している必要があります）。フォルダーを指定しない場合、ファイルはカレントディレクトリに保存されます。
- BridgeZX が保存先を選択または読み取れない場合は `DIR ERR` と表示し、受信前に停止します。終了するには、Classic ではリセットし、Next ではキーを押してください。
- `-unsafe` を指定すると、このセッションに限り `/SYS` と `/TMP` への転送を許可します。標準イメージではこの両方が保護されています。動作中のサーバーファイル（`/BIN/BRZX.BIN` または `/DOT/BRZXN.BIN`）は、常にアップデーターを通じて処理されます。
- Next では、既定の自動モードは UART/ESP リンクで確認できた場合に 2 Mbaud を使い、そうでなければ安全な速度にフォールバックします（画面に `SAFE MODE` と表示されます）。2 Mbaud でファイルの転送に失敗し続ける場合は、`-safe` で安全な速度に固定できます。影響するのは受信だけです。

</details>

クライアントの `--destination` オプションを使うと、送信全体を相対パスの下に配置できます。[コマンドラインガイド](client/README.md#4-command-line)を参照してください。

<a id="9-updates"></a>

## アップデートとセキュリティ

デスクトップクライアントは、自身、接続中の Spectrum サーバー、またはその両方を更新できます（[詳細](client/README.md#3-updates)）。Qt は、接続中のマシン用の ZIP からローダーと `.BIN` を更新または再インストールします。古いマニフェストではペイロードのみの更新になります。Spectrum は以前の `.BIN` を `.BAK` として残します。

> [!IMPORTANT]
> BridgeZX は更新対象とペイロードの完全性を検証しますが、送信者の認証は行いません。Spectrum サーバーは信頼できる LAN でのみ実行してください。

<a id="12-limits"></a>

## 制限事項

- 1 回の送信で最大 999 ファイル、1 ファイルおよびキュー合計で 4 GiB 未満（`4,294,967,295` バイト。双方で 1.4 以降が必要）。`1.4.0` の Spectrum 同士では空（`0` バイト）ファイルも直接転送できます（デスクトップのキューでは空ファイルは除外されます）。
- `1.3.0` の Spectrum 受信側へ直接送ろうとした場合は `Update receiver to 1.4.0+` と表示して更新を促します。CLI の不正な `-オプション` はパス名として扱わず拒否します。
- 失敗したファイルがあっても後続のファイルは止まりません。最終結果にはすべての失敗が一覧表示されます。
- クライアントは、タイムアウト、接続の切断、ソケットエラー、キャンセル、そしてすべてのバイトが送出された後に結果が不明になった送信を区別します。

<a id="11-command-line"></a>
<a id="13-how-it-works"></a>

## 仕組み

```mermaid
flowchart LR
  subgraph PC["PC"]
    direction TB
    GUI["Qt デスクトップアプリ"]
    CLI["bridgezx CLI"]
    ENG["共通転送エンジン"]
    GUI --> ENG
    CLI --> ENG
  end
  ENG <-->|"TCP · ポート 6144"| ESP["ESP Wi-Fi モジュール<br/>（標準の AT ファームウェア）"]
  ESP <-->|"UART"| ZX["Spectrum サーバー<br/>BRZX · BRZXN"]
  ZX <--> SD[("SD カード<br/>esxDOS · NextZXOS")]
  ESP <-.->|"Direct Link · TCP 6144<br/>Spectrum ↔ Spectrum"| PEER["別の Spectrum<br/>ESP + BRZX / BRZXN"]
```

- **デスクトップクライアント**：Qt のウィンドウと Python のコマンドラインは同じエンジン（`client/bridgezx/transfer.py`）を呼び出します。ウィンドウは単なるアダプターです。
- **Spectrum サーバー**：ペイロード（`BRZX.BIN` / `BRZXN.BIN`）を `#8000` に読み込むローダー（`BRZX` / `BRZXN`）です。ペイロードには `-send` の送信機能も含まれます。Classic と Next は別々のビルドで、それぞれ独自の UART ドライバー、名前の規則、シグネチャーを持ちます。
- **ESP モジュール**：もともと搭載されている AT ファームウェアをそのまま使う TCP–UART ブリッジです。BridgeZX のコードはその上では一切動作しません。
- **esxDOS / NextZXOS**：サーバーを読み込み、SD カードに書き込みます。

アカウントもクラウドも不要で、ウィンドウを閉じた後に PC 上で動き続けるものもありません。

<details>
<summary><b>転送の流れ</b></summary>

1. クライアントはキューを作成し、サイズと名前をチェックして、各エントリの Spectrum 上のパスを決定します。
2. ポート `6144`（または指定したポート）への TCP 接続をひとつ開き、最大 99 ファイルのマニフェストを送信します。
3. Spectrum はフォルダーを作成し、各ファイルを受け入れて書き込み、CRC-16/CCITT をチェックして `OK` または `ER` を返します。
4. ファイルが残っていれば、クライアントは新しい接続で次のマニフェストを送信します。Spectrum はすべてのマニフェストをひとつの操作として扱うため、番号、合計、最終集計はリセットされません。
5. クライアントからのキャンセルは操作と対応付けられています。Spectrum は、たまたまソケット上にあるものではなく、まさにその操作を停止します。

ペア更新では、クライアントはまずローダーを通常の `BRZX.LDR` または `BRZXN.LDR` ファイルとして送り、続いてペイロードを送ります。Spectrum は `.NEW` ファイルを検証し、古い `.BIN` を `.BAK` として残し、新しいファイルをインストールして応答した後に再起動します。クライアントは再起動したサーバーに問い合わせてバージョンを確認します。

フレーミングは Alex Nihirash 氏の [LAIN](https://github.com/nihirash/Lain) に由来します。キュー、ファイル名、アップデート、Classic/Next の分割は BridgeZX 独自のものです。

</details>

<a id="14-build-from-source"></a>

## ソースからのビルド

開発は [`BridgeZXadv`](https://github.com/IgnacioMonge/BridgeZXadv) で行われ、公開パッケージは [`BridgeZX`](https://github.com/IgnacioMonge/BridgeZX) から公開されます。サーバーのビルドには GNU Make と `sjasmplus` が必要です。

```bash
git submodule update --init vendor/UartZX
make -C server brzx next-poc senders
python3 -m pip install z80==1.2.0
make -C server test
```

（個別テストには `python3 -m unittest discover -s server/tests -v` も引き続き使えます。`make -C server test` はビルド後に `server/run_tests.py` で全テストを並列実行します。）

テストスイートは、ソースのチェックとビルド済みバイナリの実行を組み合わせています。ペイロードがない場合は該当するテストがスキップされ、古いペイロードがある場合は `Stale server binaries` で失敗します。ハードウェアのタイミング、割り込み、SD カードはエミュレートしないため、自動テストは実機の Spectrum での動作確認の代わりにはなりません。クライアントの開発、テスト、ネイティブパッケージの作成については[クライアントガイド](client/README.md)を参照してください。

| パス | 内容 |
|---|---|
| `client/bridgezx/` | 転送エンジン、プロトコル、ファイル名、CRC、アップデート |
| `client/bridgezx/gui/` | Qt ウィンドウ |
| `server/` | Z80 のローダーとペイロード（既定は Classic） |
| `server/build/next/` | `make -C server next-poc` で生成される Next ビルド |
| `client/tests/`、`server/tests/` | ユニットテストとソースガード |

<a id="15-credits"></a>

## クレジット

BridgeZX は [Alex Nihirash](https://github.com/nihirash/Lain) 氏による LAIN 転送プロトコルを使用しています。Next ビルドの 64 カラムフォントは、Shrek / MB Maniax による Bow Commander のものです。

<p align="center">
  <img src="assets/readme/divider.svg" alt="" width="114"><br><br>
  Copyright © 2025–2026 M. Ignacio Monge García · <a href="LICENSE">MIT ライセンス</a><br>
  <a href="#top">ページの先頭へ ↑</a>
</p>
