<p align="center">
  <img src="assets/branding/bridgezx-logo.png" alt="BridgeZX" width="640">
</p>

<p align="center">
  <strong>Transferencias rápidas y fiables por Wi-Fi a ZX Spectrum.</strong><br>
  Ficheros y carpetas desde Windows, macOS y Linux · ZX Spectrum Classic y Next
</p>

<p align="center">
  <img src="https://img.shields.io/badge/versi%C3%B3n-1.2.0%20Blazing%20Star-0099cc" alt="Versión 1.2.0 Blazing Star">
  <img src="https://img.shields.io/badge/transferencia-Wi--Fi%20%7C%20TCP-00a6a6" alt="Transferencia: Wi-Fi y TCP">
  <img src="https://img.shields.io/badge/escritorio-Windows%20%7C%20macOS%20%7C%20Linux-41a657" alt="Escritorio: Windows, macOS y Linux">
  <img src="https://img.shields.io/badge/Spectrum-Classic%20%7C%20Next-d52b1e" alt="Spectrum: Classic y Next">
  <img src="https://img.shields.io/badge/licencia-MIT-555" alt="Licencia: MIT">
</p>

<p align="center">
  <a href="README.md">English</a> ·
  <a href="https://github.com/IgnacioMonge/BridgeZX/releases/latest">Descargas</a> ·
  <a href="CHANGELOG.md">Historial de cambios</a> ·
  <a href="client/READMEsp.md">Guía del cliente</a>
</p>

---

BridgeZX copia ficheros por Wi-Fi desde un ordenador a la tarjeta SD de
un ZX Spectrum o un Spectrum Next. En el Spectrum se ejecuta un servidor
pequeño; en el ordenador usas la aplicación de escritorio o el cliente
de línea de comandos.

Esta página es la guía de uso. Los últimos apartados son para quien
quiera compilar BridgeZX o cambiar cómo funciona.

### Novedades de la versión 1.2.0 — Blazing Star

- Las transferencias en Spectrum Next son ahora mucho más rápidas. BridgeZX
  selecciona automáticamente el enlace de alta velocidad cuando supera la
  verificación, vuelve de forma segura al modo alternativo cuando hace falta y
  acelera también las transferencias en modo de compatibilidad. `-fast` y
  `-safe` permiten fijar el modo si se prefiere.
- Spectrum Next funciona ahora con el firmware Wi-Fi ESP original del KS2 sin
  tener que flashearlo. BridgeZX detecta automáticamente el firmware antiguo y
  el cliente de escritorio indica cuándo está activo el modo de compatibilidad.
- BREAK durante la espera vuelve a NextZXOS sin reiniciar y restaura el prompt
  y el estado del ESP para otras herramientas Wi-Fi. Durante una transferencia,
  BREAK la cancela y el cliente de escritorio informa de la cancelación.
- Next arranca más rápido y se recupera mejor después de un reinicio parcial,
  otro programa de red o una sesión anterior de BridgeZX.
- El comando de Next sigue ahora la convención de NextZXOS y se instala en
  `/DOT`. Actualizar desde la 1.1 exige copiar manualmente los dos ficheros de
  Next una sola vez; las actualizaciones posteriores vuelven a ser automáticas.
- El indicador de espacio de la SD conserva ahora la misma escala al
  actualizarse durante una transferencia.

## Índice

1. [Si ya usas la 1.1.x](#1-si-ya-usas-la-11x)
2. [Qué hace falta](#2-que-hace-falta)
3. [Instalación](#3-instalacion)
4. [Usar el cliente de escritorio](#4-usar-el-cliente-de-escritorio)
5. [Nombres y carpetas](#5-nombres-y-carpetas)
6. [Enviar muchos ficheros](#6-enviar-muchos-ficheros)
7. [Velocidad y tiempo restante](#7-velocidad-y-tiempo-restante)
8. [Si un fichero falla](#8-si-un-fichero-falla)
9. [Actualizaciones](#9-actualizaciones)
10. [Puerto y carpeta de destino](#10-puerto-y-carpeta-de-destino)
11. [Línea de comandos](#11-linea-de-comandos)
12. [Límites](#12-limites)
13. [Cómo funciona](#13-como-funciona)
14. [Compilar desde las fuentes](#14-compilar-desde-las-fuentes)
15. [Créditos](#15-creditos)

<a id="1-si-ya-usas-la-11x"></a>
## 1. Si ya usas la 1.1.x

La versión pública anterior a la 1.2.0 es la 1.1.2. La actualización depende de
la máquina:

- **Spectrum Next:** copia manualmente `BRZXN` y `BRZXN.BIN` en `/DOT` y elimina
  después los antiguos `BRZXN`, `BRZXN.BIN`, `BRZXN.BAK` y `BRZXN.NEW` de
  `/BIN`. La versión 1.2 admite firmware ESP moderno y antiguo, por lo que su
  fichero `BRZXN.BIN` es mayor de lo que acepta el cargador 1.1. La
  actualización automática solo sustituye `BRZXN.BIN`: no puede cambiar el
  cargador `BRZXN` ni mover el comando de `/BIN` a `/DOT`. Por eso esta
  actualización es manual una sola vez; las siguientes actualizaciones del
  servidor Next vuelven a ser automáticas.
- **Classic:** el cargador y su ubicación en `/BIN` no han cambiado. Actualiza
  el servidor desde la aplicación de escritorio o sustituye `BRZX.BIN`
  manualmente.
- **Cliente de escritorio:** instala también la versión 1.2.0. Es necesaria
  cuando un Next utiliza el nuevo modo compatible con firmware ESP antiguo.

Si actualizas directamente desde la 1.0, sustituye manualmente los dos ficheros
correspondientes del Spectrum, igual que en una primera instalación.

<a id="2-que-hace-falta"></a>
## 2. Qué hace falta

**En el Spectrum**

- Un ZX clásico (divMMC / ZX-Uno y su módulo Wi-Fi ESP) o un Spectrum
  Next.
- El ordenador y el Spectrum en la misma red. El puerto por defecto es
  `6144`.

**En el ordenador**

- El paquete de escritorio de tu sistema o Python 3.10+ para ejecutarlo
  desde el código fuente. Consulta la [guía del cliente](client/READMEsp.md)
  para ver la instalación, los requisitos de cada plataforma y el uso
  desde la línea de comandos.

<a id="3-instalacion"></a>
## 3. Instalación

Cada versión publica paquetes de servidor Spectrum distintos para
Classic y Next. No mezcles sus ficheros. Los paquetes de escritorio
figuran en la [guía del cliente](client/READMEsp.md).

| Qué | Para | Fichero |
|---|---|---|
| Servidor Classic | ZX con divMMC / ZX-Uno | `BridgeZX-<version>-ZX.zip` |
| Servidor Next | Spectrum Next | `BridgeZX-<version>-Next.zip` |

### Spectrum

Classic — copia a `/BIN` los dos ficheros del paquete `-ZX.zip`:

```text
/BIN/BRZX
/BIN/BRZX.BIN
```

Después:

```basic
.brzx
```

Next — extrae en la raíz de la SD la carpeta `DOT` del paquete `-Next.zip`,
o copia los dos ficheros a `/DOT`:

```text
/DOT/BRZXN
/DOT/BRZXN.BIN
```

Después:

```basic
.brzxn
```

Al migrar una instalación Next existente, elimina los antiguos
`/BIN/BRZXN`, `/BIN/BRZXN.BIN`, `/BIN/BRZXN.BAK` y `/BIN/BRZXN.NEW`
después de instalar el par en `/DOT`. Este traslado requiere una única copia
manual en la SD; las actualizaciones posteriores vuelven a sustituir solo
`BRZXN.BIN` automáticamente.

La primera instalación, el paso de la 1.0 a la 1.1, el traslado de Next a la
1.2.0 y cualquier versión cuyas notas indiquen que ha cambiado el cargador
requieren los dos ficheros. Las demás actualizaciones del servidor normalmente
solo sustituyen el `.BIN`.

| ZX clásico | Spectrum Next |
|---|---|
| ![Servidor Classic esperando ficheros](assets/screenshots/release-1.1.2/classic/server-ready-sd-banner.png) | ![Servidor Next esperando ficheros](assets/screenshots/release-1.1.2/next/server-ready-sd-banner.png) |

*Pantalla en espera. La cabecera muestra la IP y el puerto que escribirás en el
ordenador. La banda de información identifica Classic o Next, su versión de
DOS, y la capacidad y el uso actual de la SD.*

<a id="4-usar-el-cliente-de-escritorio"></a>
## 4. Usar el cliente de escritorio

La instalación, el uso de la aplicación, la gestión de la cola, las
actualizaciones y los ejemplos de la línea de comandos se explican en
la [guía del cliente BridgeZX](client/READMEsp.md). La aplicación
muestra antes del envío la ruta Spectrum adaptada exacta e informa por
separado del resultado de cada fichero.

<p align="center">
  <img src="assets/screenshots/release-1.1.2/desktop/windows-next-transfer-in-progress.png" alt="Cliente de escritorio Qt de BridgeZX transfiriendo ficheros a un Spectrum Next" width="840">
</p>

<p align="center"><em>El cliente de escritorio Qt durante una transferencia a Spectrum Next.</em></p>

<a id="5-nombres-y-carpetas"></a>
## 5. Nombres y carpetas

Las carpetas se crean en la tarjeta SD tal como aparecen en la cola.
Classic acorta cada componente de la ruta a 8.3. Next conserva el
nombre ASCII largo después de adaptar los caracteres no compatibles.

Por ejemplo, `Rainbow Islands.tap` pasa a `RAINBOW_.TAP` en Classic y se
mantiene como `Rainbow Islands.tap` en Next. Los títulos de carpeta siguen la
misma regla. Next conserva árboles profundos con nombres largos; Classic
muestra nombres acortados deterministas y pliega la puntuación en sus alias
8.3.

<a id="6-enviar-muchos-ficheros"></a>
## 6. Enviar muchos ficheros

Un envío de más de 99 ficheros sigue siendo una sola operación en
pantalla. El cliente parte el trabajo por detrás; el Spectrum mantiene
un único contador y una única barra. Entre las dos mitades puede
aparecer un momento **Preparing next batch of files...**. Es el
empalme, no un segundo envío.

| Classic recibiendo | Next recibiendo | Classic completado |
|---|---|---|
| ![Classic recibiendo una cola con varios lotes](assets/screenshots/release-1.1.2/classic/server-transfer-in-progress.png) | ![Next recibiendo una cola con varios lotes](assets/screenshots/release-1.1.2/next/server-transfer-in-progress.png) | ![Transferencia Classic completada](assets/screenshots/release-1.1.2/classic/server-transfer-completed.png) |

*Ambos servidores mantienen un contador, total y ETA únicos durante todos los
lotes de manifiestos. La vista final conserva el resumen combinado de ficheros,
directorios, errores, tamaño, tiempo y velocidad media.*

<a id="7-velocidad-y-tiempo-restante"></a>
## 7. Velocidad y tiempo restante

`VEL` es la velocidad actual. `ETA` es el tiempo que queda para **todo
lo que sigue en la cola**, no para el fichero que está bajo el cursor.
La barra de abajo es el fichero actual.

Los números que ves dependen del UART, del firmware del ESP, del Wi-Fi
y de la tarjeta SD. Son una lectura en vivo, no una promesa.

<a id="8-si-un-fichero-falla"></a>
## 8. Si un fichero falla

Cada fichero se comprueba después de escribirlo. Uno defectuoso se
marca `FAIL` y se borra de la tarjeta SD. El resto de la cola sigue. El
resumen final incluye el recuento de errores.

Si cancelas desde el ordenador, o se cae la red, el cliente lo dice. No
trata un envío a medias como un éxito.

En Next, BREAK cancela una transferencia activa. Si pulsas BREAK mientras el
servidor espera, vuelve a NextZXOS, restaura el aspecto del prompt desde el que
se inició y deja el enlace ESP a 115200 baudios para poder usar inmediatamente
otros comandos dot Wi-Fi.

<a id="9-actualizaciones"></a>
## 9. Actualizaciones

El cliente de escritorio puede actualizarse a sí mismo, actualizar el
servidor Spectrum conectado o actualizar ambos. Consulta
[Actualizaciones en la guía del cliente](client/READMEsp.md#3-actualizaciones)
para ver la interfaz y el comportamiento de recuperación.

Una actualización del servidor desde la aplicación solo sustituye el `.BIN`.
El Spectrum guarda aparte el fichero nuevo, lo arranca y conserva una copia de
seguridad por si no llega a iniciarse. Hace falta copiar los dos ficheros a mano
durante la instalación inicial, al pasar de la 1.0 a la 1.1, al trasladar Next
a la 1.2.0 y cuando las notas de la versión indiquen que ha cambiado el
cargador.

BRXQ v3 comprueba el destino de la actualización y la integridad del
contenido, pero no autentica al remitente. Ejecuta el servidor del Spectrum
solo en una LAN de confianza. Una autenticación real exige una futura revisión
del protocolo y un aprovisionamiento seguro de claves; un token estático
compartido no crearía una frontera de seguridad útil.

<a id="10-puerto-y-carpeta-de-destino"></a>
## 10. Puerto y carpeta de destino

Los dos comandos del Spectrum aceptan un puerto y una carpeta
opcionales:

```text
.brzx  [puerto] [directorio]
.brzxn [-fast|-safe] [puerto] [directorio]
```

```basic
.brzx
.brzx 7000
.brzx /GAMES
.brzx 7000 /GAMES
.brzxn 6144 /DOWNLOADS
.brzxn -safe 6144 /DOWNLOADS
```

- Puerto por defecto: `6144`. Un número que no sea un puerto válido se
  ignora y se conserva el valor por defecto.
- En Next, el modo automático usa 2 Mbaudios si el enlace UART/ESP lo verifica
  y, si no, vuelve a la velocidad segura. `SAFE MODE` aparece sobre la línea de
  estado inicial sólo una vez cuando esa velocidad está activa; `-fast` y
  `-safe` fuerzan cada modo.
- La carpeta es una sola palabra, sin espacios, en la unidad actual.
  Las rutas con letra de unidad y dos puntos se rechazan.
- Una carpeta que ya existe, absoluta o relativa, se usa tal cual.
- Si no existe, BridgeZX crea solo ese último nombre. El padre tiene
  que estar ya.
- Sin carpeta, los ficheros van al directorio actual.
- Las carpetas de sistema, las temporales y el fichero vivo del
  servidor (`/BIN/BRZX.BIN` o `/DOT/BRZXN.BIN`) no se pueden usar como
  destino normal.

Configura el mismo puerto en el cliente. La sintaxis de la línea de
comandos figura en la
[guía del cliente](client/READMEsp.md#4-linea-de-comandos).

El cliente también proporciona `--destination` para colocar un envío
completo bajo una ruta relativa. Las reglas y los ejemplos están en la
[guía de la línea de comandos](client/READMEsp.md#4-linea-de-comandos).

<a id="11-linea-de-comandos"></a>
## 11. Línea de comandos

La CLI de Python comparte el motor de transferencia de la aplicación
de escritorio. Consulta la
[guía de la línea de comandos](client/READMEsp.md#4-linea-de-comandos)
para ver la instalación, los comandos y las reglas de las rutas de
destino.

<a id="12-limites"></a>
## 12. Límites

- Como máximo 999 ficheros en un envío.
- Como máximo 2 MiB por fichero.
- Un fichero fallido no detiene los siguientes. El resultado final
  lista todos los fallos.
- El cliente distingue entre un tiempo de espera agotado, una conexión
  cerrada, un error de socket, una cancelación y un envío cuyo resultado
  no se pudo confirmar después de transmitir todos los bytes.

<a id="13-como-funciona"></a>
## 13. Cómo funciona

Este apartado es para quien quiera cambiar BridgeZX o entender el
protocolo. No hace falta para enviar ficheros.

El desarrollo se realiza en
[`BridgeZXadv`](https://github.com/IgnacioMonge/BridgeZXadv).
Los paquetes públicos se publican desde
[`BridgeZX`](https://github.com/IgnacioMonge/BridgeZX).

### Piezas

- **Cliente de escritorio** — una aplicación Qt en Windows, macOS y
  Linux, más una línea de comandos en Python. Las dos llaman al mismo
  motor (`client/bridgezx/transfer.py`). La ventana es un adaptador;
  no implementa un segundo protocolo.
- **Servidor Spectrum** — un cargador (`BRZX` / `BRZXN`) que carga el
  binario del servidor en `#8000` (`BRZX.BIN` / `BRZXN.BIN`). Classic y
  Next son compilaciones distintas: otro controlador UART, otras
  reglas de nombres, otra firma.
- **Módulo ESP** — un puente TCP a UART. BridgeZX no se ejecuta en el ESP.
  Habla con el Spectrum a través del firmware AT que ese módulo ya
  tenga.
- **esxDOS / NextZXOS** — carga el servidor y escribe la tarjeta SD.

No hay cuenta, no hay nube y no hay ningún proceso que tenga que
seguir en el ordenador cuando cierras la ventana.

### Una transferencia

1. El cliente monta la cola completa, comprueba tamaños y nombres, y
   calcula la ruta Spectrum de cada entrada.
2. Abre una conexión TCP al puerto `6144` (o al que hayas elegido) y
   envía un manifiesto de hasta 99 ficheros.
3. El Spectrum crea carpetas, acepta cada fichero, lo escribe,
   comprueba un CRC-16/CCITT y responde `OK` o `ER`.
4. Si quedan más de 99 ficheros, el cliente envía el manifiesto
   siguiente en una conexión nueva. El Spectrum trata esos
   manifiestos como una sola operación: la numeración, los totales y
   el resumen final no se reinician.
5. La cancelación queda asociada a la operación: el Spectrum detiene
   ese envío, no «lo que haya en el socket».

El cliente 1.2.0 y el servidor Next acuerdan automáticamente el modo de
transferencia normal o compatible con firmware ESP antiguo. Un cliente anterior
rechaza el modo de compatibilidad en vez de intentar una transferencia insegura.
Los mecanismos antiguos de la 1.0 tampoco existen ya, por lo que los clientes
actuales y los servidores 1.0 se rechazan de forma limpia.

El formato de trama deriva de [LAIN](https://github.com/nihirash/Lain),
de Alex Nihirash. La cola, los nombres, las actualizaciones y la
separación Classic / Next son de BridgeZX.

### Nombres

Classic escribe un alias 8.3 determinista para cada fichero y cada
carpeta. Next escribe el nombre ASCII aceptado. El cliente decide esos
nombres antes de abrir el socket; por eso la columna **On Spectrum**
se puede mostrar de antemano.

### Actualización del servidor

Una actualización remota es un envío de un solo fichero: el binario del
servidor. El Spectrum lo guarda como `.NEW`, lo arranca en caliente y
solo lo confirma tras el primer sondeo de disponibilidad. Conserva una
copia `.BAK` por si necesita restaurar la versión anterior. El cargador
no se sustituye por este procedimiento.

### Árbol de este repositorio

| Ruta | Qué es |
|---|---|
| `client/bridgezx/` | Motor de transferencia, protocolo, nombres, CRC, actualizaciones |
| `client/bridgezx/gui/` | Ventana Qt |
| `server/` | Cargador y binario Z80 (Classic por defecto) |
| `server/build/next/` | Binario Next que produce `make -C server next-poc` |
| `client/tests/`, `server/tests/` | Pruebas unitarias y guardas de código |

Las pruebas automáticas no sustituyen una pasada en hardware Spectrum
real.

<a id="14-compilar-desde-las-fuentes"></a>
## 14. Compilar desde las fuentes

Servidor, GNU Make y `sjasmplus`:

```bash
make -C server
make -C server next-poc
```

El desarrollo, las pruebas y el empaquetado nativo del cliente se
explican en la [guía del cliente](client/READMEsp.md).

GitHub Actions genera los cuatro ficheros Spectrum y los cuatro
paquetes de escritorio. Una etiqueta de versión los publica usando
[`RELEASE_NOTES.md`](RELEASE_NOTES.md).

<a id="15-creditos"></a>
## 15. Créditos

BridgeZX usa el protocolo de transferencia LAIN de
[Alex Nihirash](https://github.com/nihirash/Lain).

Copyright © 2025–2026 M. Ignacio Monge García. [Licencia MIT](LICENSE).
