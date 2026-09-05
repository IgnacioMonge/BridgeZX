# BridgeZX 1.2.0 — Blazing Star

Blazing Star makes Spectrum Next transfers much faster, adds compatibility
with the stock KS2 Wi-Fi firmware and provides a clean return to NextZXOS. The
Classic installation and transfer path remain unchanged.

## What matters in 1.2.0

- **Much faster Next transfers.** BridgeZX automatically selects the high-speed
  link when it passes verification and falls back safely when necessary. The
  compatibility path for older ESP firmware is also considerably faster. Use
  `.brzxn -fast` or `.brzxn -safe` only when you want to force one mode.
- **Stock KS2 support without reflashing.** The Next server detects older ESP
  Wi-Fi firmware automatically. The desktop client shows **LEGACY** when this
  compatibility mode is active.
- **Return to NextZXOS with BREAK.** Press BREAK while the server is idle to
  return without rebooting. BridgeZX restores the prompt appearance and
  command state, and leaves the ESP at 115200 baud so other Wi-Fi dot commands,
  including NextSync, can run immediately. During a transfer, BREAK cancels it
  and the desktop client reports that cancellation.
- **Faster, safer startup.** Next recovers more reliably after a soft reset,
  another Wi-Fi program or an earlier BridgeZX session.
- **Standard NextZXOS installation.** `BRZXN` and `BRZXN.BIN` now live in
  `/DOT`. Existing 1.1 installations need one manual paired update; later
  server updates are automatic again.
- **Stable SD-space display.** The indicator keeps the same scale when it is
  refreshed during a transfer.

## Updating an existing installation

- **Spectrum Next 1.1.x:** copy both `BRZXN` and `BRZXN.BIN` from the Next
  package to `/DOT`, then remove old `BRZXN`, `BRZXN.BIN`, `BRZXN.BAK` and
  `BRZXN.NEW` files from `/BIN`. This one update must be manual because the
  loader and its directory both changed.
- **Classic 1.1.x:** update the desktop client and the server. The existing
  `/BIN/BRZX` loader does not need replacing; update `BRZX.BIN` from the
  desktop application or copy it manually.
- **From 1.0:** replace both matching Spectrum files manually, as for a first
  installation.

Do not mix Classic and Next files. Install the 1.2.0 desktop client together
with the 1.2.0 Spectrum server.

## Downloads

| Target | File |
|---|---|
| Classic ZX server | `BridgeZX-1.2.0-ZX.zip` |
| Spectrum Next server | `BridgeZX-1.2.0-Next.zip` |
| Windows x64 | `BridgeZX-1.2.0-Windows-x64.zip` |
| Linux x86_64 | `BridgeZX-1.2.0-Linux-x86_64.tar.gz` |
| macOS Apple Silicon | `BridgeZX-1.2.0-macOS-arm64.zip` |
| macOS Intel | `BridgeZX-1.2.0-macOS-x86_64.zip` |
| Classic update payload | `brzx-1.2.0.bin` |
| Next update payload | `brzxn-1.2.0.bin` |
| Update manifest | `bridgezx-update.json` |

Stable aliases `brzx.bin` and `brzxn.bin` point to the current server
payloads. Desktop applications are unsigned. Debian, Ubuntu and Linux Mint may
need `libxcb-cursor0`. The per-file limit remains 2 MiB.

Full history: [CHANGELOG.md](CHANGELOG.md)

---

# BridgeZX 1.2.0 — Blazing Star

Blazing Star acelera considerablemente las transferencias en Spectrum Next,
añade compatibilidad con el firmware Wi-Fi original del KS2 y permite volver
limpiamente a NextZXOS. La instalación y la ruta de transferencia de Classic
se mantienen sin cambios.

## Lo importante de la versión 1.2.0

- **Transferencias Next mucho más rápidas.** BridgeZX selecciona automáticamente
  el enlace de alta velocidad cuando supera la verificación y vuelve de forma
  segura al modo alternativo cuando hace falta. La ruta compatible con firmware
  ESP antiguo también es considerablemente más rápida. Usa `.brzxn -fast` o
  `.brzxn -safe` solo si quieres fijar un modo.
- **Compatible con el KS2 original sin flashear.** El servidor Next detecta
  automáticamente el firmware Wi-Fi ESP antiguo. El cliente de escritorio
  muestra **LEGACY** cuando está activo este modo de compatibilidad.
- **Vuelta a NextZXOS con BREAK.** Pulsa BREAK mientras el servidor espera para
  volver sin reiniciar. BridgeZX restaura el aspecto y el estado del prompt, y
  deja el ESP a 115200 baudios para que otros comandos dot Wi-Fi,
  incluido NextSync, funcionen inmediatamente. Durante una transferencia,
  BREAK la cancela y el cliente de escritorio informa de la cancelación.
- **Arranque más rápido y seguro.** Next se recupera mejor después de un
  reinicio parcial, otro programa Wi-Fi o una sesión anterior de BridgeZX.
- **Instalación estándar de NextZXOS.** `BRZXN` y `BRZXN.BIN` pasan a `/DOT`.
  Las instalaciones 1.1 necesitan una actualización manual de los dos ficheros
  una sola vez; las siguientes actualizaciones vuelven a ser automáticas.
- **Indicador de espacio SD estable.** Conserva la misma escala cuando se
  actualiza durante una transferencia.

## Actualización de una instalación existente

- **Spectrum Next 1.1.x:** copia `BRZXN` y `BRZXN.BIN` del paquete Next a
  `/DOT`; después elimina los antiguos `BRZXN`, `BRZXN.BIN`, `BRZXN.BAK` y
  `BRZXN.NEW` de `/BIN`. Esta actualización debe hacerse a mano porque cambian
  tanto el cargador como su directorio.
- **Classic 1.1.x:** actualiza el cliente de escritorio y el servidor. No hace
  falta sustituir el cargador `/BIN/BRZX`; actualiza `BRZX.BIN` desde la
  aplicación de escritorio o cópialo manualmente.
- **Desde la versión 1.0:** sustituye manualmente los dos ficheros del Spectrum
  correspondiente, como en una primera instalación.

No mezcles los ficheros Classic y Next. Instala el cliente de escritorio 1.2.0
junto con el servidor Spectrum 1.2.0.

## Descargas

| Destino | Fichero |
|---|---|
| Servidor ZX Classic | `BridgeZX-1.2.0-ZX.zip` |
| Servidor Spectrum Next | `BridgeZX-1.2.0-Next.zip` |
| Windows x64 | `BridgeZX-1.2.0-Windows-x64.zip` |
| Linux x86_64 | `BridgeZX-1.2.0-Linux-x86_64.tar.gz` |
| macOS Apple Silicon | `BridgeZX-1.2.0-macOS-arm64.zip` |
| macOS Intel | `BridgeZX-1.2.0-macOS-x86_64.zip` |
| Payload de actualización Classic | `brzx-1.2.0.bin` |
| Payload de actualización Next | `brzxn-1.2.0.bin` |
| Manifiesto de actualización | `bridgezx-update.json` |

Los alias estables `brzx.bin` y `brzxn.bin` apuntan a los payloads actuales.
Las aplicaciones de escritorio no están firmadas. Debian, Ubuntu y Linux Mint
pueden necesitar `libxcb-cursor0`. El límite por fichero sigue siendo 2 MiB.

Historial completo: [CHANGELOG.md](CHANGELOG.md)
