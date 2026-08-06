<p align="center">
  <img src="assets/branding/bridgezx-logo.png" alt="BridgeZX" width="760">
</p>

<p align="center">
  Transferencia inalámbrica multifichero para ZX Spectrum clásico y Spectrum Next.<br>
  Clientes Qt nativos para Windows, macOS y Linux.
</p>

<p align="center">
  <strong>Versión actual: 1.0</strong> ·
  <a href="README.md">English</a> ·
  <a href="https://github.com/IgnacioMonge/BridgeZX/releases/latest">Descargas</a> ·
  <a href="CHANGELOG.md">Changelog detallado</a>
</p>

# BridgeZX 1.0 — Twin Spectrum

BridgeZX copia por Wi-Fi archivos desde un ordenador directamente a la tarjeta
SD de un ZX Spectrum. Un pequeño servidor Z80 se ejecuta en el Spectrum, se
comunica con una interfaz Wi-Fi ESP con firmware AT y escribe mediante
esxDOS/NextZXOS. La aplicación de escritorio ofrece la misma interfaz Qt en
Windows, macOS y Linux; el CLI de Python comparte el mismo motor de
transferencia.

La versión 1.0 incorpora dos servidores Spectrum compilados por separado, el
cliente Qt multiplataforma, selección del directorio de destino y actualización
remota del payload con activación por etapas y recuperación automática. El
servidor Spectrum Next se publica como destino experimental en su propio
paquete, separado de la compilación Classic predeterminada.

## Contenido de la versión 1.0

| Componente | Destino | Paquete de la release |
|---|---|---|
| Servidor Classic | ZX Spectrum con UART divMMC/ZX-Uno | `BridgeZX-1.0-ZX.zip` |
| Servidor Next (experimental) | ZX Spectrum Next | `BridgeZX-1.0-Next.zip` |
| Cliente Qt | Windows x64 | `BridgeZX-1.0-Windows-x64.zip` |
| Cliente Qt | Linux x86_64 | `BridgeZX-1.0-Linux-x86_64.tar.gz` |
| Cliente Qt | macOS Apple Silicon | `BridgeZX-1.0-macOS-arm64.zip` |
| Cliente Qt | macOS Intel | `BridgeZX-1.0-macOS-x86_64.zip` |

La release también incluye los payloads sin empaquetar `brzx.bin` y `brzxn.bin`
para el autoupdate desde la aplicación.

Los archivos de servidor Classic y Next son específicos para cada plataforma.
No mezcles archivos `BRZX*` y `BRZXN*`.

## Novedades principales

- Servidores dedicados para **ZX clásico** y **Spectrum Next** experimental, cada uno con su
  loader, firma de payload, controlador UART y mapa de memoria verificado.
- Un único **cliente de escritorio PySide6/Qt 6** para Windows, macOS y Linux.
- Colas de archivos y carpetas con arrastrar y soltar, ordenación,
  reordenación, resultado por fichero, progreso total, velocidad y ETA.
- **Directorio de destino configurable** en el comando del Spectrum. BridgeZX
  entra en un directorio existente o crea un único directorio final ausente.
- **Autoupdate remoto del payload** para ambos servidores. La actualización se
  valida, se guarda como `.NEW`, se prueba al arrancar y se confirma con una
  copia recuperable `.BAK`.
- Manifiesto de cola LAIN v2, nombres 8.3 seguros para Spectrum, CRC-16/CCITT
  por fichero y resultados explícitos `OK`/`ER`.
- Reactivación por red después de completar una transferencia y recuperación
  acotada tras cancelación, entrada malformada, cierre del socket o reset del
  ESP.
- Interfaz Spectrum de 64 columnas con progreso del fichero activo, resultado
  CRC y resumen final de ficheros/errores/tamaño/tiempo/velocidad.

## Capturas

### Cliente de escritorio

| Windows | Linux | macOS |
|---|---|---|
| <img src="assets/screenshots/desktop-windows.png" alt="BridgeZX en Windows" width="320"> | <img src="assets/screenshots/desktop-linux.jpg" alt="BridgeZX en Linux" width="320"> | <img src="assets/screenshots/desktop-macos.jpg" alt="BridgeZX en macOS" width="320"> |

### Servidores Spectrum

| ZX clásico | Spectrum Next |
|---|---|
| ![Transferencia en ZX clásico](assets/screenshots/spectrum-classic-transfer.jpg) | ![Transferencia en Spectrum Next](assets/screenshots/spectrum-next-transfer.jpg) |
| ![Transferencia completada en ZX clásico](assets/screenshots/spectrum-classic-complete.jpg) | ![Transferencia completada en Spectrum Next](assets/screenshots/spectrum-next-complete.jpg) |

## Requisitos

### Spectrum

- **Classic:** ZX Spectrum compatible, almacenamiento esxDOS y la ruta UART
  divMMC/ZX-Uno soportada, conectada a un módulo Wi-Fi ESP8266/ESP con firmware
  AT.
- **Next (experimental):** ZX Spectrum Next con NextZXOS/esxDOS y su ruta UART ESP soportada.
- El ordenador y el Spectrum deben poder comunicarse por TCP. El puerto
  BridgeZX predeterminado es `6144`.

### Ordenador

- Usa un paquete precompilado de la release o Python 3.10+ para ejecutarlo desde
  el código fuente.
- En Debian, Ubuntu o Linux Mint, instala la dependencia X11 de ejecución con
  `sudo apt install libxcb-cursor0`.
- Las aplicaciones publicadas no están firmadas ni notarizadas. Si se bloquean,
  usa **Más información → Ejecutar de todas formas** en Windows SmartScreen, o
  haz Control-clic sobre la app de macOS y elige **Abrir**.

## Inicio rápido

### 1. Instalar el servidor Spectrum

Para un **ZX clásico**, copia a `/BIN` los dos archivos de
`BridgeZX-1.0-ZX.zip`:

```text
/BIN/BRZX
/BIN/BRZX.BIN
```

Inícialo con:

```basic
.brzx
```

Para un **Spectrum Next** experimental, copia los dos archivos de
`BridgeZX-1.0-Next.zip`:

```text
/BIN/BRZXN
/BIN/BRZXN.BIN
```

Inícialo con:

```basic
.brzxn
```

En la primera instalación de la versión 1.0, sustituye tanto el loader como el
payload. Las actualizaciones remotas posteriores normalmente solo sustituyen el
payload.

### 2. Ejecutar el cliente de escritorio

Descarga el paquete de tu sistema operativo, extráelo y ejecuta:

- Windows: `BridgeZX.exe`
- Linux: `BridgeZX`
- macOS: `BridgeZX.app`

Introduce la IP del Spectrum, añade archivos o carpetas, espera a que aparezca
**Connected** y pulsa **Send**. El cliente convierte los nombres al formato 8.3
seguro para Spectrum e informa del resultado de cada fichero.

## Puerto y directorio de destino

Los dos comandos Spectrum aceptan:

```text
.brzx  [puerto] [directorio]
.brzxn [puerto] [directorio]
```

Ejemplos:

```basic
.brzx
.brzx 7000
.brzx /GAMES
.brzx 7000 /GAMES
.brzxn 6144 /DOWNLOADS
```

Reglas:

- El puerto predeterminado es `6144`; un puerto numérico no válido conserva
  ese valor.
- El directorio es un único elemento sin espacios y debe pertenecer a la
  unidad actual; las rutas con unidad y `:` se rechazan.
- Se admiten directorios absolutos o relativos ya existentes.
- Si no existe, BridgeZX crea solo ese último directorio. Su directorio padre
  debe existir.
- Sin argumento de directorio, los archivos se escriben en el directorio
  actual.
- Las rutas de sistema/temporales y la ubicación del payload activo
  `/BIN/BRZX*.BIN` están protegidas frente a transferencias normales.

Usa el mismo puerto personalizado en el cliente:

```bash
bridgezx --port 7000 send 192.168.0.124 juego.tap
```

## Actualización remota del servidor

### Desde la release publicada en GitHub

Inicia el servidor Spectrum, introduce su IP en el cliente de escritorio, pulsa
el banner de BridgeZX para abrir **About BridgeZX** y elige **Check Updates**.
En Windows, Linux y macOS se accede desde el mismo banner.

El cliente sondea el servidor activo, identifica Classic o Next y su versión,
consulta la última release estable del repositorio `BridgeZX` en GitHub,
descarga el `brzx.bin` o `brzxn.bin` correspondiente, verifica su SHA-256 de
GitHub, firma de destino y tamaño, lo instala y confirma que el servidor ha
reiniciado. Si un servidor antiguo no puede identificarse, pide elegir
**ZX/classic** o **Next** para esta primera actualización.

Este proceso actualiza solo el payload del servidor. En la primera instalación
de 1.0, o cuando una release cambie el loader/mapa de memoria, copia manualmente
los dos archivos Spectrum.

### Con un payload local desde el CLI

Instala el cliente Python desde el árbol de fuentes, compila o descarga el
payload correspondiente y ejecuta:

```bash
cd client
python3 -m pip install -e .
python3 -m bridgezx update --target classic 192.168.0.200 ../server/build/brzx.bin
python3 -m bridgezx update --target next 192.168.0.124 ../server/build/next/brzxn.bin
```

El actualizador valida la firma del destino y la longitud declarada antes de
enviar. El Spectrum escribe un archivo `.NEW`, lo arranca en caliente, solo lo
confirma tras el primer sondeo de disponibilidad y conserva una ruta `.BAK`
recuperable. El autoupdate no sustituye el pequeño loader: instala ambos
archivos manualmente cuando las notas de la release indiquen un cambio de
loader o mapa de memoria.

## Cliente de línea de comandos

```bash
cd client
python3 -m pip install -e .

bridgezx probe 192.168.0.200
bridgezx send 192.168.0.200 juego.tap extras/
bridgezx history
bridgezx gui
```

La GUI y el CLI comparten validación de cola, conversión de nombres, CRC,
manifiesto y transporte TCP. No existen implementaciones distintas del
protocolo para cada sistema operativo.

## Compilar desde las fuentes

El desarrollo se realiza en
[`BridgeZXadv`](https://github.com/IgnacioMonge/BridgeZXadv); las versiones
públicas se publican desde
[`BridgeZX`](https://github.com/IgnacioMonge/BridgeZX).

El servidor requiere GNU Make y `sjasmplus`.

```bash
make -C server
make -C server next-poc
```

Cliente de escritorio:

```bash
cd client
python3 -m pip install -e ".[dev]"
python3 -m bridgezx gui
```

Paquetes por plataforma:

```text
Windows: pwsh -File client/scripts/build-win.ps1
Linux:   bash client/scripts/build-linux.sh
macOS:   bash client/scripts/build-mac-app.sh
```

GitHub Actions genera los cuatro archivos de servidor y los paquetes Qt
nativos para Windows x64, Linux x86_64, macOS arm64 y macOS x86_64. Una
etiqueta `v1.0` los publica usando [`RELEASE_NOTES.md`](RELEASE_NOTES.md).

## Límites y seguridad

- Longitud máxima de la cola: 99 ficheros.
- Tamaño máximo: 2 MiB por fichero.
- Un fallo de CRC rechaza ese fichero sin corromper los siguientes elementos
  de la cola.
- El cliente distingue timeout, cierre remoto, error de socket, cancelación y
  resultado desconocido después de haber enviado todos los bytes.
- La velocidad real depende de UART, firmware ESP, Wi-Fi y tarjeta SD. Las
  pruebas automatizadas no sustituyen la validación en hardware Spectrum real.

## Créditos y licencia

BridgeZX se basa en el protocolo de transferencia LAIN de
[Alex Nihirash](https://github.com/nihirash/Lain).

Copyright © 2025-2026 M. Ignacio Monge García. Publicado con
[licencia MIT](LICENSE).
