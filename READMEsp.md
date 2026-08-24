# BridgeZX

<p align="center">
  <img src="assets/branding/bridgezx-logo.png" alt="BridgeZX" width="640">
</p>

BridgeZX copia ficheros por Wi-Fi desde un ordenador a la tarjeta SD de
un ZX Spectrum o un Spectrum Next. En el Spectrum se ejecuta un servidor
pequeño; en el ordenador usas la aplicación de escritorio o el cliente
de línea de comandos.

[English](README.md) · [Guía del cliente](client/READMEsp.md) · [Descargas](https://github.com/IgnacioMonge/BridgeZX/releases/latest) · [Historial de cambios](CHANGELOG.md)

Esta página es la guía de uso. Los últimos apartados son para quien
quiera compilar BridgeZX o cambiar cómo funciona.

### Novedades de la versión 1.1.2

- Los datos UART ajenos ya no pueden desplazar los resultados: los errores de
  fichero tienen prioridad y el ACK binario solo se acepta como respuesta
  exacta de un byte.
- Los envíos largos con varios lotes sobreviven a conexiones ajenas, cabeceras
  externas incompletas, cancelaciones mal formadas y cierres de socket que no
  pertenecen a la operación activa.
- La cancelación y la actualización automática son más seguras en Windows,
  Linux y macOS: los workers conservan la propiedad del socket, la extracción
  está acotada y se puede cancelar, y se rechazan servidores para otro destino.
- Spectrum Next recupera ahora el ESP después de un reinicio suave desde otro
  TAP; los servidores eliminan trabajo duplicado de los manifiestos y conservan
  más margen bajo el límite del cargador.
- La capacidad y el uso de la SD se muestran y actualizan con seguridad. Los
  banners del escritorio y del Spectrum también se han renovado. BRXQ v3 `q3`
  y los cargadores 1.1 no cambian.
- Classic y Next comparten ahora el nombre visible **BridgeZX**. El servidor
  identifica por separado la máquina y muestra su versión de esxDOS o NEXTOS.
  Los comandos y binarios no cambian: `BRZX`/`BRZX.BIN` para Classic y
  `BRZXN`/`BRZXN.BIN` para Next.

## Índice

1. [Si ya usas la 1.0](#1-si-ya-usas-la-10)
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

<a id="1-si-ya-usas-la-10"></a>
## 1. Si ya usas la 1.0

La aplicación de escritorio 1.1 no habla con un servidor Spectrum 1.0.
Copia a mano los dos ficheros nuevos del Spectrum, una vez, antes de
abrir el cliente nuevo. A partir de ahí, las actualizaciones siguientes
del servidor se pueden enviar desde la aplicación.

Sustituye los dos ficheros (`BRZX` y `BRZX.BIN`, o `BRZXN` y
`BRZXN.BIN`). El cargador y el servidor son dos ficheros distintos:
dejar el cargador viejo basta para que el cliente nuevo
rechace la conexión.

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

Next — copia a `/BIN` los dos ficheros del paquete `-Next.zip`:

```text
/BIN/BRZXN
/BIN/BRZXN.BIN
```

Después:

```basic
.brzxn
```

La primera instalación, el paso de la 1.0 a la 1.1 y cualquier versión
cuyas notas indiquen que ha cambiado el cargador requieren los dos
ficheros. Las demás actualizaciones del servidor normalmente solo
sustituyen el `.BIN`.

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

| ZX clásico | Spectrum Next |
|---|---|
| ![Classic recibiendo una cola con varios lotes](assets/screenshots/release-1.1.2/classic/server-transfer-in-progress.png) | ![Next recibiendo una cola con varios lotes](assets/screenshots/release-1.1.2/next/server-transfer-in-progress.png) |

*Ambos servidores mantienen un contador, total y ETA únicos durante todos los
lotes de manifiestos.*

![Transferencia Classic completada](assets/screenshots/release-1.1.2/classic/server-transfer-completed.png)

*Una operación Classic completada conserva su resumen combinado de ficheros,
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

<a id="9-actualizaciones"></a>
## 9. Actualizaciones

El cliente de escritorio puede actualizarse a sí mismo, actualizar el
servidor Spectrum conectado o actualizar ambos. Consulta
[Actualizaciones en la guía del cliente](client/READMEsp.md#3-actualizaciones)
para ver la interfaz y el comportamiento de recuperación.

Una actualización del servidor desde la aplicación solo sustituye el
`.BIN`. El Spectrum guarda aparte el fichero nuevo, lo arranca y
conserva una copia de seguridad por si no llega a iniciarse. Hace falta
copiar los dos ficheros a mano durante la instalación inicial, al pasar
de la 1.0 a la 1.1 y cuando las notas de la versión indiquen que ha
cambiado el cargador.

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
.brzxn [puerto] [directorio]
```

```basic
.brzx
.brzx 7000
.brzx /GAMES
.brzx 7000 /GAMES
.brzxn 6144 /DOWNLOADS
```

- Puerto por defecto: `6144`. Un número que no sea un puerto válido se
  ignora y se conserva el valor por defecto.
- La carpeta es una sola palabra, sin espacios, en la unidad actual.
  Las rutas con letra de unidad y dos puntos se rechazan.
- Una carpeta que ya existe, absoluta o relativa, se usa tal cual.
- Si no existe, BridgeZX crea solo ese último nombre. El padre tiene
  que estar ya.
- Sin carpeta, los ficheros van al directorio actual.
- Las carpetas de sistema, las temporales y el fichero vivo del
  servidor (`/BIN/BRZX.BIN` o `/BIN/BRZXN.BIN`) no se pueden usar como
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

El saludo actual del protocolo es `BRIDGEZX/2` con la capacidad `q3`.
Los mecanismos antiguos de la 1.0 (BRXQ v2, `dir1` y transferencias sin
manifiesto) ya no existen; por eso un cliente 1.1 y un servidor 1.0 se
rechazan.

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
