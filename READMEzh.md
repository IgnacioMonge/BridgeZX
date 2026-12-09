<a id="top"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/readme/hero-light.svg">
    <img src="assets/readme/hero-light.svg" alt="BridgeZX 1.3 Round Trip：通过 Wi-Fi 在电脑与 ZX Spectrum 之间双向传输文件" width="100%">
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
  <b>简体中文</b> ·
  <a href="READMEja.md">日本語</a> ·
  <a href="READMEpl.md">Polski</a>
</p>

<p align="center">
  <a href="https://github.com/IgnacioMonge/BridgeZX/releases/latest"><b>下载</b></a> ·
  <a href="#quick-start">快速入门</a> ·
  <a href="#spectrum-commands">Spectrum 命令</a> ·
  <a href="client/README.md">桌面客户端指南（英文）</a> ·
  <a href="CHANGELOG.md">更新日志</a>
</p>

<br>

**BridgeZX** 通过 Wi-Fi 在电脑与 ZX Spectrum 的 SD 卡之间传输文件，支持配备 divMMC 或 ZX-Uno 及 ESP 模块的 Classic，以及 Spectrum Next。无需线缆，也无需来回插拔存储卡：在电脑上把文件加入队列，文件就会出现在 Spectrum 上；在 Spectrum 上选择文件，文件就会传到电脑上。电脑端是适用于 Windows、macOS 和 Linux 的 Qt 应用，另有 Python 命令行工具；Spectrum 端是一个小巧的 dot 命令。

<a id="new-in-120--blazing-star"></a>
<a id="new-in-13--round-trip"></a>

## 1.3 新功能 — Round Trip

这座桥现在可以双向通行。Spectrum 能够把文件乃至整个文件夹发回电脑：界面相同，检查相同，桌面窗口也相同。

<p align="center">
  <img src="assets/readme/round-trip.webp" alt="Qt 桌面客户端向 Spectrum Next 发送队列，随后 Next 使用 .brzxn -send 将文件发回" width="100%">
</p>
<p align="center"><sub>真实录屏，双向传输，Spectrum 以大画面显示，发送方在左侧：桌面客户端向 Spectrum Next（模拟）发送文件，随后 Next 使用 <code>.brzxn -send</code> 将文件发回。</sub></p>

- **从 Spectrum 发送**：Classic 上的 `.brzx -send` 和 Next 上的 `.brzxn -send` 会打开 BridgeZX 界面，显示文件表和进度条。两者都会记住上次使用的电脑，之后发送时只需指定文件或文件夹。
- **集成到 Next 浏览器**：在 NextZXOS 2.07+ 上打开一次 `BRZXMENU.DOT`，文件浏览器便会为文件和文件夹添加 **seNd to PC**，为文件夹添加 **Filter...**（文件名掩码，可选择是否包含子文件夹）。首次发送时会询问目标电脑和端口（默认 6144）。
- **整个文件夹**：每次发送最多 999 个文件，包括子文件夹；电脑端会重建目录树。空文件夹、以点开头的文件夹、隐藏文件夹和系统文件夹会被跳过。
- **确认接收**：借助 CRC-16 和电脑返回的回执，可以区分已确认、被拒绝和不确定的结果。重新发送的文件只有在 CRC 校验通过后才会替换电脑上的副本。
- **一个窗口，双向传输**：在 Qt 客户端中依次选择 **Receive from Spectrum** 和 **Enable reception**；文件会保存到 Downloads/BridgeZX 或记住的文件夹，**Open folder** 可直接打开查看。
- **更快**：ESP 支持时，Next 以 2 Mbaud 发送，否则回退到 115200 波特。Classic 发送大数据块所需的 CPU 周期大幅减少，两种机型上的文件掩码匹配也更快。
- **UART 驱动**：两种 Spectrum 现在都通过 [UartZX](https://github.com/IgnacioMonge/UartZX) 驱动 ESP，这是我们为 divMMC/ZX-Uno 和 Next 共用的 Z80 UART 驱动。Next 在把当前数据块写入 SD 卡的同时请求下一个 2 KiB 块，用 UART 中断接收应答，并锁存帧错误和溢出错误：只有受影响的文件会失败，损坏的数据流通过重置 ESP 恢复。在真机上，Next 向电脑发送的速度约为 96 KiB/s。
- **Classic 支持长文件名**：使用 esxDOS 0.9.0 或更高版本并开启长文件名（`LFN=1`）时，Classic 在两个方向上都保留长文件名，并在启动时显示 `LFN SUPPORTED`。含 Latin-1 重音字母的文件名以纯 ASCII 发送（`Ñandú.txt` 变为 `Nandu.txt`）。较旧的 esxDOS 版本仍使用 8.3 别名。
- **配套更新**：当已安装的接收端支持时，Qt 和 CLI 会通过网络同时安装加载器和有效载荷。

完整列表见[更新日志](CHANGELOG.md)。

## 亮点

<table>
  <tr>
    <td width="33%" valign="top">
      <h3>⇄ 双向传输</h3>
      电脑 → Spectrum 使用桌面队列，Spectrum → 电脑使用 <code>-send</code> 或 Next 浏览器。
    </td>
    <td width="33%" valign="top">
      <h3>▦ 最多 999 个文件</h3>
      无论客户端在后台需要多少份清单，都只有一次操作、一个计数器和一个进度条。
    </td>
    <td width="33%" valign="top">
      <h3>✓ 可靠校验</h3>
      每个文件都经过 CRC-16 校验。损坏的文件会被报告并删除，队列中的其余文件继续传输。
    </td>
  </tr>
  <tr>
    <td width="33%" valign="top">
      <h3>Aa 真实文件名</h3>
      Next 保留长文件名。Classic 写入 8.3 别名，在 esxDOS 0.9.0 及更高版本上则写入长文件名。
    </td>
    <td width="33%" valign="top">
      <h3>» 关键之处更快</h3>
      Next 上使用 2 Mbaud UART，向 Classic 发送时自动压缩，并实时显示速度和整个队列的 ETA。
    </td>
    <td width="33%" valign="top">
      <h3>↻ 自动更新</h3>
      桌面客户端可以更新自身和 Spectrum 服务端，并将旧版服务端保留为 <code>.BAK</code>。
    </td>
  </tr>
</table>

## 实际效果

下面的每个画面都是 1.3.0 版本的真实截图：在 ZEsarUX 模拟器中运行，配合模拟的 ESP 模块，并由真实的桌面客户端驱动。模拟器中的速度不代表硬件实测数据。

<p align="center">
  <img src="assets/readme/classic-round-trip.webp" alt="Qt 桌面客户端向 Classic ZX Spectrum 发送由多个文件夹组成的队列，随后 Classic 使用 .brzx -send 将其发回" width="100%">
</p>
<p align="center"><sub>电脑 ↔ Classic，Spectrum 以大画面显示，发送方在左侧：桌面队列发送到 Classic，随后 <code>.brzx -send</code> 将整个文件夹树发回。</sub></p>

<table>
  <tr>
    <td width="50%" align="center">
      <img src="assets/readme/classic-receive.webp" alt="Classic ZX Spectrum 接收一个包含 13 个文件、分布在多个文件夹中的队列" width="100%"><br>
      <sub><b>Classic</b> 接收 7 个文件夹中的 13 个文件（8.3 文件名）</sub>
    </td>
    <td width="50%" align="center">
      <img src="assets/readme/next-receive.webp" alt="Spectrum Next 接收带长文件名的队列，并显示速度图表" width="100%"><br>
      <sub><b>Next</b> 接收长文件名文件，并实时显示速度图表</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="assets/readme/next-send.webp" alt="Spectrum Next 向电脑发送八个 TAP 文件" width="100%"><br>
      <sub><b>Next → 电脑</b>：<code>.brzxn -send</code> 配合 <code>*.TAP</code> 掩码</sub>
    </td>
    <td width="50%" align="center">
      <img src="assets/readme/desktop-receive.png" alt="从 Spectrum 接收文件后的 Qt 桌面客户端" width="100%"><br>
      <sub><b>桌面端</b>处于 <i>Receive from Spectrum</i> 模式</sub>
    </td>
  </tr>
</table>

<a id="2-what-you-need"></a>

## 所需条件

| | 要求 |
|---|---|
| **Classic** | 配备 divMMC 或 ZX-Uno 及 ESP Wi-Fi 模块的 ZX Spectrum |
| **Next** | Spectrum Next；浏览器操作需要 NextZXOS 2.07+ |
| **电脑** | Windows、macOS 或 Linux 桌面安装包，或用于从源码运行的 Python 3.10+ |
| **网络** | 电脑与 Spectrum 位于同一受信任网络；默认使用 TCP 端口 `6144` |

各桌面平台的安装说明见[桌面客户端指南](client/README.md)。

<a id="3-install"></a>
<a id="quick-start"></a>

## 快速入门

**1 · 下载**：从[最新发布版](https://github.com/IgnacioMonge/BridgeZX/releases/latest)获取适用于你的机器的软件包。Classic 和 Next 服务端是不同的软件包，请勿混用其中的文件。

| 内容 | 适用于 | 文件 |
|---|---|---|
| Classic 服务端 | 配备 divMMC / ZX-Uno 的 ZX | `BridgeZX-<version>-ZX.zip` |
| Next 服务端 | Spectrum Next | `BridgeZX-<version>-Next.zip` |
| 桌面客户端 | Windows、macOS、Linux | 见[客户端指南](client/README.md) |

**2 · 在 Spectrum 上安装。**

<details open>
<summary><b>Classic</b> — 将两个文件都复制到 <code>/BIN</code></summary>

```text
/BIN/BRZX
/BIN/BRZX.BIN
```

在 BASIC 中启动接收端：

```basic
.brzx
```

</details>

<details open>
<summary><b>Spectrum Next</b> — 将 ZIP 解压到 SD 卡根目录</summary>

```text
/DOT/BRZXN
/DOT/BRZXN.BIN
/BRZXMENU.DOT
```

在 NextZXOS 2.07 或更高版本上，从浏览器打开一次 `BRZXMENU.DOT` 即可添加发送操作。使用以下命令启动接收端：

```basic
.brzxn
```

</details>

**3 · 传输。**

- **电脑 → Spectrum**：在桌面客户端中选择 **Send to Spectrum**，输入 Spectrum 屏幕上显示的 IP，添加文件或文件夹，然后点击 **Send queue**。
- **Spectrum → 电脑**：选择 **Receive from Spectrum** 并点击 **Enable reception**，然后在 Spectrum 上运行 `.brzx -send 192.168.1.10 "GAME.TAP"`（Classic）或 `.brzxn -send 192.168.1.10 "GAME.TAP"`（Next），并将其中的地址换成你的电脑地址。在 Next 上也可以在浏览器中选择 **seNd to PC**。

首次启用接收时，Windows Defender 防火墙或 macOS 防火墙可能会询问是否允许 BridgeZX 接受传入连接。请在你的专用网络上允许；否则 Spectrum 会报告无法连接。

<p align="center">
  <img src="assets/readme/next-ready.png" alt="Spectrum Next 空闲界面，显示 IP、端口、目标文件夹和 SD 卡使用情况" width="55%">
</p>
<p align="center"><sub>空闲界面显示需要在电脑上输入的 IP 和端口、目标文件夹以及 SD 卡使用情况。</sub></p>

<a id="1-if-you-already-use-11x"></a>
<a id="1-updating-to-121"></a>

## 升级到 1.3

安装 1.3.0 桌面客户端，并在每台机器上替换 **Spectrum 端的两个文件**（加载器和有效载荷），从 1.2.x 升级时也不例外：

- **Classic**：Classic 软件包中的 `/BIN/BRZX` 和 `/BIN/BRZX.BIN`。
- **Spectrum Next**：Next 软件包中的 `/DOT/BRZXN` 和 `/DOT/BRZXN.BIN`。如果旧版本安装在 `/BIN` 中，请在 `/DOT` 中装好这对文件后，删除旧位置中的 `BRZXN`、`BRZXN.BIN`、`BRZXN.BAK` 和 `BRZXN.NEW`。

Qt 中的 **Check Updates** 会通过网络安装已发布的文件对；当电脑上有对应的构建时，CLI 可以用 `bridgezx update --target classic IP` 或 `bridgezx update --target next IP` 完成同样的操作。首次安装时，或旧版 Classic 接收端拒绝较大的有效载荷时，请将这对文件复制到 SD 卡。即使 BIN 已是最新版本，Next 的掩码选择器也需要同一构建中的加载器。

## 使用 BridgeZX

<a id="4-use-the-desktop-client"></a>

### 桌面客户端

安装、队列、更新和命令行的说明见[桌面客户端指南](client/README.md)。从电脑向 Spectrum 发送时，**On Spectrum** 列会在发送前显示每个文件调整后的确切路径，每一行都会报告各自的结果。如需接收，请在从 Spectrum 发送之前选择 **Receive from Spectrum** 和 **Enable reception**；同一窗口会列出已接收的文件和结果。

<a id="5-names-and-folders"></a>

### 文件名与文件夹

文件夹会按照队列中的结构在 SD 卡上创建；从 Spectrum 发送的文件夹在电脑上会保留其子文件夹。

- **Next** 在调整不受支持的字符后保留长 ASCII 拼写，包括层级很深的长文件名目录树。
- **Classic** 会将路径的每一部分缩短为确定性的 8.3 别名，除非检测到 esxDOS 0.9.0 或更高版本，此时其行为与 Next 相同。超过 65 个字符的名称仍使用 8.3 别名；如果队列中有路径超过 126 个字符，整个队列都会以 8.3 别名发送。

例如，`Rainbow Islands.tap` 在 Classic 上会变为 `RAINBOW_.TAP`，在 Next 上则保持为 `Rainbow Islands.tap`。如果 esxDOS 拒绝某个名称，接收端会报告该文件的错误。

<a id="6-sending-many-files"></a>

### 发送大量文件

从电脑向 Spectrum 发送超过 99 个文件时，屏幕上仍显示为一次操作。客户端在后台拆分任务；Spectrum 始终只有一个计数器、一个总数和一个进度条。在各部分之间，你可能会短暂看到 **Preparing next batch of files...** ——这是衔接过程，并不是第二次传输。

<a id="7-speed-and-remaining-time"></a>

### 速度与剩余时间

`VEL` 是当前速度。`ETA` 是**队列中所有剩余内容**的剩余时间，而不仅仅是当前文件。在 Classic 上，服务端与桌面端版本匹配时，会在传输过程中压缩适合压缩的文件；SD 卡上的文件保持不变，压缩效果不足的文件则按原样传输。这些数值取决于 UART、ESP 固件、Wi-Fi 和 SD 卡：它们是实时读数，而非承诺。

<a id="8-when-a-file-fails"></a>

### 文件传输失败时

每个文件写入后都会经过校验。损坏的文件会被标记为 `FAIL` 并从 SD 卡中删除，队列中的其余文件继续传输，最终摘要会统计错误数。如果你从电脑端取消或网络中断，客户端会如实报告；它绝不会把未完成的发送报告为成功。

- **Next**：BREAK 可取消正在进行的传输。空闲时按 BREAK 会返回 NextZXOS 菜单，并让 ESP 保持在 115200 波特，因此其他 Wi-Fi dot 命令可以立即使用。
- **Classic**：空闲时按 BREAK 会停止 ESP 服务端并返回 BASIC，你的程序保持完好。如果大型程序或较低的 `CLEAR` 占用了 RAM 32128–65280，此时 BREAK 会被忽略；请改为复位 Spectrum。

<a id="10-port-and-destination-folder"></a>
<a id="spectrum-commands"></a>

## Spectrum 命令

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

### 从 Spectrum 发送

| `-send` 后的源 | 复制到电脑的文件 |
| --- | --- |
| `"."` | 当前目录及其子目录中的内容 |
| `"*"` | 当前目录中的文件，包括无扩展名的文件 |
| `"*.tap"` | 当前目录中的 TAP 文件 |
| `"**/*.tap"` | 当前目录及子目录中的 TAP 文件，保留相对路径 |
| `"GAMES/disk?.trd"` | GAMES 中直接匹配的文件，保存到电脑上的 GAMES 下 |
| `"GAMES/**/README"` | GAMES 下任意位置名为 README 的文件 |

<details>
<summary><b><code>-send</code> 的全部规则</b></summary>

- 默认端口为 6144。传输时，显式指定的端口（1–65535）放在 HOST 与源之间。在 `-send pc 1942` 中，最后一项是文件名；在 `-send -to pc 1942` 中，它是要保存的端口。
- `-send -to HOST [PORT]` 只保存监听端地址，不进行传输。Classic 使用 `/BIN/BRZX.CFG`，Next 使用 `/DOT/BRZXN.CFG`。Next 还接受仅用于保存的 `.brzxn -send HOST`。在发送命令中显式指定目标时，Next 仍会更新 CFG；Classic 则在发送成功后更新。
- 已保存目标时，普通名称（如 `"GAME.TAP"` 或 `"GAMES"`）需要加引号。单独的 `.`、`..`、含斜杠的路径或通配符模式可以不加引号。含空格的名称和带驱动器前缀的路径需要加引号。
- ASCII 字母匹配时不区分大小写；`*` 匹配零个或多个字符，`?` 匹配文件名中的单个字符。模式作用于路径的最后一部分；紧挨在其前面的单个 `**/` 会把子目录也包括在内。
- 指定目录名（如 `"GAMES"`）会复制 `GAMES/` 下的整个目录树。每条命令只能使用一个源。选择为空时会报告 `No files to send`，并在连接前结束。
- Classic 的 `-send` 从 `BRZX.BIN` 运行，按任意键后返回 BASIC，程序、变量和 UDG 均保持完好。它会借用 32128–65280 的内存；如果程序、`CLEAR` 或堆栈占用了这段内存，会显示 `-send needs RAM 32128-65280 free` 且不做任何更改。若 `BRZX.BIN` 是旧版本，则显示 `Update BRZX.BIN for -send`。

</details>

### 在 Spectrum 上接收

<details>
<summary><b>端口、目标文件夹与模式</b></summary>

- 目标文件夹是当前驱动器上的单个词。带驱动器字母和冒号的路径会被拒绝。如需在单字母文件夹名后接 BASIC 语句，请在冒号前加一个空格（`D :PRINT 1`）。
- 已存在的文件夹（绝对或相对路径）会直接使用。不存在的文件夹会被创建（仅创建最后一级；父文件夹必须已存在）。未指定文件夹时，文件会保存到当前目录。
- 如果 BridgeZX 无法选择或读取目标位置，会显示 `DIR ERR` 并在接收前停止。退出时，Classic 需复位，Next 按任意键即可。
- `-unsafe` 允许在本次会话中向 `/SYS` 和 `/TMP` 传输；标准镜像会保护这两个目录。正在运行的服务端文件（`/BIN/BRZX.BIN` 或 `/DOT/BRZXN.BIN`）始终通过更新程序处理。
- 在 Next 上，默认的自动模式会在 UART/ESP 链路验证通过时使用 2 Mbaud，否则回退到安全速率（屏幕上显示 `SAFE MODE`）。`-fast` 和 `-safe` 可强制使用其中一种模式。

</details>

客户端的 `--destination` 选项可将整次发送放到某个相对路径下；参见[命令行指南](client/README.md#4-command-line)。

<a id="9-updates"></a>

## 更新与安全

桌面客户端可以更新自身、已连接的 Spectrum 服务端，或两者都更新（[详情](client/README.md#3-updates)）。Qt 会从对应已连接机器的 ZIP 中更新或重新安装加载器和 `.BIN`；旧版清单仅提供有效载荷更新。Spectrum 会将之前的 `.BIN` 保留为 `.BAK`。

> [!IMPORTANT]
> BRXQ v3 会校验更新目标和有效载荷的完整性，但不会验证发送方的身份。请仅在受信任的局域网中运行 Spectrum 服务端。

<a id="12-limits"></a>

## 限制

- 每次发送最多 999 个文件，每个文件最大 2 MiB。
- 某个文件失败不会中断其后的文件；最终结果会列出每一处失败。
- 客户端能够区分超时、连接关闭、套接字错误、取消，以及在所有字节都已发出后结果变为未知的发送。

<a id="11-command-line"></a>
<a id="13-how-it-works"></a>

## 工作原理

```mermaid
flowchart LR
  subgraph PC["电脑"]
    direction TB
    GUI["Qt 桌面应用"]
    CLI["bridgezx CLI"]
    ENG["共享传输引擎"]
    GUI --> ENG
    CLI --> ENG
  end
  ENG <-->|"TCP · 端口 6144"| ESP["ESP Wi-Fi 模块<br/>（原厂 AT 固件）"]
  ESP <-->|"UART"| ZX["Spectrum 服务端<br/>BRZX · BRZXN"]
  ZX <--> SD[("SD 卡<br/>esxDOS · NextZXOS")]
```

- **桌面客户端**：Qt 窗口和 Python 命令行调用同一个引擎（`client/bridgezx/transfer.py`）；窗口只是一层适配。
- **Spectrum 服务端**：一个加载器（`BRZX` / `BRZXN`），负责将有效载荷（`BRZX.BIN` / `BRZXN.BIN`）加载到 `#8000`。有效载荷还包含 `-send` 发送程序。Classic 和 Next 是相互独立的构建，各有自己的 UART 驱动、命名规则和签名。
- **ESP 模块**：一个 TCP 到 UART 的桥接器，使用模块上已有的任意 AT 固件。模块上不运行任何 BridgeZX 代码。
- **esxDOS / NextZXOS**：加载服务端并写入 SD 卡。

没有账户，没有云服务，关闭窗口后电脑上也不会留下任何运行中的程序。

<details>
<summary><b>一次传输的完整步骤</b></summary>

1. 客户端构建队列，检查大小和名称，并为每个条目推导出 Spectrum 路径。
2. 它与端口 `6144`（或你指定的端口）建立一个 TCP 连接，并发送最多包含 99 个文件的清单。
3. Spectrum 创建文件夹，接收每个文件并写入，校验 CRC-16/CCITT，然后回复 `OK` 或 `ER`。
4. 如果还有剩余文件，客户端会通过新的连接发送下一份清单。Spectrum 将所有清单视为一次操作：编号、总数和最终摘要都不会重置。
5. 客户端发出的取消是相互关联的：Spectrum 停止的正是同一个操作，而不是恰好出现在套接字上的任何内容。

进行配对更新时，客户端先将加载器作为普通的 `BRZX.LDR` 或 `BRZXN.LDR` 文件发送，然后发送有效载荷。Spectrum 校验 `.NEW` 文件，将旧的 `.BIN` 保留为 `.BAK`，安装新文件，发送确认后重启；客户端随后探测重启后的服务端，以确认其版本。

帧格式源自 Alex Nihirash 的 [LAIN](https://github.com/nihirash/Lain)。队列、文件名、更新以及 Classic/Next 的拆分则是 BridgeZX 自己的实现。

</details>

<a id="14-build-from-source"></a>

## 从源码构建

开发在 [`BridgeZXadv`](https://github.com/IgnacioMonge/BridgeZXadv) 中进行；公开软件包从 [`BridgeZX`](https://github.com/IgnacioMonge/BridgeZX) 发布。服务端需要 GNU Make 和 `sjasmplus`：

```bash
git submodule update --init vendor/UartZX
make -C server brzx next-poc senders
python3 -m pip install z80==1.2.0
python3 -m unittest discover -s server/tests -v
```

测试套件结合了源码检查和对已构建二进制文件的执行；缺少有效载荷时会跳过这些测试，过时的二进制文件则会以 `Stale server binaries` 失败。它不模拟硬件时序、中断或 SD 卡——自动化测试不能取代在真实 Spectrum 上的运行。客户端开发、测试和原生打包见[客户端指南](client/README.md)。

| 路径 | 内容 |
|---|---|
| `client/bridgezx/` | 传输引擎、协议、文件名、CRC、更新 |
| `client/bridgezx/gui/` | Qt 窗口 |
| `server/` | Z80 加载器和有效载荷（默认为 Classic） |
| `server/build/next/` | 由 `make -C server next-poc` 生成的 Next 构建 |
| `client/tests/`、`server/tests/` | 单元测试和源码守卫 |

<a id="15-credits"></a>

## 致谢

BridgeZX 使用 [Alex Nihirash](https://github.com/nihirash/Lain) 的 LAIN 传输协议。Next 构建的 64 列字体来自 Shrek / MB Maniax 的 Bow Commander。

<p align="center">
  <img src="assets/readme/divider.svg" alt="" width="114"><br><br>
  Copyright © 2025–2026 M. Ignacio Monge García · <a href="LICENSE">MIT 许可证</a><br>
  <a href="#top">返回顶部 ↑</a>
</p>
