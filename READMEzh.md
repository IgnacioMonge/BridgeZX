<a id="top"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/readme/hero-light.svg">
    <img src="assets/readme/hero-light.svg" alt="BridgeZX 1.4 Direct Link：通过 Wi-Fi 在电脑与 ZX Spectrum 之间，以及两台 Spectrum 之间直接传输文件" width="100%">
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

**BridgeZX** 通过 Wi-Fi 在电脑与 ZX Spectrum 的 SD 卡之间——或者直接在两台 Spectrum 之间无需电脑——传输文件，支持配备 divMMC 或 ZX-Uno 及 ESP 模块的 Classic，以及 Spectrum Next。无需线缆，也无需来回插拔存储卡：在电脑与 Spectrum 之间传队列，或从 BASIC / Next 浏览器直接由一台 Spectrum 传往另一台 Spectrum。电脑端提供适用于 Windows、macOS 和 Linux 的 Qt 应用及 Python 命令行；Spectrum 端是一个小巧的 dot 命令。

<a id="new-in-120--blazing-star"></a>
<a id="new-in-13--round-trip"></a>
<a id="new-in-14--direct-link"></a>

## 1.4 新功能 — Direct Link

**Direct Link** 让两台 Spectrum 之间无需电脑即可直接通过 Wi-Fi 互传文件。1.4 还将文件与队列上限提升至接近 4 GiB，新增双 SD 卡切换、Classic 双向实时速率图、Next 全面提速，并汇总了自 1.3.0 以来的全部改进与修复。

<p align="center">
  <img src="assets/readme/p2p.webp" alt="Spectrum Next (.brzxn -send) 与 ZX Spectrum Classic (.brzx) 之间显示 [NX] 的 Direct Link 直连传输" width="100%">
</p>
<p align="center"><sub>真实 Direct Link 录屏（ZEsarUX 模拟器）：Spectrum Next 使用 <code>.brzxn -send</code> 将 <code>GAMES/*.TAP</code> 直接发送到 Classic，完全无需电脑。</sub></p>

### 重点新特性

- **Spectrum ↔ Spectrum 无电脑直连传输**：`.brzx -send` 与 `.brzxn -send` 在两端都升级至 `1.4` 时支持 Classic ↔ Next、Classic ↔ Classic 与 Next ↔ Next 互传；自动识别目标是电脑（`[PC]`）、Classic（`[ZX]`）还是 Next（`[NX]`）并在 IP 前显示标记；按整次操作自动适配长文件名或无冲突 8.3 别名；支持空文件（`0` 字节）直传并在按 BREAK 时立即中止。
- **单个文件与队列最高可达 4 GiB**：收发两端更新后，单文件或最多 999 个文件的队列总容量不再受旧 2 MiB 限制，最高可达 `4,294,967,295` 字节；从电脑发往 Classic 的可压缩文件（2 GiB 以下）会在传输途中自动压缩。
- **双 SD 卡切换（`D` 键）**：在 Next KS3、装有第二张卡的 KS1/KS2 或双槽 divMMC 上，待机时按 `D` 可切换接收驱动器（`C:>`/`D:>` 或 `hd0`/`hd1`），目标目录、容量和用量条会同步切换，退出时恢复原驱动器。
- **Classic 双向实时速率图**：用虚线实时速率图取代旧的全局进度条，收发双向均可使用，并将 UART 实际传输速率共享给桌面客户端，每页 10 行并对齐 `N` 序号列。

### Spectrum Next 更快更稳

- **传输大幅提速，老旧 ESP 固件收益尤为明显**：直接按扇区写入 SD 卡配合更大接收缓冲后，搭载原厂 ESP-AT 1.2.0.0 的实体 KS2 接收实测达到 **122 KiB/s**（`2.0 MiB` 用时 `16.8 s`）；KS2/KS3 在旧 ESP 固件下发送现已采用 2 Mbaud 加硬件流控（4 MiB 达 **93 KiB/s**；早期主板自动回退至 230400 波特）。
- **更快启动与界面打磨**：Next 启动速度大幅加快，换上与 Classic 一致的双亮度 `bridgezx` 徽标与 `N` 序号列，速率图平滑扩展至 199 KB/s、消除了起手平直段与百分比闪烁，并只在整条队列结束时响起完成提示音（出错仍即时提示）。
- **可靠性修复**：从 Next 发送含长串 `FF` 字节的文件（如闪存或 ROM 镜像）不再卡死；2 Mbaud 接收可正常恢复而不再跌至 ~10 KiB/s；KS3 固件的应答尾音不再触发握手超时；无论当前处于哪张 SD 卡均可顺利通过 Wi-Fi 升级。

### Classic 提速、更安全的操作与桌面端修复

- **Classic 双向传输提速**：更快的 UART 读写、对齐写入 SD 卡、更快 CRC 校验、发送时的 SD 预读以及更轻量的列表刷新明显缩短真实耗时。
- **更安全的操作与更清楚的结果**：待机按 BREAK 退出前增加二次确认；大批量分批队列的所有失败文件均完整保留在末尾汇总中；取消后在重连期间保留最后进度画面；拒绝未知的 `-选项` 参数，不再误建目录；更新失败时清理残留列表项；移除 `.brzxn -fast`（自动模式在支持时已默认采用 2 Mbaud；保留 `-safe`）。
- **桌面客户端修复（含 macOS）**：修复在较新 macOS 版本上启动闪退的问题（改用 Qt 6.11.3 打包；受影响的 1.2.0/1.3.0 安装包需手动替换）；更新重启后自动多次重试状态检测；隐藏未压缩接收初期的缓冲速度虚高；大型队列以 `GB` 显示容量。

完整列表见[更新日志](CHANGELOG.md)。

## 亮点

<table>
  <tr>
    <td width="33%" valign="top">
      <h3>⇄ PC ↔ ZX 与 ZX ↔ ZX</h3>
      电脑 ↔ Spectrum 通过桌面队列或 CLI，两台 Spectrum 之间使用 <code>-send</code> 无电脑直连。
    </td>
    <td width="33%" valign="top">
      <h3>▦ 最多 999 个文件（&lt; 4 GiB）</h3>
      无论后台需要多少清单，都只有一次操作、一个计数器和一个百分比，支持至 <code>4 GiB - 1 B</code>。
    </td>
    <td width="33%" valign="top">
      <h3>✓ 可靠校验</h3>
      每个文件都经过 CRC-16 校验。损坏的文件会被报告并删除，队列中的其余文件继续传输。
    </td>
  </tr>
  <tr>
    <td width="33%" valign="top">
      <h3>Aa 真实文件名</h3>
      Next 和 esxDOS 0.9.0+ 保留长文件名；Classic 在整次操作内生成无冲突的 8.3 别名。
    </td>
    <td width="33%" valign="top">
      <h3>» 双端高速</h3>
      Next 支持直接 SD 写入与 2 Mbaud UART，Classic 支持自动压缩，双方均带实时图表与队列 ETA。
    </td>
    <td width="33%" valign="top">
      <h3>↻ 自动更新</h3>
      桌面客户端自 1.4 起可同步更新自身和 Spectrum 服务端，并将旧版服务端保留为 <code>.BAK</code>。
    </td>
  </tr>
</table>

## 实际效果

下面的每个画面都是 1.4.0 版本的真实截图：在 ZEsarUX 模拟器中运行，配合模拟的 ESP 模块，并由真实的桌面客户端驱动。模拟器中的速度不代表硬件实测数据。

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

<p align="center">
  <img src="assets/readme/round-trip.webp" alt="Qt 桌面客户端向 Spectrum Next 发送队列，随后 Next 使用 .brzxn -send 将文件发回" width="100%">
</p>
<p align="center"><sub>电脑 ↔ Next，Spectrum 以大画面显示，发送方在左侧：桌面客户端向 Spectrum Next 发送文件，随后 Next 使用 <code>.brzxn -send</code> 将文件发回。</sub></p>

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
- **Spectrum → Spectrum（`Direct Link`）**：在接收端 Spectrum 运行 `.brzx` 或 `.brzxn`，并在发送端执行 `.brzx -send <Spectrum_IP> "GAME.TAP"` 或 `.brzxn -send <Spectrum_IP> "**/*.tap"`，完全无需电脑。

首次启用接收时，Windows Defender 防火墙或 macOS 防火墙可能会询问是否允许 BridgeZX 接受传入连接。请在你的专用网络上允许；否则 Spectrum 会报告无法连接。

<p align="center">
  <img src="assets/readme/next-ready.png" alt="Spectrum Next 空闲界面，显示 IP、端口、目标文件夹和 SD 卡使用情况" width="55%">
</p>
<p align="center"><sub>空闲界面显示需要在电脑上输入的 IP 和端口、目标文件夹以及 SD 卡使用情况。</sub></p>

<a id="1-if-you-already-use-11x"></a>
<a id="1-updating-to-121"></a>

## 升级到 1.4

> [!IMPORTANT]
> **从 1.3.0 升级需手动复制一次：** `1.4.0` 启用了新的服务端压缩格式，无法从 `1.3.0` 直接通过网络升级。请先安装 `1.4.0` 桌面客户端，然后手动将**两份 Spectrum 文件**复制一次到 SD 卡。从 `1.4.0` 起，**Check Updates** 和 `bridgezx update` 将恢复通过 Wi-Fi 成对升级。

- **Classic**：Classic `1.4.0` 软件包中的 `/BIN/BRZX` 和 `/BIN/BRZX.BIN`。
- **Spectrum Next**：Next `1.4.0` 软件包中的 `/DOT/BRZXN` 和 `/DOT/BRZXN.BIN`。如果旧版本安装在 `/BIN` 中，请在 `/DOT` 中装好这对文件后，删除旧位置中的 `BRZXN`、`BRZXN.BIN`、`BRZXN.BAK` 和 `BRZXN.NEW`。在 NextZXOS 2.07+ 上解压后打开一次 `BRZXMENU.DOT`。

升级到 `1.4.0` 后，Qt 中的 **Check Updates** 与 CLI 的 `bridgezx update --target classic|next IP` 即可继续通过网络成对安装。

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

从电脑向 Spectrum 发送超过 99 个文件时，屏幕上仍显示为一次操作。客户端在后台拆分任务；Spectrum 始终只有一个计数器、一个总数和一个百分比。在各部分之间，你可能会短暂看到 **Preparing next batch of files...** ——这是衔接过程，并不是第二次传输。

<a id="7-speed-and-remaining-time"></a>

### 速度与剩余时间

`VEL` 是当前速度。`ETA` 是**队列中所有剩余内容**的剩余时间，而不仅仅是当前文件。在 Classic 上，服务端与桌面端版本匹配时，会在传输过程中压缩适合压缩的文件；SD 卡上的文件保持不变，压缩效果不足的文件则按原样传输。这些数值取决于 UART、ESP 固件、Wi-Fi 和 SD 卡：它们是实时读数，而非承诺。

连接 Classic 1.4 及以上版本时，电脑端会使用与 Classic 相同的接收计数器计算实时速率 `VEL` 和最终均值 `AVG`，统计 UART 上经压缩后的实际传输字节数；启用压缩时按块/组回报，未压缩时在文件末尾回报，解压与 SD 写入耗时仍计入 `TIME` 与 `ETA`。连接旧版接收端时电脑保持按总耗时统计均值。

在 Classic 上，这些数值下方的图表每半秒绘制一条竖线，高度对应传输速度（接收和发送模式均可用）。图表画满后会滚动。虚线标出刻度的零点、中点和顶端；刻度随当前可见的最高速度自动调整，并显示在右侧。文件计数器旁的百分比表示整个队列的进度。

<a id="8-when-a-file-fails"></a>

### 文件传输失败时

每个文件写入后都会经过校验。损坏的文件会被标记为 `FAIL` 并从 SD 卡中删除，队列中的其余文件继续传输，最终摘要会统计错误数。如果你从电脑端取消或网络中断，客户端会如实报告；它绝不会把未完成的发送报告为成功。

- **两张 SD 卡**（Next KS3、装有第二张卡的 KS1/KS2，或带两个卡槽的 divMMC）：空闲时按 D，可改为在另一张卡上接收。目标文件夹和用量条会随之切换。用量条显示驱动器名称：Next 为 `C:>` 或 `D:>`，Classic 为 `hd0` 或 `hd1`。服务器更新始终写入启动 BridgeZX 的那张卡，在 Next 上则写入 C:。退出 BridgeZX 时会恢复原来的驱动器。
- **Next**：BREAK 可取消正在进行的传输。空闲时按两次 BREAK 会返回 NextZXOS 菜单，并让 ESP 保持在 115200 波特，因此其他 Wi-Fi dot 命令可以立即使用。
- **Classic**：空闲时按两次 BREAK 会停止 ESP 服务端并返回 BASIC，你的程序保持完好。如果大型程序或较低的 `CLEAR` 占用了 RAM 32128–65280，此时 BREAK 会被忽略；请改为复位 Spectrum。

<a id="10-port-and-destination-folder"></a>
<a id="spectrum-commands"></a>

## Spectrum 命令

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
- 在 Next 上，默认的自动模式会在 UART/ESP 链路验证通过时使用 2 Mbaud，否则回退到安全速率（屏幕上显示 `SAFE MODE`）。如果文件在 2 Mbaud 下持续失败，`-safe` 可强制使用安全速率；它只影响接收。

</details>

客户端的 `--destination` 选项可将整次发送放到某个相对路径下；参见[命令行指南](client/README.md#4-command-line)。

<a id="9-updates"></a>

## 更新与安全

桌面客户端可以更新自身、已连接的 Spectrum 服务端，或两者都更新（[详情](client/README.md#3-updates)）。Qt 会从对应已连接机器的 ZIP 中更新或重新安装加载器和 `.BIN`；旧版清单仅提供有效载荷更新。Spectrum 会将之前的 `.BIN` 保留为 `.BAK`。

> [!IMPORTANT]
> BridgeZX 会校验更新目标和有效载荷的完整性，但不会验证发送方的身份。请仅在受信任的局域网中运行 Spectrum 服务端。

<a id="12-limits"></a>

## 限制

- 每次最多发送 999 个文件，单个文件及队列总大小须小于 4 GiB（`4,294,967,295` 字节，需收发两端均为 1.4 或更高版本）。两台 `1.4.0` Spectrum 直连还支持空文件（`0` 字节）；桌面队列会跳过空文件。
- 直连发送至 `1.3.0` Spectrum 接收端时会提示 `Update receiver to 1.4.0+`。命令行中未知的 `-选项` 会报错拒绝，不再被当作目录路径。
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
  ESP <-.->|"Direct Link · TCP 6144<br/>Spectrum ↔ Spectrum"| PEER["另一台 Spectrum<br/>ESP + BRZX / BRZXN"]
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
make -C server test
```

（`python3 -m unittest discover -s server/tests -v` 仍兼容用于运行单项测试；`make -C server test` 会先构建再通过 `server/run_tests.py` 并行运行完整测试集。）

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
