# BridgeZX 1.1.1 — Reliability Update

## English

BridgeZX 1.1.1 is a maintenance release for the desktop client and both
Spectrum servers. It keeps the BRXQ v3 `q3` protocol used by 1.1 and focuses on
transfer recovery, client responsiveness and more reliable ESP/UART timing.

### Desktop client fixes

- A transfer that fails during preparation now returns the progress bar and
  status area to their idle state after the error dialog is closed.
- Cancelling a transfer no longer leaves the application stuck in **Cancel**
  mode. Recovery checks can be stopped, and an automatic probe after changing
  the server IP always restores **Send queue**.
- The **Add folders** chooser is lighter and more responsive on macOS,
  especially when navigating from the **Look in** selector.
- The yellow preparation animation is now a short moving segment instead of an
  oversized band across the progress bar.
- Each file is read once into a bounded snapshot. Its CRC and transmitted data
  therefore always refer to the same bytes, and a file changed during a send is
  reported and cancelled cleanly.
- Packaged clients include and explicitly use a portable CA store for GitHub
  update checks, fixing `CERTIFICATE_VERIFY_FAILED` on systems where the build
  interpreter's OpenSSL certificate path does not exist.

### Classic and Next server fixes

- Classic uses wall-clock deadlines while parsing ESP `+IPD` notifications,
  and both targets wait more reliably for the `AT+CIPSEND` prompt.
- Next no longer risks consuming the next asynchronous `+IPD` notification
  while finishing a passive receive command.
- Wi-Fi disconnect/recovery messages received between manifests no longer
  abort an otherwise healthy 100–999-file operation.
- Classic paints the first **Receiving 1/N** status before payload bytes can
  arrive, avoiding a long redraw while its UART is active.
- CRC-error, socket-close and filesystem-close paths now restore the listener
  and clean temporary files consistently instead of leaking stale recovery
  state into the next send.
- The Next turbo transition no longer opens the IM2 interrupt window inside the
  UART driver.

### Updating from 1.1

BridgeZX 1.1.1 uses the same `q3` wire protocol and payload layout as 1.1. The
packaged 1.1 client can update the desktop application and the connected
Spectrum server through **About BridgeZX → Check Updates**. The 1.1 Spectrum
loaders remain valid; a normal server update replaces only `BRZX.BIN` or
`BRZXN.BIN`.

If an earlier packaged macOS client reports `CERTIFICATE_VERIFY_FAILED`,
install the matching 1.1.1 desktop package manually once. Update checks from
the corrected client then use the CA store shipped inside the application.

When installing manually, use the package that matches the machine and do not
mix Classic and Next files:

- Classic: `BRZX` and `BRZX.BIN`
- Next: `BRZXN` and `BRZXN.BIN`

Users coming directly from 1.0 must replace both the loader and payload once.

### Downloads

| Use | Asset |
|---|---|
| Classic ZX server | `BridgeZX-1.1.1-ZX.zip` |
| Spectrum Next server | `BridgeZX-1.1.1-Next.zip` |
| Windows x64 client | `BridgeZX-1.1.1-Windows-x64.zip` |
| Linux x86_64 client | `BridgeZX-1.1.1-Linux-x86_64.tar.gz` |
| Apple Silicon client | `BridgeZX-1.1.1-macOS-arm64.zip` |
| Intel Mac client | `BridgeZX-1.1.1-macOS-x86_64.zip` |
| Classic update payload | `brzx-1.1.1.bin` |
| Next update payload | `brzxn-1.1.1.bin` |
| Component update manifest | `bridgezx-update.json` |

The release also includes `brzx.bin` and `brzxn.bin` compatibility aliases for
the current server payloads.

Published desktop applications are unsigned. Windows SmartScreen may require
**More info → Run anyway**. On macOS, Control-click the application and choose
**Open**. Debian, Ubuntu and Linux Mint require `libxcb-cursor0`.

The strict limit remains **2 MiB per file**. Real Wi-Fi/UART/SD hardware is
most reliable with smaller games and assets; the size limit is not a throughput
guarantee.

Full details: [CHANGELOG.md](https://github.com/IgnacioMonge/BridgeZX/blob/v1.1.1/CHANGELOG.md) ·
Setup: [README.md](https://github.com/IgnacioMonge/BridgeZX/blob/v1.1.1/README.md) ·
Client guide: [client/README.md](https://github.com/IgnacioMonge/BridgeZX/blob/v1.1.1/client/README.md)

---

## Español

BridgeZX 1.1.1 es una versión de mantenimiento para el cliente de escritorio y
los dos servidores Spectrum. Conserva el protocolo BRXQ v3 `q3` de la versión
1.1 y se centra en la recuperación de transferencias, la respuesta del cliente
y una temporización ESP/UART más fiable.

### Correcciones del cliente de escritorio

- Una transferencia que falla durante la preparación devuelve la barra de
  progreso y el área de estado a su estado inicial después de cerrar el diálogo
  de error.
- Cancelar una transferencia ya no deja la aplicación bloqueada en modo
  **Cancel**. La comprobación de recuperación también se puede detener y un
  probe automático después de cambiar la IP siempre restaura **Send queue**.
- El selector **Add folders** es más ligero y responde mejor en macOS,
  especialmente al navegar desde el selector **Look in**.
- La animación amarilla de preparación utiliza ahora un segmento corto en
  movimiento, en vez de una franja desproporcionada sobre la barra.
- Cada fichero se lee una sola vez en un snapshot acotado. Su CRC y los datos
  transmitidos corresponden siempre a los mismos bytes; si el fichero cambia
  durante el envío, la operación se cancela de forma limpia y se informa del
  problema.
- Los clientes empaquetados incluyen y usan explícitamente un almacén CA
  portable para consultar GitHub, corrigiendo `CERTIFICATE_VERIFY_FAILED`
  cuando no existe la ruta de certificados OpenSSL de la máquina de build.

### Correcciones de los servidores Classic y Next

- Classic usa deadlines de tiempo real al analizar notificaciones ESP `+IPD`,
  y ambos targets esperan de forma más fiable el prompt de `AT+CIPSEND`.
- Next ya no puede consumir la siguiente notificación `+IPD` asíncrona al
  terminar un comando de recepción pasiva.
- Los mensajes de desconexión o recuperación Wi-Fi recibidos entre manifiestos
  ya no abortan una operación sana de entre 100 y 999 ficheros.
- Classic pinta el primer estado **Receiving 1/N** antes de que puedan llegar
  bytes del payload, evitando un redibujado largo con el UART activo.
- Las rutas de error CRC, cierre de socket y cierre de fichero restauran ahora
  el listener y limpian los temporales de forma coherente, sin arrastrar estado
  de recuperación obsoleto al siguiente envío.
- La transición turbo de Next ya no abre la ventana de interrupciones IM2
  dentro del driver UART.

### Actualización desde la 1.1

BridgeZX 1.1.1 usa el mismo protocolo `q3` y la misma distribución de payload
que la 1.1. El cliente empaquetado 1.1 puede actualizar la aplicación de
escritorio y el servidor Spectrum conectado desde **About BridgeZX → Check
Updates**. Los loaders Spectrum 1.1 siguen siendo válidos; una actualización
normal del servidor solo sustituye `BRZX.BIN` o `BRZXN.BIN`.

Si un cliente macOS empaquetado anterior muestra `CERTIFICATE_VERIFY_FAILED`,
instala manualmente una vez el paquete de escritorio 1.1.1 correspondiente. A
partir de entonces, las comprobaciones usan el almacén CA incluido en la
aplicación corregida.

Para una instalación manual, usa el paquete correspondiente a la máquina y no
mezcles ficheros Classic y Next:

- Classic: `BRZX` y `BRZX.BIN`
- Next: `BRZXN` y `BRZXN.BIN`

Quien actualice directamente desde la 1.0 debe sustituir una vez tanto el
loader como el payload.

### Descargas

| Uso | Fichero |
|---|---|
| Servidor ZX Classic | `BridgeZX-1.1.1-ZX.zip` |
| Servidor Spectrum Next | `BridgeZX-1.1.1-Next.zip` |
| Cliente Windows x64 | `BridgeZX-1.1.1-Windows-x64.zip` |
| Cliente Linux x86_64 | `BridgeZX-1.1.1-Linux-x86_64.tar.gz` |
| Cliente Mac Apple Silicon | `BridgeZX-1.1.1-macOS-arm64.zip` |
| Cliente Mac Intel | `BridgeZX-1.1.1-macOS-x86_64.zip` |
| Payload de actualización Classic | `brzx-1.1.1.bin` |
| Payload de actualización Next | `brzxn-1.1.1.bin` |
| Manifiesto de actualización | `bridgezx-update.json` |

La release también incluye los alias compatibles `brzx.bin` y `brzxn.bin` para
los payloads actuales de los servidores.

Las aplicaciones de escritorio publicadas no están firmadas. Windows
SmartScreen puede exigir **Más información → Ejecutar de todas formas**. En
macOS, haz Control-clic sobre la aplicación y elige **Abrir**. Debian, Ubuntu y
Linux Mint requieren `libxcb-cursor0`.

El límite estricto sigue siendo de **2 MiB por fichero**. El hardware
Wi-Fi/UART/SD real es más fiable con juegos y recursos pequeños; el límite de
tamaño no garantiza el rendimiento.

Detalles completos: [CHANGELOG.md](https://github.com/IgnacioMonge/BridgeZX/blob/v1.1.1/CHANGELOG.md) ·
Instalación: [READMEsp.md](https://github.com/IgnacioMonge/BridgeZX/blob/v1.1.1/READMEsp.md) ·
Guía del cliente: [client/READMEsp.md](https://github.com/IgnacioMonge/BridgeZX/blob/v1.1.1/client/READMEsp.md)
