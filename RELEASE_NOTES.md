# BridgeZX 1.4.0 — Direct Link

**Direct Link** connects two ZX Spectrums directly over Wi-Fi without a PC in
between. Any combination — Classic to Next, Next to Classic, Classic to
Classic, or Next to Next — transfers individual files, directories, and wildcard
selections up to 999 files and nearly 4 GiB, alongside two-SD switching,
live Classic speed graphs, much faster Next transfers and startup, and every
reliability fix since 1.3.0.

## Headline features

- **Direct Spectrum ↔ Spectrum transfers (no PC needed).** `.brzx -send` on
  Classic and `.brzxn -send` on Next automatically detect whether the target is
  a computer (`[PC]`), a Classic (`[ZX]`), or a Next (`[NX]`), show that badge
  before the IP address, adapt long names or collision-safe 8.3 aliases across
  the whole queue, support empty (`0`-byte) files between `1.4` peers, and
  stop immediately when BREAK is pressed.
- **Files and queues up to 4 GiB.** Single files and queues of up to 999 files
  can now reach nearly 4 GiB (`4,294,967,295` bytes) in either direction when
  both peers are updated, removing the old 2 MiB limit. Compressible files up
  to 2 GiB sent from the PC to Classic are compressed automatically in transit.
- **Two SD cards (`D` key).** On two-card setups (Next KS3, KS1/KS2 with a
  second card, or dual-slot divMMC), press `D` while waiting for files to
  switch the receiving drive (`C:>`/`D:>` or `hd0`/`hd1`). Destination,
  capacity, and usage bar follow automatically, and leaving BridgeZX restores
  the original drive.
- **Live speed chart on Classic.** Replaces the old overall bar with a live
  dotted UART speed graph in both receive and send modes, sharing true UART
  speed with the desktop client over 10 visible queue lines per page and the
  `N` column header.

## Faster and smoother on Spectrum Next

- **Much faster transfers, especially on older ESP firmware.** Writing received
  files directly to SD sectors with larger buffers reached **122 KiB/s**
  (`2.0 MiB` in `16.8 s`) on a physical KS2 with stock ESP-AT `1.2.0.0`.
  Sending from KS2/KS3 boards with older ESP firmware now runs at 2 Mbaud with
  hardware RTS/CTS flow control (**93 KiB/s** on 4 MiB; earlier boards fall
  back cleanly to 230400 baud).
- **Faster startup and UI polish.** Next boots much faster, adds the
  two-brightness `bridgezx` wordmark and `N` index column matching Classic,
  rescales its speed chart smoothly up to `199 KB/s` without flat starts or
  percentage flicker, and sounds the completion chime once at the end of a
  queue (errors still chime immediately).
- **Reliability fixes.** Files containing long runs of `FF` bytes (such as
  flash or ROM images) no longer stall when sent from Next; 2 Mbaud reception
  recovers cleanly without dropping to ~10 KiB/s; KS3 reply glitches no longer
  trigger handshake timeouts; and Wi-Fi updates work regardless of active SD
  drive.

## Faster Classic, safer controls and desktop fixes

- **Faster Classic transfers.** Faster UART handling, aligned SD writes,
  faster CRC checks, SD read-ahead while sending, and lighter list updates cut
  transfer times in both directions.
- **Safer controls and clearer results.** BREAK while idle now asks for a
  second press before exiting; failed files across multi-part queues stay listed
  in the final summary; cancelled transfers keep their last progress visible
  while reconnecting; unknown `-option` CLI flags are rejected cleanly; failed
  server updates clear their list entry; and `.brzxn -fast` is retired
  (automatic mode already uses 2 Mbaud when supported; `-safe` stays).
- **Desktop client fixes (including macOS).** Fixes the startup crash on
  recent macOS versions (packaged with Qt 6.11.3 — 1.2.0/1.3.0 installs on
  affected Macs must be replaced manually); retries the post-update check while
  the Spectrum restarts; omits initial socket-buffer bursts from uncompressed
  live speed; and formats multi-gigabyte queues in `GB`.

See [CHANGELOG.md](https://github.com/IgnacioMonge/BridgeZX/blob/main/CHANGELOG.md)
for the complete list.

> [!IMPORTANT]
> **One-time SD card update required from 1.3.0:** `1.4.0` introduces a new
> compressed server file format and cannot autoupdate over Wi-Fi directly from
> `1.3.0`. Install the `1.4.0` desktop client first, then copy **both Spectrum
> files** (`/BIN/BRZX` + `/BIN/BRZX.BIN` on Classic, or `/DOT/BRZXN` +
> `/DOT/BRZXN.BIN` on Next) to the SD card once manually. From `1.4.0` onward,
> **Check Updates** resumes automatic Wi-Fi updates for both files.

## Spectrum-to-Spectrum in three steps

1. On the receiving Classic or Next, run `.brzx` or `.brzxn` and note its IP.
2. On the sending Spectrum, run `.brzx -send <IP> "GAMES/*.tap"` (Classic) or
   `.brzxn -send <IP> "**/*.tap"` (Next).
3. Both screens open cleanly, show `[ZX]` or `[NX]` on the receiver, and report
   every file's CRC result at completion.

## Downloads

| Target | File |
|---|---|
| Classic ZX server | `BridgeZX-1.4.0-ZX.zip` |
| Spectrum Next server | `BridgeZX-1.4.0-Next.zip` |
| Windows x64 | `BridgeZX-1.4.0-Windows-x64.zip` |
| Linux x86_64 | `BridgeZX-1.4.0-Linux-x86_64.tar.gz` |
| macOS Apple Silicon | `BridgeZX-1.4.0-macOS-arm64.zip` |
| macOS Intel | `BridgeZX-1.4.0-macOS-x86_64.zip` |

---

# BridgeZX 1.4.0 — Direct Link

**Direct Link** conecta dos ZX Spectrum directamente por Wi-Fi sin necesidad
de tener el ordenador encendido. Cualquier combinación —Classic ↔ Next,
Classic ↔ Classic o Next ↔ Next— transfiere ficheros sueltos, carpetas y
máscaras de hasta 999 ficheros y casi 4 GiB, junto con cambio entre dos
tarjetas SD, gráficas de velocidad en vivo en Classic, gran aceleración en
Next y todas las correcciones acumuladas desde 1.3.0.

## Novedades principales

- **Transferencias directas Spectrum ↔ Spectrum (sin PC).** `.brzx -send` en
  Classic y `.brzxn -send` en Next detectan automáticamente si el destino es un
  ordenador (`[PC]`), un Classic (`[ZX]`) o un Next (`[NX]`), muestran ese
  indicador delante de la IP, adaptan nombres largos o alias 8.3 sin
  colisiones en toda la cola, admiten ficheros vacíos (`0` bytes) entre
  equipos `1.4` y se detienen al instante con BREAK.
- **Ficheros y colas de hasta 4 GiB.** Los ficheros sueltos y colas de hasta
  999 elementos pueden alcanzar casi 4 GiB (`4.294.967.295` bytes) en ambos
  sentidos actualizando ambos extremos, dejando atrás el límite de 2 MiB. Los
  ficheros comprimibles de menos de 2 GiB enviados desde el PC a Classic se
  comprimen automáticamente durante el envío.
- **Dos tarjetas SD (tecla `D`).** En equipos con doble tarjeta (Next KS3,
  KS1/KS2 con segunda ranura o divMMC doble), pulsa `D` en espera para cambiar
  de unidad receptora (`C:>`/`D:>` o `hd0`/`hd1`). Destino, capacidad y barra
  de uso cambian al instante, y al salir se restaura la unidad original.
- **Gráfica de velocidad en vivo en Classic.** Sustituye la barra global
  antigua por una gráfica punteada en tiempo real tanto al recibir como al
  enviar, compartiendo la velocidad UART real con el cliente de escritorio en
  10 líneas por página y columna de índice `N`.

## Más velocidad y suavidad en Spectrum Next

- **Transferencias mucho más rápidas, sobre todo con firmware ESP antiguo.** La
  escritura directa en sectores de la SD y búferes mayores alcanzaron
  **122 KiB/s** (`2,0 MiB` en `16,8 s`) en un KS2 real con ESP-AT `1.2.0.0`.
  El envío desde KS2/KS3 con firmware ESP antiguo funciona ahora a 2 Mbaudios
  con control de flujo RTS/CTS por hardware (**93 KiB/s** en 4 MiB; placas
  anteriores bajan automáticamente a 230400 baudios).
- **Arranque más rápido y ajustes visuales.** Next arranca mucho antes, estrena
  el logotipo `bridgezx` a dos brillos y columna `N` como Classic, reescala la
  gráfica hasta `199 KB/s` sin arranque plano ni parpadeos en el porcentaje y
  limita el pitido de cierre al final de toda la cola (los errores siguen
  sonando al momento).
- **Correcciones de fiabilidad.** Los ficheros con largos bloques de bytes `FF`
  (imágenes flash o ROM) ya no bloquean el envío desde Next; la recepción a
  2 Mbaudios se recupera sin caer a ~10 KiB/s; las peculiaridades de respuesta
  en ESP de KS3 dejan de provocar timeouts; y las actualizaciones por Wi-Fi
  funcionan sea cual sea la tarjeta SD activa.

## Classic más rápido, controles seguros y arreglos en escritorio

- **Classic más rápido en ambos sentidos.** Gestión UART más rápida, escritura
  SD alineada, CRC acelerado, lectura anticipada al enviar y redibujado
  ligero reducen los tiempos reales de envío y recepción.
- **Controles más seguros y resultados claros.** BREAK en espera pide ahora una
  segunda pulsación antes de salir; los ficheros fallidos de colas largas
  quedan completos en el resumen final; las cancelaciones conservan el último
  progreso visible mientras reconecta; las opciones `-opción` desconocidas se
  rechazan sin crear directorios erróneos; las actualizaciones fallidas limpian
  su entrada; y `.brzxn -fast` se retira (el modo automático ya usa 2 Mbaudios
  si es posible; `-safe` se mantiene).
- **Cliente de escritorio (incluido macOS).** Resuelve el cierre al arrancar
  en versiones recientes de macOS (paquetes con Qt 6.11.3; las instalaciones
  afectadas de 1.2.0/1.3.0 deben sustituirse manualmente); reintenta la
  comprobación tras actualizar mientras el Spectrum reinicia; omite los picos
  iniciales del búfer sin comprimir; y formatea colas grandes en `GB`.

Consulta el [changelog](https://github.com/IgnacioMonge/BridgeZX/blob/main/CHANGELOG.md)
para ver la lista completa.

> [!IMPORTANT]
> **Actualización manual en la SD obligatoria desde 1.3.0:** `1.4.0` estrena
> un nuevo formato comprimido para el servidor y no puede actualizarse por
> Wi-Fi directamente desde `1.3.0`. Instala primero el cliente de escritorio
> `1.4.0` y copia **los dos ficheros del Spectrum** (`/BIN/BRZX` y
> `/BIN/BRZX.BIN` en Classic, o `/DOT/BRZXN` y `/DOT/BRZXN.BIN` en Next) una
> vez a la tarjeta SD. A partir de `1.4.0`, **Check Updates** vuelve a
> actualizar ambos ficheros por Wi-Fi automáticamente.

## De Spectrum a Spectrum en tres pasos

1. En el Classic o Next receptor, ejecuta `.brzx` o `.brzxn` y anota su IP.
2. En el Spectrum emisor, ejecuta `.brzx -send <IP> "GAMES/*.tap"` (Classic)
   o `.brzxn -send <IP> "**/*.tap"` (Next).
3. Ambas pantallas muestran el origen (`[ZX]` o `[NX]`) y verifican cada
   fichero con CRC-16 al terminar.

## Descargas

| Destino | Fichero |
|---|---|
| Servidor ZX Classic | `BridgeZX-1.4.0-ZX.zip` |
| Servidor Spectrum Next | `BridgeZX-1.4.0-Next.zip` |
| Windows x64 | `BridgeZX-1.4.0-Windows-x64.zip` |
| Linux x86_64 | `BridgeZX-1.4.0-Linux-x86_64.tar.gz` |
| macOS Apple Silicon | `BridgeZX-1.4.0-macOS-arm64.zip` |
| macOS Intel | `BridgeZX-1.4.0-macOS-x86_64.zip` |
