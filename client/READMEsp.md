# Cliente BridgeZX 1.2.0 — Blazing Star

[English](README.md) · [Guía principal de BridgeZX](../READMEsp.md) · [Descargas](https://github.com/IgnacioMonge/BridgeZX/releases/latest)

El cliente BridgeZX envía ficheros y carpetas por Wi-Fi a un ZX Spectrum
Classic o Spectrum Next que ejecute el servidor BridgeZX correspondiente.
La aplicación de escritorio Qt y la línea de comandos de Python usan el
mismo motor de transferencia en Windows, macOS y Linux.

## Índice

1. [Instalación](#1-instalacion)
2. [Aplicación de escritorio](#2-aplicacion-de-escritorio)
3. [Actualizaciones](#3-actualizaciones)
4. [Línea de comandos](#4-linea-de-comandos)
5. [Nombres y límites](#5-nombres-y-limites)
6. [Generar un paquete nativo](#6-generar-un-paquete-nativo)
7. [Pruebas](#7-pruebas)
8. [Notas técnicas](#8-notas-tecnicas)

<a id="1-instalacion"></a>
## 1. Instalación

Descarga y extrae el paquete de tu sistema:

| Sistema | Fichero publicado | Ejecutable |
|---|---|---|
| Windows x64 | `BridgeZX-<version>-Windows-x64.zip` | `BridgeZX.exe` |
| Linux x86_64 | `BridgeZX-<version>-Linux-x86_64.tar.gz` | `BridgeZX` |
| macOS Apple Silicon | `BridgeZX-<version>-macOS-arm64.zip` | `BridgeZX.app` |
| macOS Intel | `BridgeZX-<version>-macOS-x86_64.zip` | `BridgeZX.app` |

Las aplicaciones publicadas no están firmadas. Windows SmartScreen
puede pedir **Más información → Ejecutar de todas formas**. En macOS,
haz Control-clic sobre la aplicación y elige **Abrir**.

En Debian, Ubuntu o Linux Mint, instala la biblioteca de ejecución Qt
para X11 antes del primer arranque:

```bash
sudo apt install libxcb-cursor0
```

Para ejecutar el cliente desde el código fuente, usa Python 3.10 o
posterior:

```bash
cd client
python3 -m pip install -e ".[gui]"
python3 -m bridgezx gui
```

El extra `gui` instala PySide6. El paquete base mantiene el cliente de
línea de comandos dentro de la biblioteca estándar de Python.

<a id="2-aplicacion-de-escritorio"></a>
## 2. Aplicación de escritorio

Inicia en el Spectrum el servidor BridgeZX correspondiente. Escribe su
dirección IP en el cliente, añade ficheros o carpetas —también puedes
soltarlos sobre la cola—, espera a que el estado indique que el Spectrum
está listo y pulsa **Send queue**.

Si un Next usa firmware ESP legacy, el cliente muestra **legacy ESP firmware
compatibility mode** y activa automáticamente su ruta de transferencia
regulada correspondiente.

Después de una detección correcta, el banner muestra una imagen de estudio
recortada del Classic o Next detectado. Cambiar la IP, desconectar o una
detección fallida restaura el mosaico de colores. El fundido breve no
interrumpe la cola.

![Cliente Windows con una cola Classic preparada](../assets/screenshots/release-1.1.2/desktop/windows-classic-queue-ready.png)

*Una cola Classic preparada antes del envío.*

La columna **On Spectrum** muestra la ruta exacta que se escribirá en la
tarjeta SD. Classic usa alias 8.3 deterministas. Next conserva el nombre
ASCII largo adaptado y solo añade un sufijo cuando dos nombres chocarían.

Un envío puede contener hasta 999 ficheros. El Spectrum lo trata como una sola
operación, con numeración continua, totales combinados y un único resumen
final.

| Windows a ZX Classic | Windows a Spectrum Next |
|---|---|
| ![Cliente Windows descargando a un ZX Classic](../assets/screenshots/release-1.1.2/desktop/windows-classic-transfer-in-progress.png) | ![Cliente Windows descargando a un Spectrum Next](../assets/screenshots/release-1.1.2/desktop/windows-next-transfer-in-progress.png) |

*La máquina detectada aparece en el banner mientras la cola muestra cada
fichero, su ruta Spectrum adaptada y el resultado.*

| Transferencia en Linux | Linux después de cancelar |
|---|---|
| ![Cliente Linux durante una transferencia](../assets/screenshots/release-1.1.2/desktop/linux-transfer-in-progress.png) | ![Cliente Linux después de cancelar una transferencia](../assets/screenshots/release-1.1.2/desktop/linux-transfer-cancelled.png) |

*La cancelación deja el servidor preparado y mantiene la cola disponible para
otro envío.*

En Next, BREAK cancela una transferencia activa y el cliente indica que la
cancelación se inició en el Spectrum. Si el servidor está esperando, BREAK
vuelve a NextZXOS.

Cerrar la aplicación durante una transferencia activa pide confirmación.
Elegir **No** mantiene la ventana y el envío en marcha; elegir **Yes** cancela
de forma segura y sale.

Cuando añades una carpeta, BridgeZX informa de lo que ha encolado y de
lo que ha dejado fuera: ficheros vacíos, ficheros que superan el límite,
elementos ocultos y directorios de control de versiones, entre otros.
Puedes añadir varias carpetas en un solo diálogo. Un problema con un
fichero no cancela el resto de la cola.

| Análisis de carpeta en macOS | Transferencia en macOS | About durante el envío |
|---|---|---|
| ![Resumen del análisis de carpeta en macOS](../assets/screenshots/release-1.1.2/desktop/macos-folder-scan-summary.png) | ![Cliente macOS durante una transferencia](../assets/screenshots/release-1.1.2/desktop/macos-transfer-in-progress.png) | ![Diálogo About de BridgeZX durante una transferencia en macOS](../assets/screenshots/release-1.1.2/desktop/macos-about-during-transfer.png) |

*El análisis de carpetas informa de cada omisión antes de enviar. About puede
abrirse sin detener la transferencia activa.*

<a id="3-actualizaciones"></a>
## 3. Actualizaciones

Pulsa el banner de BridgeZX para abrir **About BridgeZX** y elige
**Check Updates**. El diálogo puede actualizar la aplicación empaquetada,
el servidor Spectrum conectado o ambos. Solo ofrece componentes más
nuevos; cuando el protocolo cambia en los dos lados, propone una
actualización conjunta.

Las descargas se verifican con SHA-256. Los clientes empaquetados
preparan el reemplazo completo, conservan la versión anterior hasta que
arranca la nueva y restauran la anterior si el arranque falla. En POSIX,
los paquetes se intercambian de forma atómica; en Windows se registra
una transacción de recuperación RunOnce antes de renombrarlos. Una copia
ejecutada desde el código fuente nunca se sobrescribe; el diálogo remite
a la descarga empaquetada.

Los envíos BRXQ v3 comprueban el destino y la integridad del contenido,
pero no autentican al remitente. Mantén el servidor del Spectrum en una LAN
de confianza. Una autenticación adecuada exige una futura revisión del
protocolo y un aprovisionamiento seguro de claves, no un token estático
compartido.

Una actualización del servidor Spectrum solo sustituye `BRZX.BIN` o
`BRZXN.BIN`. El servidor prepara el binario nuevo como `.NEW`, lo inicia y
conserva una copia `.BAK` para recuperarse. Instala a mano el cargador y el
binario durante la primera instalación, al pasar de la 1.0 a la 1.1, al
trasladar Next a la 1.2.0 o cuando las notas de la versión indiquen que ha
cambiado el cargador o la distribución de memoria.

Para enviar una compilación local del servidor desde la línea de
comandos:

```bash
cd client
python3 -m bridgezx update --target classic 192.168.0.200 ../server/build/brzx.bin
python3 -m bridgezx update --target next    192.168.0.124 ../server/build/next/brzxn.bin
```

<a id="4-linea-de-comandos"></a>
## 4. Línea de comandos

Instala el paquete base si solo necesitas la CLI:

```bash
cd client
python3 -m pip install -e .
```

Ejemplos:

```bash
bridgezx probe 192.168.0.200
bridgezx send 192.168.0.200 juego.tap extras/
bridgezx send --destination JUEGOS/ARCADE 192.168.0.200 juego.tap extras/
bridgezx history
```

Si instalaste el extra `gui`, también puedes abrir la aplicación con
`bridgezx gui`.

Usa el mismo puerto personalizado que pasaste a `.brzx` o `.brzxn`:

```bash
bridgezx --port 7000 send 192.168.0.124 juego.tap
```

`--destination` añade un prefijo a todas las rutas remotas respecto al
directorio en el que se ejecuta el servidor Spectrum. Una carpeta de
origen conserva su primer componente, de modo que `extras/` pasa a ser
`JUEGOS/ARCADE/extras/...`. La ruta combinada debe ser relativa, no
puede contener componentes que empiecen por punto y debe caber en el
límite de 127 bytes de la ruta remota.

<a id="5-nombres-y-limites"></a>
## 5. Nombres y límites

BridgeZX adapta primero los nombres locales a ASCII de forma
determinista. Elimina los acentos cuando es posible, sustituye por `_`
los caracteres sin representación ASCII y adapta también los que esxDOS
no puede manejar con seguridad. Después, Classic convierte cada
componente de la ruta en un alias 8.3; Next conserva el nombre largo
adaptado. La cola muestra el resultado final antes de iniciar el envío.

- Como máximo 999 ficheros en un envío lógico.
- Como máximo 99 ficheros y 4096 bytes de manifiesto en cada lote
  transparente.
- Como máximo 2 MiB por fichero.
- Como máximo 127 bytes por ruta remota.
- Los errores conocidos de cada fichero se acumulan sin detener los
  ficheros posteriores.

El hardware Wi-Fi/UART/SD real es más fiable con juegos y recursos
pequeños. Las transferencias de varios megabytes pueden detenerse o
fallar bajo carga; el límite estricto de 2 MiB no garantiza el
rendimiento.

<a id="6-generar-un-paquete-nativo"></a>
## 6. Generar un paquete nativo

Usa el mismo comando en todos los sistemas compatibles. Crea o reutiliza
`client/.venv`, instala las dependencias fijadas en
`build-constraints.txt`, genera el paquete Qt, escribe los metadatos de
actualización y valida el lanzador:

```bash
python3 scripts/build.py
```

En Windows, usa `python`. Añade `--archive` para crear en `artifacts/`
el fichero que se publicará:

```bash
python scripts/build.py --archive
```

El resultado es `dist/BridgeZX` en Windows y Linux, y
`dist.noindex/BridgeZX.app` en macOS. La compilación no instala la
aplicación. Las compilaciones de macOS se firman ad hoc después de fijar
los metadatos de versión. Usa `--install` cuando quieras instalarla o
`scripts/install-mac-app.sh` después de compilar en macOS. Las variables
`BRIDGEZX_VENV` y `PYTHON` permiten elegir otro entorno o intérprete;
`--no-install` reutiliza un entorno ya preparado. Debian, Ubuntu y Linux
Mint necesitan `python3-venv` para crear el entorno.

Los comandos antiguos `build-linux.sh`, `build-mac-app.sh` y
`build-win.ps1` se mantienen como envoltorios de compatibilidad de la
misma implementación.

<a id="7-pruebas"></a>
## 7. Pruebas

Desde `client/`:

```bash
python3 -m unittest discover -s tests -v
```

<a id="8-notas-tecnicas"></a>
## 8. Notas técnicas

- La versión actual del cliente es la 1.2.0. Admite automáticamente firmware ESP
  moderno y antiguo en Next.
- El formato de trama LAIN v2 transporta manifiestos de cola BRXQ v3
  correlacionados y resultados CRC-16/CCITT.
- La GUI y la CLI comparten `bridgezx/transfer.py`; no existe una
  implementación del protocolo distinta por sistema operativo.
- El historial de direcciones IP se guarda en
  `~/.config/bridgezx/config.json`.
- Consulta la [guía principal](../READMEsp.md) para instalar el servidor
  Spectrum y conocer sus argumentos de puerto y directorio, el flujo del
  protocolo y los comandos de compilación.
