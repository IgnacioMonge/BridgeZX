<a id="top"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/readme/hero-light.svg">
    <img src="assets/readme/hero-light.svg" alt="BridgeZX 1.3 Round Trip: transferencias de ficheros por Wi-Fi entre un ordenador y un ZX Spectrum, en ambos sentidos" width="100%">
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
  <b>Español</b> ·
  <a href="READMEfr.md">Français</a> ·
  <a href="READMEde.md">Deutsch</a> ·
  <a href="READMEzh.md">简体中文</a> ·
  <a href="READMEja.md">日本語</a> ·
  <a href="READMEpl.md">Polski</a>
</p>

<p align="center">
  <a href="https://github.com/IgnacioMonge/BridgeZX/releases/latest"><b>Descargar</b></a> ·
  <a href="#quick-start">Inicio rápido</a> ·
  <a href="#spectrum-commands">Comandos del Spectrum</a> ·
  <a href="client/READMEsp.md">Guía del cliente de escritorio</a> ·
  <a href="CHANGELOG.md">Historial de cambios</a>
</p>

<br>

**BridgeZX** mueve ficheros por Wi-Fi entre un ordenador y la tarjeta SD de un
ZX Spectrum: un Classic con divMMC o ZX-Uno y un módulo ESP, o un Spectrum
Next. Sin cables y sin cambiar tarjetas: pon ficheros en la cola del ordenador
y aparecen en el Spectrum, o elige ficheros en el Spectrum y llegan al
ordenador. En el ordenador se usa una aplicación Qt para Windows, macOS y
Linux, además de una línea de comandos en Python; en el Spectrum, un pequeño
comando dot.

<a id="new-in-120--blazing-star"></a>
<a id="novedades-de-la-versión-120--blazing-star"></a>
<a id="new-in-13--round-trip"></a>

## Novedades de la versión 1.3 — Round Trip

El puente ahora funciona en ambos sentidos. El Spectrum puede enviar ficheros
y carpetas completas de vuelta al ordenador, con la misma pantalla, las mismas
comprobaciones y la misma ventana de escritorio.

<p align="center">
  <img src="assets/readme/round-trip.webp" alt="El cliente de escritorio Qt envía una cola a un Spectrum Next y después el Next devuelve ficheros con .brzxn -send" width="100%">
</p>
<p align="center"><sub>Captura real, en ambos sentidos, con el Spectrum en grande y el emisor a la izquierda: el cliente de escritorio envía a un Spectrum Next (emulado) y después el Next devuelve ficheros con <code>.brzxn -send</code>.</sub></p>

- **Envío desde el Spectrum.** `.brzx -send` en Classic y `.brzxn -send` en
  Next abren la pantalla de BridgeZX con la tabla de ficheros y las barras de
  progreso. Ambos recuerdan el último ordenador, así que en los envíos
  siguientes basta con indicar el fichero o la carpeta.
- **Integración con el navegador de Next.** En NextZXOS 2.07+, abre
  `BRZXMENU.DOT` una vez: el navegador de ficheros gana **seNd to PC** para
  ficheros y carpetas y **Filter...** para carpetas (máscara de nombre, con o
  sin subcarpetas). El primer envío pide el ordenador y el puerto (6144 por
  defecto).
- **Carpetas completas.** Hasta 999 ficheros por envío, subcarpetas incluidas;
  el ordenador recrea el árbol. Se omiten las carpetas vacías, las que empiezan
  por punto, las ocultas y las de sistema.
- **Recepción confirmada.** El CRC-16 y un acuse de recibo del ordenador
  distinguen los resultados confirmados, rechazados e inciertos. Un fichero
  enviado de nuevo sustituye a la copia del ordenador solo cuando su CRC es
  correcto.
- **Una ventana, ambos sentidos.** En el cliente Qt, elige
  **Receive from Spectrum** y **Enable reception**; los ficheros van a
  Descargas/BridgeZX o a una carpeta recordada, y **Open folder** los muestra.
- **Más rápido.** Next envía a 2 Mbaudios cuando el ESP lo acepta, con
  115200 baudios como alternativa. Classic envía bloques grandes con muchos
  menos ciclos de CPU, y la comparación con máscaras de fichero es más rápida
  en ambas máquinas.
- **Driver UART.** Los dos modelos de Spectrum hablan ahora con el ESP a
  través de [UartZX](https://github.com/IgnacioMonge/UartZX), nuestro driver
  UART compartido en Z80 para divMMC/ZX-Uno y Next. El Next pide el siguiente
  bloque de 2 KiB mientras escribe el actual en la SD, captura la respuesta con
  la interrupción del UART y retiene los errores de trama y desbordamiento:
  solo falla el fichero afectado, y un flujo dañado se recupera reiniciando el
  ESP. Un Next enviando al ordenador alcanzó unos 96 KiB/s en hardware real.
- **Nombres largos en Classic.** Con esxDOS 0.9.0 o posterior y los nombres
  largos activados (`LFN=1`), el Classic conserva los nombres largos en ambos
  sentidos y muestra `LFN SUPPORTED` al arrancar. Los nombres con letras
  acentuadas Latin-1 se envían en ASCII (`Ñandú.txt` pasa a ser `Nandu.txt`).
  Las versiones anteriores de esxDOS mantienen los alias 8.3.
- **Actualizaciones emparejadas.** Qt y la CLI instalan juntos el cargador y
  el binario por la red cuando el receptor instalado lo admite.

La lista completa está en el [historial de cambios](CHANGELOG.md).

## Lo más destacado

<table>
  <tr>
    <td width="33%" valign="top">
      <h3>⇄ Ambos sentidos</h3>
      Ordenador → Spectrum desde la cola del escritorio, Spectrum → ordenador
      con <code>-send</code> o el navegador de Next.
    </td>
    <td width="33%" valign="top">
      <h3>▦ Hasta 999 ficheros</h3>
      Una operación, un contador, una barra de progreso, por muchos manifiestos
      que necesite el cliente por detrás.
    </td>
    <td width="33%" valign="top">
      <h3>✓ Verificado</h3>
      Cada fichero se comprueba con CRC-16. Un fichero defectuoso se notifica y
      se borra; el resto de la cola continúa.
    </td>
  </tr>
  <tr>
    <td width="33%" valign="top">
      <h3>Aa Nombres reales</h3>
      Next conserva los nombres largos. Classic escribe alias 8.3, o nombres
      largos con esxDOS 0.9.0 y posteriores.
    </td>
    <td width="33%" valign="top">
      <h3>» Rápido donde importa</h3>
      UART a 2 Mbaudios en Next, compresión automática en los envíos a Classic,
      velocidad en vivo y un ETA para toda la cola.
    </td>
    <td width="33%" valign="top">
      <h3>↻ Se actualiza solo</h3>
      El cliente de escritorio se actualiza a sí mismo y al servidor del
      Spectrum, y conserva el servidor anterior como <code>.BAK</code>.
    </td>
  </tr>
</table>

## Míralo en acción

Todas las pantallas siguientes son capturas reales de la compilación 1.3.0 en
el emulador ZEsarUX, con un módulo ESP emulado y controlada por el cliente de
escritorio real. Las velocidades en un emulador no son cifras de hardware.

<p align="center">
  <img src="assets/readme/classic-round-trip.webp" alt="El cliente de escritorio Qt envía una cola de carpetas a un ZX Spectrum Classic y después el Classic la devuelve con .brzx -send" width="100%">
</p>
<p align="center"><sub>Ordenador ↔ Classic, con el Spectrum en grande y el emisor a la izquierda: la cola del escritorio llega al Classic y después <code>.brzx -send</code> devuelve el árbol de carpetas.</sub></p>

<table>
  <tr>
    <td width="50%" align="center">
      <img src="assets/readme/classic-receive.webp" alt="ZX Spectrum Classic recibiendo una cola de 13 ficheros en carpetas" width="100%"><br>
      <sub><b>Classic</b> recibiendo 13 ficheros en 7 carpetas (nombres 8.3)</sub>
    </td>
    <td width="50%" align="center">
      <img src="assets/readme/next-receive.webp" alt="Spectrum Next recibiendo una cola con nombres largos y un gráfico de velocidad" width="100%"><br>
      <sub><b>Next</b> recibiendo con nombres largos y el gráfico de velocidad en vivo</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="assets/readme/next-send.webp" alt="Spectrum Next enviando ocho ficheros TAP al ordenador" width="100%"><br>
      <sub><b>Next → ordenador</b>: <code>.brzxn -send</code> con una máscara <code>*.TAP</code></sub>
    </td>
    <td width="50%" align="center">
      <img src="assets/readme/desktop-receive.png" alt="Cliente de escritorio Qt tras recibir ficheros del Spectrum" width="100%"><br>
      <sub><b>Escritorio</b> en modo <i>Receive from Spectrum</i></sub>
    </td>
  </tr>
</table>

<a id="2-what-you-need"></a>

## Qué necesitas

| | Requisito |
|---|---|
| **Classic** | ZX Spectrum con divMMC o ZX-Uno y un módulo Wi-Fi ESP |
| **Next** | Spectrum Next; NextZXOS 2.07+ para las acciones del navegador |
| **Ordenador** | Paquete de escritorio para Windows, macOS o Linux, o Python 3.10+ para ejecutarlo desde el código fuente |
| **Red** | Ordenador y Spectrum en la misma red de confianza; puerto TCP `6144` por defecto |

Los detalles de instalación de cada plataforma de escritorio están en la
[guía del cliente de escritorio](client/READMEsp.md).

<a id="3-install"></a>
<a id="quick-start"></a>

## Inicio rápido

**1 · Descarga** los paquetes para tus máquinas desde la
[última versión](https://github.com/IgnacioMonge/BridgeZX/releases/latest).
Los servidores Classic y Next son paquetes distintos; no mezcles sus ficheros.

| Qué | Para | Fichero |
|---|---|---|
| Servidor Classic | ZX con divMMC / ZX-Uno | `BridgeZX-<version>-ZX.zip` |
| Servidor Next | Spectrum Next | `BridgeZX-<version>-Next.zip` |
| Cliente de escritorio | Windows, macOS, Linux | consulta la [guía del cliente](client/READMEsp.md) |

**2 · Instala en el Spectrum.**

<details open>
<summary><b>Classic</b> — copia los dos ficheros a <code>/BIN</code></summary>

```text
/BIN/BRZX
/BIN/BRZX.BIN
```

Inicia el receptor desde BASIC:

```basic
.brzx
```

</details>

<details open>
<summary><b>Spectrum Next</b> — extrae el ZIP en la raíz de la SD</summary>

```text
/DOT/BRZXN
/DOT/BRZXN.BIN
/BRZXMENU.DOT
```

En NextZXOS 2.07 o posterior, abre `BRZXMENU.DOT` una vez desde el navegador
para añadir las acciones de envío. Inicia el receptor con:

```basic
.brzxn
```

</details>

**3 · Transfiere.**

- **Ordenador → Spectrum:** en el cliente de escritorio, elige
  **Send to Spectrum**, escribe la IP que muestra la pantalla del Spectrum,
  añade ficheros o carpetas y pulsa **Send queue**.
- **Spectrum → ordenador:** elige **Receive from Spectrum** y pulsa
  **Enable reception**; después, en el Spectrum, ejecuta
  `.brzx -send 192.168.1.10 "GAME.TAP"` (Classic) o
  `.brzxn -send 192.168.1.10 "GAME.TAP"` (Next), con la dirección de tu
  ordenador. En el Next también puedes elegir **seNd to PC** en el navegador.

La primera vez que activas la recepción, el cortafuegos de Windows Defender o
el de macOS puede preguntar si BridgeZX puede aceptar conexiones entrantes.
Permítelo en tu red privada; si no, el Spectrum indicará que no puede conectar.

<p align="center">
  <img src="assets/readme/next-ready.png" alt="Pantalla de espera del Spectrum Next con la IP, el puerto, el destino y el uso de la SD" width="55%">
</p>
<p align="center"><sub>La pantalla de espera muestra la IP y el puerto que debes escribir en el ordenador, la carpeta de destino y el uso de la tarjeta SD.</sub></p>

<a id="1-if-you-already-use-11x"></a>
<a id="1-updating-to-121"></a>

## Actualizar a 1.3

Instala el cliente de escritorio 1.3.0 y sustituye **los dos ficheros del
Spectrum** (el cargador y el binario) en cada máquina, también al actualizar
desde 1.2.x:

- **Classic:** `/BIN/BRZX` y `/BIN/BRZX.BIN` del paquete Classic.
- **Spectrum Next:** `/DOT/BRZXN` y `/DOT/BRZXN.BIN` del paquete Next.
  Si tienes una instalación antigua en `/BIN`, elimina allí `BRZXN`,
  `BRZXN.BIN`, `BRZXN.BAK` y `BRZXN.NEW` después de instalar el par en `/DOT`.

**Check Updates** en Qt instala por la red una pareja publicada; la CLI hace lo
mismo con `bridgezx update --target classic IP` o
`bridgezx update --target next IP` cuando la compilación correspondiente está
en el ordenador. Para una primera instalación, o cuando un receptor Classic
antiguo rechaza el binario más grande, copia la pareja a la tarjeta SD. El
selector de máscaras de Next necesita el cargador de la misma compilación
aunque el BIN ya esté al día.

## Usar BridgeZX

<a id="4-use-the-desktop-client"></a>

### El cliente de escritorio

La instalación, la cola, las actualizaciones y la línea de comandos se
documentan en la [guía del cliente de escritorio](client/READMEsp.md). En los
envíos del ordenador al Spectrum, la columna **On Spectrum** muestra la ruta
adaptada exacta de cada fichero antes de enviar nada, y cada fila indica su
propio resultado. Para recibir, selecciona **Receive from Spectrum** y
**Enable reception** antes de enviar desde el Spectrum; la misma ventana lista
los ficheros recibidos y los resultados.

<a id="5-names-and-folders"></a>

### Nombres y carpetas

Las carpetas se crean en la tarjeta SD tal como aparecen en la cola, y las
carpetas enviadas desde el Spectrum conservan sus subcarpetas en el ordenador.

- **Next** conserva la grafía ASCII larga después de adaptar los caracteres no
  compatibles, incluso en árboles profundos con nombres largos.
- **Classic** acorta cada componente de la ruta a un alias 8.3 determinista,
  salvo que detecte esxDOS 0.9.0 o posterior; entonces se comporta como Next.
  Un nombre de más de 65 caracteres sigue recibiendo su alias 8.3, y una cola
  con alguna ruta de más de 126 caracteres se envía entera con alias 8.3.

Por ejemplo, `Rainbow Islands.tap` pasa a `RAINBOW_.TAP` en Classic y se
mantiene como `Rainbow Islands.tap` en Next. Si esxDOS rechaza un nombre, el
receptor muestra el error de ese fichero.

<a id="6-sending-many-files"></a>

### Enviar muchos ficheros

Un envío del ordenador al Spectrum de más de 99 ficheros sigue siendo una sola
operación en pantalla. El cliente divide el trabajo por detrás; el Spectrum
mantiene un único contador, un único total y una única barra de progreso.
Entre las partes puede aparecer un momento
**Preparing next batch of files...**: es el empalme, no una segunda
transferencia.

<a id="7-speed-and-remaining-time"></a>

### Velocidad y tiempo restante

`VEL` es la velocidad actual. `ETA` es el tiempo que queda para **todo lo que
sigue en la cola**, no solo para el fichero actual. En Classic, si las
compilaciones del servidor y del escritorio coinciden, los ficheros adecuados
se comprimen durante la transferencia; el fichero de la SD no cambia, y los
que no se comprimen lo suficiente viajan tal cual. Las cifras dependen del
UART, del firmware del ESP, del Wi-Fi y de la tarjeta SD: son una lectura en
vivo, no una promesa.

<a id="8-when-a-file-fails"></a>

### Si un fichero falla

Cada fichero se comprueba después de escribirlo. Un fichero defectuoso se marca
`FAIL` y se borra de la tarjeta SD, el resto de la cola continúa y el resumen
final cuenta los errores. Si cancelas desde el ordenador o se cae la red, el
cliente lo indica; nunca presenta un envío a medias como un éxito.

- **Next:** BREAK cancela una transferencia activa. BREAK en espera vuelve al
  menú de NextZXOS y deja el ESP a 115200 baudios, para que otros comandos dot
  Wi-Fi funcionen de inmediato.
- **Classic:** BREAK en espera detiene el servidor del ESP y vuelve a BASIC con
  tu programa intacto. Si un programa grande o un `CLEAR` bajo llegan a la RAM
  32128–65280, BREAK se ignora ahí; en ese caso, reinicia el Spectrum.

<a id="10-port-and-destination-folder"></a>
<a id="spectrum-commands"></a>

## Comandos del Spectrum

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

### Enviar desde el Spectrum

| Origen tras `-send` | Ficheros copiados al ordenador |
| --- | --- |
| `"."` | Contenido del directorio actual y de sus subdirectorios |
| `"*"` | Ficheros del directorio actual, incluidos los nombres sin extensión |
| `"*.tap"` | Ficheros TAP del directorio actual |
| `"**/*.tap"` | Ficheros TAP de aquí y de los subdirectorios, con rutas relativas |
| `"GAMES/disk?.trd"` | Ficheros coincidentes directamente en GAMES, bajo GAMES en el PC |
| `"GAMES/**/README"` | Ficheros llamados README en cualquier lugar bajo GAMES |

<details>
<summary><b>Todas las reglas de <code>-send</code></b></summary>

- El puerto por defecto es 6144. En una transferencia, un puerto explícito
  (1–65535) va entre HOST y el origen. En `-send pc 1942`, el último token es
  el nombre del fichero. En `-send -to pc 1942`, es el puerto que se guarda.
- `-send -to HOST [PORT]` guarda la dirección del ordenador que escucha sin
  hacer ninguna transferencia. Classic usa `/BIN/BRZX.CFG` y Next usa
  `/DOT/BRZXN.CFG`. Next también acepta `.brzxn -send HOST`, que solo guarda.
  Un destino explícito en un envío también actualiza el CFG en Next, y en
  Classic tras un envío correcto.
- Con un destino guardado, pon entre comillas un nombre simple como
  `"GAME.TAP"` o `"GAMES"`. Un `.` o `..` solos, una ruta con barra o un patrón
  con comodines pueden ir sin comillas. Usa comillas con espacios y con rutas
  que incluyan la unidad.
- Las letras ASCII coinciden sin distinguir mayúsculas de minúsculas, `*`
  coincide con cero o más caracteres y `?` con un carácter dentro de un nombre
  de fichero. Los patrones se aplican al último componente; un único `**/`
  justo delante de él incluye los subdirectorios.
- Un directorio con nombre, como `"GAMES"`, copia todo el árbol bajo `GAMES/`.
  Usa un solo origen por comando. Una selección vacía muestra `No files to send`
  y termina antes de conectar.
- En Classic, `-send` se ejecuta desde `BRZX.BIN` y vuelve a BASIC al pulsar
  una tecla, con el programa, las variables y los UDG intactos. Toma prestada
  la memoria 32128–65280; si un programa, `CLEAR` o la pila la usan, muestra
  `-send needs RAM 32128-65280 free` y no cambia nada. Con un `BRZX.BIN`
  antiguo muestra `Update BRZX.BIN for -send`.

</details>

### Recibir en el Spectrum

<details>
<summary><b>Puerto, carpeta de destino y modos</b></summary>

- La carpeta de destino es una sola palabra en la unidad actual. Las rutas con
  letra de unidad y dos puntos se rechazan. Para encadenar una sentencia BASIC
  tras una carpeta de una sola letra, deja un espacio antes de los dos puntos
  (`D :PRINT 1`).
- Una carpeta existente, absoluta o relativa, se usa tal cual. Una carpeta que
  no existe se crea (solo el último nombre; la carpeta padre debe existir). Sin
  carpeta, los ficheros van al directorio actual.
- Si BridgeZX no puede seleccionar o leer el destino, muestra `DIR ERR` y se
  detiene antes de recibir. Para salir, reinicia el Classic o pulsa una tecla
  en el Next.
- `-unsafe` permite transferencias a `/SYS` y `/TMP` durante esta sesión; la
  imagen estándar protege ambas carpetas. El fichero del servidor en uso
  (`/BIN/BRZX.BIN` o `/DOT/BRZXN.BIN`) siempre pasa por el actualizador.
- En Next, el modo automático por defecto usa 2 Mbaudios cuando el enlace
  UART/ESP lo verifica y, si no, vuelve a la velocidad segura (aparece
  `SAFE MODE` en pantalla). `-fast` y `-safe` fuerzan uno u otro modo.

</details>

La opción `--destination` del cliente coloca un envío completo bajo una ruta
relativa; consulta la [guía de la línea de comandos](client/READMEsp.md#4-linea-de-comandos).

<a id="9-updates"></a>

## Actualizaciones y seguridad

El cliente de escritorio puede actualizarse a sí mismo, actualizar el servidor
Spectrum conectado o ambos ([detalles](client/READMEsp.md#3-actualizaciones)).
Qt actualiza o reinstala el cargador y el `.BIN` desde el ZIP de la máquina
conectada; con manifiestos antiguos, la actualización es solo del binario. El
Spectrum conserva el `.BIN` anterior como `.BAK`.

> [!IMPORTANT]
> BRXQ v3 comprueba el destino de la actualización y la integridad del binario,
> pero no autentica al remitente. Ejecuta el servidor del Spectrum solo en una
> LAN de confianza.

<a id="12-limits"></a>

## Límites

- Como máximo 999 ficheros por envío y 2 MiB por fichero.
- Un fichero fallido no detiene los siguientes; el resultado final lista todos
  los fallos.
- El cliente distingue entre un tiempo de espera agotado, una conexión cerrada,
  un error de socket, una cancelación y un envío cuyo resultado quedó sin
  confirmar cuando ya se habían transmitido todos los bytes.

<a id="11-command-line"></a>
<a id="13-how-it-works"></a>

## Cómo funciona

```mermaid
flowchart LR
  subgraph PC["Ordenador"]
    direction TB
    GUI["Aplicación de escritorio Qt"]
    CLI["CLI bridgezx"]
    ENG["Motor de transferencia compartido"]
    GUI --> ENG
    CLI --> ENG
  end
  ENG <-->|"TCP · puerto 6144"| ESP["Módulo Wi-Fi ESP<br/>(firmware AT de serie)"]
  ESP <-->|"UART"| ZX["Servidor Spectrum<br/>BRZX · BRZXN"]
  ZX <--> SD[("Tarjeta SD<br/>esxDOS · NextZXOS")]
```

- **Cliente de escritorio** — la ventana Qt y la línea de comandos de Python
  llaman al mismo motor (`client/bridgezx/transfer.py`); la ventana es solo un
  adaptador.
- **Servidor Spectrum** — un cargador (`BRZX` / `BRZXN`) que carga un binario
  en `#8000` (`BRZX.BIN` / `BRZXN.BIN`). El binario también contiene el emisor
  de `-send`. Classic y Next son compilaciones distintas, cada una con su
  propio controlador UART, sus reglas de nombres y su firma.
- **Módulo ESP** — un puente de TCP a UART que usa el firmware AT que ya
  tenga. En él no se ejecuta nada de BridgeZX.
- **esxDOS / NextZXOS** — carga el servidor y escribe en la tarjeta SD.

No hay cuenta ni nube, y no queda nada en ejecución en el ordenador cuando
cierras la ventana.

<details>
<summary><b>Una transferencia, paso a paso</b></summary>

1. El cliente monta la cola, comprueba tamaños y nombres, y calcula la ruta
   Spectrum de cada entrada.
2. Abre una conexión TCP al puerto `6144` (o al que hayas elegido) y envía un
   manifiesto de hasta 99 ficheros.
3. El Spectrum crea las carpetas, acepta cada fichero, lo escribe, comprueba un
   CRC-16/CCITT y responde `OK` o `ER`.
4. Si quedan más ficheros, el cliente envía el manifiesto siguiente en una
   conexión nueva. El Spectrum trata todos los manifiestos como una sola
   operación: la numeración, los totales y el resumen final no se reinician.
5. Una cancelación desde el cliente queda asociada a su operación: el Spectrum
   detiene esa misma operación, no lo que haya en ese momento en el socket.

Para una actualización emparejada, el cliente envía el cargador como un fichero
ordinario `BRZX.LDR` o `BRZXN.LDR` y después el binario. El Spectrum valida el
fichero `.NEW`, conserva el `.BIN` antiguo como `.BAK`, instala el nuevo,
confirma y se reinicia; el cliente consulta al servidor reiniciado para
confirmar su versión.

El formato de trama deriva de [LAIN](https://github.com/nihirash/Lain), de Alex
Nihirash. La cola, los nombres, las actualizaciones y la separación
Classic/Next son de BridgeZX.

</details>

<a id="14-build-from-source"></a>

## Compilar desde el código fuente

El desarrollo se realiza en
[`BridgeZXadv`](https://github.com/IgnacioMonge/BridgeZXadv); los paquetes
públicos se publican desde [`BridgeZX`](https://github.com/IgnacioMonge/BridgeZX).
El servidor necesita GNU Make y `sjasmplus`:

```bash
git submodule update --init vendor/UartZX
make -C server brzx next-poc senders
python3 -m pip install z80==1.2.0
python3 -m unittest discover -s server/tests -v
```

Las pruebas combinan comprobaciones del código fuente con la ejecución de los
binarios compilados; si faltan los binarios, esas pruebas se omiten, y si están
desactualizados fallan con `Stale server binaries`. No emulan la temporización
del hardware, las interrupciones ni las tarjetas SD: las pruebas automáticas no
sustituyen una pasada en un Spectrum real. El desarrollo, las pruebas y el
empaquetado nativo del cliente están en la
[guía del cliente](client/READMEsp.md).

| Ruta | Qué es |
|---|---|
| `client/bridgezx/` | Motor de transferencia, protocolo, nombres, CRC, actualizaciones |
| `client/bridgezx/gui/` | Ventana Qt |
| `server/` | Cargador y binario Z80 (Classic por defecto) |
| `server/build/next/` | Compilación Next que genera `make -C server next-poc` |
| `client/tests/`, `server/tests/` | Pruebas unitarias y guardas de código |

<a id="15-credits"></a>

## Créditos

BridgeZX usa el protocolo de transferencia LAIN de
[Alex Nihirash](https://github.com/nihirash/Lain). La fuente de 64 columnas de
la compilación Next procede de Bow Commander, de Shrek / MB Maniax.

<p align="center">
  <img src="assets/readme/divider.svg" alt="" width="114"><br><br>
  Copyright © 2025–2026 M. Ignacio Monge García · <a href="LICENSE">Licencia MIT</a><br>
  <a href="#top">Volver arriba ↑</a>
</p>
