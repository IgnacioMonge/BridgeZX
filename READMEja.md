<a id="top"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/readme/hero-light.svg">
    <img src="assets/readme/hero-light.svg" alt="BridgeZX 1.3 Round Trip：PC と ZX Spectrum の間で Wi-Fi による双方向のファイル転送" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/IgnacioMonge/BridgeZX/releases/latest"><img src="https://img.shields.io/badge/release-1.3.0%20%C2%B7%20Round%20Trip-00b4e6?style=flat-square&labelColor=1f2328" alt="Release 1.3.0, Round Trip"></a>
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

**BridgeZX** は、Wi-Fi を使って PC と ZX Spectrum の SD カードの間でファイルを転送します。対象は、divMMC または ZX-Uno と ESP モジュールを備えた Classic、または Spectrum Next です。ケーブルもカードの差し替えも不要です。PC でファイルをキューに入れれば Spectrum に現れ、Spectrum でファイルを選べば PC に届きます。PC 側は Windows・macOS・Linux 向けの Qt アプリケーションと Python のコマンドライン、Spectrum 側は小さなドットコマンドです。

<a id="new-in-120--blazing-star"></a>
<a id="new-in-13--round-trip"></a>

## 1.3 の新機能 — Round Trip

ブリッジが双方向に通じるようになりました。Spectrum からファイルやフォルダー全体を PC に送り返せます。画面も、チェックも、デスクトップのウィンドウも同じです。

<p align="center">
  <img src="assets/readme/round-trip.webp" alt="Qt デスクトップクライアントが Spectrum Next にキューを送信し、続いて Next が .brzxn -send でファイルを送り返す様子" width="100%">
</p>
<p align="center"><sub>双方向の実際のキャプチャー（Spectrum を大きく、送信側を左に表示）：デスクトップクライアントが Spectrum Next（エミュレーション）に送信し、続いて Next が <code>.brzxn -send</code> でファイルを送り返します。</sub></p>

- **Spectrum から送信**：Classic では `.brzx -send`、Next では `.brzxn -send` を実行すると、ファイル一覧と進捗バーを備えた BridgeZX の画面が開きます。どちらも最後に使った PC を記憶するため、次回以降の送信ではファイルまたはフォルダーを指定するだけで済みます。
- **Next ブラウザーとの統合**：NextZXOS 2.07+ で `BRZXMENU.DOT` を一度開くと、ファイルブラウザーにファイルとフォルダー用の **seNd to PC** と、フォルダー用の **Filter...**（ファイル名マスク、サブフォルダーを含めるかどうかを選択可）が追加されます。初回の送信時には、送信先の PC とポート（既定値 6144）を尋ねられます。
- **フォルダー全体**：送信ごとにサブフォルダーを含めて最大 999 ファイルまで送れ、PC 側でツリーが再現されます。空のフォルダー、ドットで始まるフォルダー、隠しフォルダー、システムフォルダーはスキップされます。
- **受信の確認**：CRC-16 と PC からの受領通知により、確認済み・拒否・不確定の結果を区別します。再送したファイルは、CRC チェックに合格した場合にのみ PC 上のコピーを置き換えます。
- **ひとつのウィンドウで双方向**：Qt クライアントで **Receive from Spectrum** と **Enable reception** を選びます。ファイルは Downloads/BridgeZX または記憶されたフォルダーに保存され、**Open folder** で表示できます。
- **高速化**：ESP が対応していれば Next は 2 Mbaud で送信し、対応していなければ 115200 baud にフォールバックします。Classic は大きなブロックをはるかに少ない CPU サイクルで送信し、ファイルマスクの照合も両機種で高速になりました。
- **UART ドライバー**：両方の Spectrum が [UartZX](https://github.com/IgnacioMonge/UartZX) を通じて ESP を制御するようになりました。divMMC/ZX-Uno と Next で共通の、私たちの Z80 UART ドライバーです。Next は現在のブロックを SD カードに書き込みながら次の 2 KiB ブロックを要求し、応答を UART 割り込みで受け取り、フレーミングエラーとオーバーフローエラーを保持します。失敗するのは該当ファイルだけで、壊れたストリームは ESP のリセットで復旧します。実機では、Next からコンピューターへの送信で約 96 KiB/s を記録しました。
- **Classic の長いファイル名**：esxDOS 0.9.0 以降で長いファイル名を有効にしている（`LFN=1`）場合、Classic は双方向で長いファイル名を保持し、起動時に `LFN SUPPORTED` と表示します。Latin-1 のアクセント付き文字を含む名前は ASCII で送信されます（`Ñandú.txt` は `Nandu.txt` になります）。古い esxDOS では 8.3 の別名のままです。
- **対になったアップデート**：インストール済みのレシーバーが対応していれば、Qt と CLI はローダーとペイロードをネットワーク経由でまとめてインストールします。

すべての変更点は[変更履歴](CHANGELOG.md)をご覧ください。

## 主な特長

<table>
  <tr>
    <td width="33%" valign="top">
      <h3>⇄ 双方向</h3>
      PC → Spectrum はデスクトップのキューから、Spectrum → PC は <code>-send</code> または Next のブラウザーから行えます。
    </td>
    <td width="33%" valign="top">
      <h3>▦ 最大 999 ファイル</h3>
      裏でクライアントがいくつのマニフェストを使っても、操作もカウンターも進捗バーもひとつだけです。
    </td>
    <td width="33%" valign="top">
      <h3>✓ 検証済み</h3>
      すべてのファイルを CRC-16 でチェックします。不正なファイルは報告されて削除され、キューの残りはそのまま続行します。
    </td>
  </tr>
  <tr>
    <td width="33%" valign="top">
      <h3>Aa 本来のファイル名</h3>
      Next は長いファイル名を保持します。Classic は 8.3 形式の別名で書き込み、esxDOS 0.9.0 以降では長いファイル名で書き込みます。
    </td>
    <td width="33%" valign="top">
      <h3>» 肝心なところで高速</h3>
      Next では 2 Mbaud の UART、Classic への送信では自動圧縮を使い、リアルタイムの速度とキュー全体の ETA を表示します。
    </td>
    <td width="33%" valign="top">
      <h3>↻ 自動アップデート</h3>
      デスクトップクライアントは自身と Spectrum サーバーを更新し、以前のサーバーを <code>.BAK</code> として残します。
    </td>
  </tr>
</table>

## 動作の様子

以下の画面はすべて、1.3.0 ビルドを ZEsarUX エミュレーター上でエミュレートした ESP モジュールとともに動かし、実際のデスクトップクライアントで操作した実キャプチャーです。エミュレーター上の速度は実機の数値ではありません。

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

初めて受信を有効にすると、Windows Defender ファイアウォールまたは macOS のファイアウォールが、BridgeZX による着信接続の受け入れを許可するかどうか尋ねることがあります。プライベートネットワークでは許可してください。許可しないと、Spectrum は接続できないと報告します。

<p align="center">
  <img src="assets/readme/next-ready.png" alt="IP、ポート、保存先、SD カードの使用量を表示した Spectrum Next の待機画面" width="55%">
</p>
<p align="center"><sub>待機画面には、PC で入力する IP とポート、保存先フォルダー、SD カードの使用量が表示されます。</sub></p>

<a id="1-if-you-already-use-11x"></a>
<a id="1-updating-to-121"></a>

## 1.3 へのアップデート

1.3.0 のデスクトップクライアントをインストールし、各マシンで **Spectrum 側の両方のファイル**（ローダーとペイロード）を置き換えてください。1.2.x からのアップグレードでも同様です。

- **Classic**：Classic パッケージの `/BIN/BRZX` と `/BIN/BRZX.BIN`。
- **Spectrum Next**：Next パッケージの `/DOT/BRZXN` と `/DOT/BRZXN.BIN`。古いインストールが `/BIN` にある場合は、`/DOT` にペアをインストールした後で、古いインストール先の `BRZXN`、`BRZXN.BIN`、`BRZXN.BAK`、`BRZXN.NEW` を削除してください。

Qt の **Check Updates** は、公開されたペアをネットワーク経由でインストールします。対応するビルドが PC 上にあれば、CLI でも `bridgezx update --target classic IP` または `bridgezx update --target next IP` で同じことができます。初めてインストールする場合や、古い Classic レシーバーが大きなペイロードを受け付けない場合は、ペアを SD カードにコピーしてください。Next のマスクセレクターには、BIN がすでに最新であっても、同じビルドのローダーが必要です。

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

PC から Spectrum へ 99 を超えるファイルを送信しても、画面上はひとつの操作として扱われます。クライアントが裏で処理を分割し、Spectrum はカウンター、合計、進捗バーをそれぞれひとつに保ちます。分割された部分の間で **Preparing next batch of files...** が一瞬表示されることがありますが、これはつなぎ目であり、別の転送ではありません。

<a id="7-speed-and-remaining-time"></a>

### 速度と残り時間

`VEL` は現在の速度です。`ETA` は現在のファイルだけでなく、**キューに残っているすべて**の残り時間です。Classic では、サーバーとデスクトップのビルドが一致していれば、転送中に適したファイルを圧縮します。SD カード上のファイルは変わらず、十分に圧縮できないファイルはそのまま送られます。数値は UART、ESP のファームウェア、Wi-Fi、SD カードによって変わります。あくまでリアルタイムの計測値であり、保証値ではありません。

<a id="8-when-a-file-fails"></a>

### ファイルが失敗した場合

各ファイルは書き込み後にチェックされます。不正なファイルには `FAIL` が表示されて SD カードから削除され、キューの残りは続行し、最後の集計でエラー数が示されます。PC 側で取り消した場合やネットワークが切断された場合はクライアントがその旨を表示し、途中で終わった送信を成功として報告することはありません。

- **Next**：BREAK で実行中の転送を取り消します。待機中に BREAK を押すと NextZXOS のメニューに戻り、ESP は 115200 baud のままになるため、他の Wi-Fi 用ドットコマンドがすぐに使えます。
- **Classic**：待機中に BREAK を押すと ESP サーバーが停止し、プログラムを保ったまま BASIC に戻ります。大きなプログラムや低い `CLEAR` が RAM 32128–65280 に及んでいる場合、その状態では BREAK は無視されます。代わりに Spectrum をリセットしてください。

<a id="10-port-and-destination-folder"></a>
<a id="spectrum-commands"></a>

## Spectrum のコマンド

```text
.brzx  [-unsafe] [port] [directory]
.brzxn [-fast|-safe] [-unsafe] [port] [directory]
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
- Next では、既定の自動モードは UART/ESP リンクで確認できた場合に 2 Mbaud を使い、そうでなければ安全な速度にフォールバックします（画面に `SAFE MODE` と表示されます）。`-fast` と `-safe` でどちらかのモードを強制できます。

</details>

クライアントの `--destination` オプションを使うと、送信全体を相対パスの下に配置できます。[コマンドラインガイド](client/README.md#4-command-line)を参照してください。

<a id="9-updates"></a>

## アップデートとセキュリティ

デスクトップクライアントは、自身、接続中の Spectrum サーバー、またはその両方を更新できます（[詳細](client/README.md#3-updates)）。Qt は、接続中のマシン用の ZIP からローダーと `.BIN` を更新または再インストールします。古いマニフェストではペイロードのみの更新になります。Spectrum は以前の `.BIN` を `.BAK` として残します。

> [!IMPORTANT]
> BRXQ v3 は更新対象とペイロードの完全性を検証しますが、送信者の認証は行いません。Spectrum サーバーは信頼できる LAN でのみ実行してください。

<a id="12-limits"></a>

## 制限事項

- 送信ごとに最大 999 ファイル、ファイルごとに最大 2 MiB。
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
python3 -m unittest discover -s server/tests -v
```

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
