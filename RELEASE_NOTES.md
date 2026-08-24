# BridgeZX 1.1.2 — Transfer Reliability and Recovery

BridgeZX 1.1.2 concentrates on correctness when transfers, cancellation,
updates and competing network traffic meet awkward timing. It also recovers a
Spectrum Next from stale ESP state, reduces server overhead and payload size,
and adds accurate SD status. BRXQ v3 `q3` and the 1.1 loaders remain compatible.

## What matters in 1.1.2

- File results can no longer shift because of an embedded ACK byte or stale
  ESP chatter: complete errors take priority and binary ACK must be the exact
  one-byte response.
- A long operation remains intact when another connection sends a partial or
  foreign header, an invalid cancellation envelope, or closes an unrelated
  socket.
- GUI cancellation no longer closes worker-owned sockets from the wrong thread.
  Desktop update extraction is bounded, validated and cancellable, and server
  images for the wrong target are rejected before transfer.
- Closing the desktop during an active transfer now asks before cancelling;
  declining leaves the transfer running.
- Spectrum Next resets stale ESP state left by another TAP instead of showing a
  false ready screen on a listener that the desktop cannot reach.
- Redundant manifest work and initialized scratch storage were removed, leaving
  more timing and payload headroom inside the fixed loader layout.

## Desktop transfer and update safety

- Cancellation and Qt worker cleanup are ownership-safe, including bounded
  recovery when a worker thread does not stop normally.
- Command-line updates validate the selected target. Extraction cancellation,
  directory-symlink reporting, interruption and missing GUI dependencies now
  have explicit outcomes.
- As a secondary interface refresh, the banner uses the BridgeZX wordmark and
  shows the detected Classic or Next. Windows and Linux request native dark
  title bars where supported; macOS follows the application colour scheme.

## Classic and Next servers

- Next cold start GPIO-resets a stale ESP session, and soft recovery restores
  `CIPMODE=0` before rebuilding the server.
- Safe structural reductions leave the Classic payload at 15,501 bytes and the
  Next payload at 16,187 bytes. Their loaders remain 684 and 690 bytes.
- The SD display has a fixed 12-character structure. Empty, quarter, half,
  three-quarter and full glyphs provide 48 usage steps without changing its
  width. Usage is refreshed after a completed transfer and between manifests
  of a long operation, never while receiving a payload.
- The visual refresh gives Classic and Next the same BridgeZX product name,
  while a separate line identifies the machine and its esxDOS or NEXTOS
  version. The compact `.2` suffix and uppercase copyright are also shown.
  Existing commands and binaries remain `BRZX`/`BRZX.BIN` for Classic and
  `BRZXN`/`BRZXN.BIN` for Next.

## Reliability

- A file error reply now outranks ACK, and a binary ACK is accepted only as the
  exact one-byte response.
- Active global operations remain isolated from foreign connection manifests,
  partial headers, malformed cancel envelopes and unrelated socket closures.
- Independently versioned components negotiate by wire capability. BRXQ v3
  checks target and payload integrity but does not authenticate the sender;
  keep the Spectrum server on a trusted LAN.

## Updating from 1.1 or 1.1.1

The wire capability, memory contract and loaders are compatible. A packaged
desktop client can update itself and the connected server. A normal server
update sends only `BRZX.BIN` or `BRZXN.BIN`; installing the supplied loaders is
optional for existing 1.1 users. Users coming from 1.0 must replace loader and
payload together once.

## Downloads

| Target | File |
|---|---|
| Classic ZX server | `BridgeZX-1.1.2-ZX.zip` |
| Spectrum Next server | `BridgeZX-1.1.2-Next.zip` |
| Windows x64 | `BridgeZX-1.1.2-Windows-x64.zip` |
| Linux x86_64 | `BridgeZX-1.1.2-Linux-x86_64.tar.gz` |
| macOS Apple Silicon | `BridgeZX-1.1.2-macOS-arm64.zip` |
| macOS Intel | `BridgeZX-1.1.2-macOS-x86_64.zip` |
| Classic update payload | `brzx-1.1.2.bin` |
| Next update payload | `brzxn-1.1.2.bin` |
| Update manifest | `bridgezx-update.json` |

Stable aliases `brzx.bin` and `brzxn.bin` point to the current server
payloads. Desktop applications are unsigned. Debian, Ubuntu and Linux Mint may
need `libxcb-cursor0`. The per-file limit remains 2 MiB.

Full history: [CHANGELOG.md](CHANGELOG.md)

---

# BridgeZX 1.1.2 — Fiabilidad y recuperación de transferencias

BridgeZX 1.1.2 se centra en la corrección cuando transferencias, cancelaciones,
actualizaciones y tráfico de red simultáneo coinciden en momentos difíciles.
También recupera un Spectrum Next de estados obsoletos del ESP, reduce el
trabajo y tamaño de los servidores y añade información precisa de la SD. BRXQ
v3 `q3` y los cargadores 1.1 siguen siendo compatibles.

## Lo importante de la versión 1.1.2

- Los resultados ya no pueden desplazarse por un byte ACK incrustado o ruido
  obsoleto del ESP: los errores completos tienen prioridad y el ACK binario
  debe ser la respuesta exacta de un byte.
- Una operación larga permanece intacta si otra conexión envía una cabecera
  parcial o ajena, una cancelación incorrecta o cierra un socket no relacionado.
- La cancelación de la GUI ya no cierra desde el hilo incorrecto sockets que
  pertenecen al worker. La extracción de actualizaciones está acotada, validada
  y se puede cancelar; los servidores para otro destino se rechazan antes del
  envío.
- Cerrar el escritorio durante una transferencia activa pide confirmación antes
  de cancelar; rechazar el cierre deja el envío en marcha.
- Spectrum Next reinicia el estado obsoleto que deja otro TAP en el ESP, en vez
  de mostrar una falsa espera sobre un puerto inaccesible para el escritorio.
- Se han eliminado trabajo redundante de manifiestos y almacenamiento temporal
  inicializado, dejando más margen temporal y de payload dentro del cargador.

## Seguridad de transferencias y actualizaciones del cliente

- La cancelación y la limpieza de workers Qt gestionan correctamente su
  propiedad, incluida la recuperación acotada si un hilo no se detiene con
  normalidad.
- Las actualizaciones por línea de comandos validan el destino elegido. La
  cancelación de la extracción, los enlaces simbólicos de directorio omitidos,
  las interrupciones y la ausencia de dependencias de la GUI tienen resultados
  explícitos.
- Como renovación secundaria de la interfaz, el banner usa el logotipo BridgeZX
  y muestra el Classic o Next detectado. Windows y Linux solicitan barras de
  título oscuras nativas cuando están disponibles; macOS sigue el esquema de
  color de la aplicación.

## Servidores Classic y Next

- El arranque en frío de Next reinicia por GPIO una sesión obsoleta del ESP; la
  recuperación suave restaura `CIPMODE=0` antes de reconstruir el servidor.
- Las reducciones estructurales seguras dejan el payload Classic en 15.501
  bytes y el de Next en 16.187 bytes. Sus cargadores se mantienen en 684 y 690
  bytes.
- La pantalla de la SD conserva una estructura fija de 12 caracteres. Los
  glifos vacío, cuarto, mitad, tres cuartos y lleno ofrecen 48 pasos de uso sin
  cambiar el ancho. El uso se actualiza tras completar una transferencia y
  entre manifiestos de una operación larga, nunca mientras se recibe un
  payload.
- La renovación visual unifica Classic y Next bajo el nombre BridgeZX, mientras
  otra línea identifica la máquina y su versión de esxDOS o NEXTOS. También se
  muestran el sufijo compacto `.2` y el copyright en mayúsculas. Los comandos y
  binarios existentes siguen siendo `BRZX`/`BRZX.BIN` para Classic y
  `BRZXN`/`BRZXN.BIN` para Next.

## Fiabilidad

- Una respuesta de error de fichero prevalece ahora sobre ACK, y un ACK
  binario solo se acepta como respuesta exacta de un byte.
- Las operaciones globales activas quedan aisladas de manifiestos de conexiones
  ajenas, cabeceras parciales, sobres de cancelación incorrectos y cierres de
  sockets no relacionados.
- Los componentes con versiones independientes negocian mediante la capacidad
  del protocolo. BRXQ v3 comprueba el destino y la integridad del payload, pero
  no autentica al remitente; mantén el servidor Spectrum en una LAN de
  confianza.

## Actualización desde 1.1 o 1.1.1

La capacidad del protocolo, el contrato de memoria y los cargadores son
compatibles. Un cliente de escritorio empaquetado puede actualizarse y
actualizar el servidor conectado. Una actualización normal del servidor solo
envía `BRZX.BIN` o `BRZXN.BIN`; instalar los cargadores incluidos es opcional
para usuarios de 1.1. Quien venga de 1.0 debe sustituir una vez cargador y
payload conjuntamente.

## Descargas

| Destino | Fichero |
|---|---|
| Servidor ZX Classic | `BridgeZX-1.1.2-ZX.zip` |
| Servidor Spectrum Next | `BridgeZX-1.1.2-Next.zip` |
| Windows x64 | `BridgeZX-1.1.2-Windows-x64.zip` |
| Linux x86_64 | `BridgeZX-1.1.2-Linux-x86_64.tar.gz` |
| macOS Apple Silicon | `BridgeZX-1.1.2-macOS-arm64.zip` |
| macOS Intel | `BridgeZX-1.1.2-macOS-x86_64.zip` |
| Payload de actualización Classic | `brzx-1.1.2.bin` |
| Payload de actualización Next | `brzxn-1.1.2.bin` |
| Manifiesto de actualización | `bridgezx-update.json` |

Los alias estables `brzx.bin` y `brzxn.bin` apuntan a los payloads actuales.
Las aplicaciones de escritorio no están firmadas. Debian, Ubuntu y Linux Mint
pueden necesitar `libxcb-cursor0`. El límite por fichero sigue siendo 2 MiB.

Historial completo: [CHANGELOG.md](CHANGELOG.md)
