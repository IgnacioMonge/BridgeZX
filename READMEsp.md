<a id="top"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/readme/hero-light.svg">
    <img src="assets/readme/hero-light.svg" alt="BridgeZX 1.4 Direct Link: transferencias de ficheros por Wi-Fi entre ordenador y ZX Spectrum y entre dos Spectrum" width="100%">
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
ZX Spectrum —o directamente entre dos Spectrum sin ordenador—, compatible con
Classic (divMMC o ZX-Uno y módulo ESP) y Spectrum Next. Sin cables y sin cambiar
tarjetas: envía colas entre ordenador y Spectrum o directo de Spectrum a
Spectrum desde BASIC o el navegador de Next. En el ordenador funciona como
aplicación Qt (Windows, macOS y Linux) y línea de comandos en Python; en el
Spectrum, como un pequeño comando dot.

<a id="new-in-120--blazing-star"></a>
<a id="novedades-de-la-versión-120--blazing-star"></a>
<a id="new-in-13--round-trip"></a>
<a id="new-in-14--direct-link"></a>

## Novedades de 1.4 — Direct Link

**Direct Link** conecta dos ZX Spectrum directamente por Wi-Fi sin ordenador
de por medio. La versión 1.4 amplía además el límite hasta casi 4 GiB, añade
cambio rápido entre dos tarjetas SD, lleva la gráfica de velocidad en vivo a
ambos sentidos en Classic, acelera la carga y la recepción en Next y reúne todas
las mejoras acumuladas desde 1.3.0.

<p align="center">
  <img src="assets/readme/p2p.webp" alt="Transferencia directa Direct Link desde un Spectrum Next (.brzxn -send) a un ZX Spectrum Classic (.brzx) mostrando [NX]" width="100%">
</p>
<p align="center"><sub>Captura real de Direct Link (emulador ZEsarUX): un Spectrum Next envía <code>GAMES/*.TAP</code> con <code>.brzxn -send</code> directamente a un Classic sin ordenador de por medio.</sub></p>

### Novedades principales

- **Transferencias directas Spectrum ↔ Spectrum (sin PC).** `.brzx -send` y
  `.brzxn -send` funcionan entre Classic ↔ Next, Classic ↔ Classic y Next ↔ Next
  con `1.4` en ambos equipos. Detectan automáticamente si el destino es un
  ordenador (`[PC]`), un Classic (`[ZX]`) o un Next (`[NX]`), muestran ese
  indicador delante de la IP, adaptan nombres largos o alias 8.3 sin
  colisiones en toda la cola, admiten ficheros vacíos (`0` bytes) entre
  Spectrum 1.4 y detienen la operación al instante con BREAK.
- **Ficheros y colas de hasta 4 GiB.** Los ficheros sueltos y colas de hasta
  999 elementos alcanzan casi 4 GiB (`4.294.967.295` bytes) en ambos sentidos
  con los dos extremos actualizados, dejando atrás el límite de 2 MiB. Los
  ficheros comprimibles de menos de 2 GiB enviados desde el PC a Classic se
  comprimen automáticamente durante el envío.
- **Dos tarjetas SD (tecla `D`).** En Next KS3, KS1/KS2 con segunda tarjeta o
  divMMC doble, pulsa `D` en espera para cambiar de unidad receptora (`C:>`/`D:>`
  o `hd0`/`hd1`). El destino, el espacio libre y la barra de uso cambian con
  ella, y al salir se restaura la unidad original.
- **Gráfica de velocidad en vivo en Classic.** Sustituye la barra global
  antigua por un gráfico de barras punteado en tiempo real tanto al recibir como
  al enviar, con velocidad UART real compartida con el cliente de escritorio,
  10 líneas por página y cabecera `N`.

### Más velocidad y suavidad en Spectrum Next

- **Transferencias mucho más rápidas, sobre todo con firmware ESP antiguo.** La
  escritura directa en sectores de la SD y búferes mayores alcanzaron
  **122 KiB/s** (`2,0 MiB` en `16,8 s`) en un KS2 físico con ESP-AT 1.2.0.0.
  El envío desde KS2 o KS3 con firmware ESP antiguo funciona ahora a 2 Mbaudios
  con control de flujo por hardware (**93 KiB/s** en 4 MiB; placas anteriores
  bajan automáticamente a 230400 baudios).
- **Arranque más rápido y ajustes visuales.** Next arranca mucho antes, estrena
  el logotipo `bridgezx` a dos brillos y la columna `N` como Classic, reescala
  con suavidad la gráfica hasta 199 KB/s sin arranque plano ni parpadeos en el
  porcentaje, y limita el pitido de cierre al final de toda la cola (los errores
  siguen sonando al momento).
- **Correcciones de fiabilidad.** Los ficheros con largos bloques de bytes `FF`
  (como imágenes de flash o ROM) ya no se quedan bloqueados al enviar desde
  Next; la recepción a 2 Mbaudios se recupera sin caer a ~10 KiB/s; las
  respuestas irregulares en ESP de KS3 dejan de provocar falsos timeouts; y
  las actualizaciones por Wi-Fi funcionan sea cual sea la tarjeta SD activa.

### Classic más rápido, controles seguros y arreglos en escritorio

- **Classic más rápido en ambos sentidos.** Lectura y escritura UART más
  rápidas, escritura SD alineada, CRC acelerado, lectura anticipada al enviar
  y redibujado ligero reducen los tiempos reales de envío y recepción.
- **Controles más seguros y resultados claros.** Pulsar BREAK en espera pide
  ahora una segunda pulsación antes de salir; todos los ficheros fallidos en
  colas grandes aparecen en el resumen final; las cancelaciones conservan el
  último progreso visible mientras reconecta; las opciones `-opción`
  desconocidas se rechazan en lugar de tratarse como carpetas; las
  actualizaciones fallidas limpian su entrada; y `.brzxn -fast` se retira (el
  modo automático ya usa 2 Mbaudios si el enlace responde; se mantiene `-safe`).
- **Cliente de escritorio (incluido macOS).** Resuelve el cierre al arrancar
  en versiones recientes de macOS (paquetes con Qt 6.11.3; las instalaciones
  afectadas de 1.2.0/1.3.0 deben sustituirse manualmente); reintenta la
  comprobación tras actualizar mientras el Spectrum reinicia; omite los picos
  iniciales del búfer en velocidad sin comprimir; y formatea colas grandes en `GB`.

La lista completa está en el [historial de cambios](CHANGELOG.md).

## Lo más destacado

<table>
  <tr>
    <td width="33%" valign="top">
      <h3>⇄ PC ↔ ZX y ZX ↔ ZX</h3>
      Ordenador ↔ Spectrum desde escritorio o consola, y directo Spectrum ↔
      Spectrum sin PC con <code>-send</code>.
    </td>
    <td width="33%" valign="top">
      <h3>▦ Hasta 999 ficheros (&lt; 4 GiB)</h3>
      Una operación, un contador y un porcentaje, hasta <code>4 GiB - 1 B</code>
      por fichero o cola.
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
      Next y esxDOS 0.9.0+ conservan los nombres largos; Classic aplica alias
      8.3 únicos en toda la operación.
    </td>
    <td width="33%" valign="top">
      <h3>» Rápido en ambos</h3>
      Escritura directa en SD y UART a 2 Mbaudios en Next, compresión automática
      en Classic, gráfica en vivo y ETA global en ambos.
    </td>
    <td width="33%" valign="top">
      <h3>↻ Se actualiza solo</h3>
      El cliente de escritorio se actualiza a sí mismo y al servidor del
      Spectrum desde 1.4, conservando <code>.BAK</code>.
    </td>
  </tr>
</table>

## Míralo en acción

Todas las pantallas siguientes son capturas reales de la compilación 1.4.0 en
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

<p align="center">
  <img src="assets/readme/round-trip.webp" alt="El cliente de escritorio Qt envía una cola a un Spectrum Next y después el Next devuelve ficheros con .brzxn -send" width="100%">
</p>
<p align="center"><sub>Ordenador ↔ Next, con el Spectrum en grande y el emisor a la izquierda: el cliente de escritorio envía a un Spectrum Next y después el Next devuelve ficheros con <code>.brzxn -send</code>.</sub></p>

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
- **Spectrum → Spectrum (`Direct Link`):** abre `.brzx` o `.brzxn` en el
  Spectrum receptor y ejecuta `.brzx -send <IP_DEL_SPECTRUM> "GAME.TAP"` o
  `.brzxn -send <IP_DEL_SPECTRUM> "**/*.tap"` en el emisor, sin usar el PC.

La primera vez que activas la recepción, el cortafuegos de Windows Defender o
el de macOS puede preguntar si BridgeZX puede aceptar conexiones entrantes.
Permítelo en tu red privada; si no, el Spectrum indicará que no puede conectar.

<p align="center">
  <img src="assets/readme/next-ready.png" alt="Pantalla de espera del Spectrum Next con la IP, el puerto, el destino y el uso de la SD" width="55%">
</p>
<p align="center"><sub>La pantalla de espera muestra la IP y el puerto que debes escribir en el ordenador, la carpeta de destino y el uso de la tarjeta SD.</sub></p>

<a id="1-if-you-already-use-11x"></a>
<a id="1-updating-to-121"></a>

## Actualizar a 1.4

> [!IMPORTANT]
> **Cambio manual único desde 1.3.0:** `1.4.0` estrena un nuevo formato
> comprimido del servidor y no puede actualizarse por red directamente desde
> `1.3.0`. Instala el cliente de escritorio `1.4.0` y copia **los dos ficheros
> del Spectrum** una vez a la tarjeta SD. A partir de `1.4.0`,
> **Check Updates** y `bridgezx update` volverán a actualizar la pareja por
> Wi-Fi.

- **Classic:** `/BIN/BRZX` y `/BIN/BRZX.BIN` del paquete Classic `1.4.0`.
- **Spectrum Next:** `/DOT/BRZXN` y `/DOT/BRZXN.BIN` del paquete Next `1.4.0`.
  Si tienes una instalación antigua en `/BIN`, elimina allí `BRZXN`,
  `BRZXN.BIN`, `BRZXN.BAK` y `BRZXN.NEW` después de instalar el par en `/DOT`.
  En NextZXOS 2.07+, abre `BRZXMENU.DOT` una vez tras extraer el ZIP.

Con `1.4.0` ya instalada, **Check Updates** en Qt instala por la red una pareja
publicada; la CLI hace lo mismo con `bridgezx update --target classic IP` o
`bridgezx update --target next IP`.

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
mantiene un único contador, un único total y un único porcentaje.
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

Con Classic 1.4 o posterior, el PC usa el mismo contador de recepción que el Classic para
`VEL` y la media final `AVG`. Cuenta los bytes que llegan por la UART después
de comprimir. Con compresión recibe una lectura por bloque o grupo. Sin
compresión la recibe al terminar cada fichero. La descompresión y las
escrituras en la SD cuentan en `TIME` y `ETA`. Con receptores anteriores
el PC sigue calculando la media sobre el tiempo total.

En Classic, el gráfico bajo esas cifras dibuja cada medio segundo una línea
vertical tan alta como la velocidad transmitida. Se desplaza cuando se llena.
Las líneas de puntos marcan el cero, la mitad y el tope de la escala, que se
ajusta a la velocidad más alta a la vista y se indica a la derecha. El
porcentaje junto al contador de ficheros corresponde a toda la cola.

<a id="8-when-a-file-fails"></a>

### Si un fichero falla

Cada fichero se comprueba después de escribirlo. Un fichero defectuoso se marca
`FAIL` y se borra de la tarjeta SD, el resto de la cola continúa y el resumen
final cuenta los errores. Si cancelas desde el ordenador o se cae la red, el
cliente lo indica; nunca presenta un envío a medias como un éxito.

- **Dos tarjetas SD** (Next KS3, KS1/KS2 con una segunda tarjeta o divMMC con
  dos ranuras): pulsa D en espera para recibir en la otra tarjeta. El destino y
  la barra de uso cambian con ella. La barra muestra la unidad: `C:>` o `D:>` en
  Next, `hd0` o `hd1` en Classic. Las actualizaciones del servidor van siempre a
  la tarjeta desde la que arrancó BridgeZX o, en Next, a C:. Al salir, BridgeZX
  vuelve a la unidad inicial.
- **Next:** BREAK cancela una transferencia activa. BREAK dos veces en espera vuelve al
  menú de NextZXOS y deja el ESP a 115200 baudios, para que otros comandos dot
  Wi-Fi funcionen de inmediato.
- **Classic:** BREAK dos veces en espera detiene el servidor del ESP y vuelve a BASIC con
  tu programa intacto. Si un programa grande o un `CLEAR` bajo llegan a la RAM
  32128–65280, BREAK se ignora ahí; en ese caso, reinicia el Spectrum.

<a id="10-port-and-destination-folder"></a>
<a id="spectrum-commands"></a>

## Comandos del Spectrum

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
  `SAFE MODE` en pantalla). Si los ficheros siguen fallando a 2 Mbaudios,
  `-safe` fuerza la velocidad segura; solo afecta a lo que recibe el Next.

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
> BridgeZX comprueba el destino de la actualización y la integridad del binario,
> pero no autentica al remitente. Ejecuta el servidor del Spectrum solo en una
> LAN de confianza.

<a id="12-limits"></a>

## Límites

- Hasta 999 ficheros y menos de 4 GiB (`4.294.967.295` bytes) en total por
  envío y por fichero (requiere versión 1.4 o posterior en ambos lados). Dos Spectrum
  `1.4.0` también transfieren ficheros vacíos (`0` bytes) en modo directo; la
  cola del escritorio omite ficheros vacíos.
- En envíos directos Spectrum → Spectrum hacia un receptor `1.3.0`, el emisor
  pide actualizar con `Update receiver to 1.4.0+`. Las opciones `-opción`
  desconocidas en `.brzx`/`.brzxn` se rechazan en lugar de tratarse como rutas.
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
  ESP <-.->|"Direct Link · TCP 6144<br/>Spectrum ↔ Spectrum"| PEER["Otro Spectrum<br/>ESP + BRZX / BRZXN"]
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
make -C server test
```

(`python3 -m unittest discover -s server/tests -v` sigue siendo compatible
para ejecutar pruebas concretas; `make -C server test` compila y lanza la
batería completa en paralelo con `server/run_tests.py`.)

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
