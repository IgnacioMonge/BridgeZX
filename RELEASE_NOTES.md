# BridgeZX 1.3.0 — Round Trip

**Round Trip** makes BridgeZX work both ways: a Classic ZX Spectrum or a
Spectrum Next can now send files and whole folders back to the computer, with
the same BridgeZX screen on the Spectrum and the same desktop window on the
computer.

## What's new

- **Send from the Spectrum.** `.brzx -send` on Classic and `.brzxn -send` on
  Next send a file, a folder with its subfolders, or the files that match a
  mask such as `"*.tap"`, up to 999 files at once. Both remember the last
  computer, so later sends only need the file or folder.
- **Next browser integration.** On NextZXOS 2.07 or later, open
  `BRZXMENU.DOT` once: the file browser gains **seNd to PC** for files and
  folders, and **Filter...** for a filename mask, with or without subfolders.
- **One window, both directions.** In the desktop client choose **Receive
  from Spectrum** and **Enable reception**. Files go to Downloads/BridgeZX or
  a remembered folder, **Open folder** shows them, and the window shows the
  Spectrum command that saves this computer's address.
- **Confirmed reception.** A CRC-16 check and a receipt from the computer
  tell confirmed, rejected and uncertain files apart. A file sent again
  replaces the computer's copy only after its CRC passes, so sending again is
  safe.
- **Faster.** Next sends at 2 Mbaud (115200 baud if the ESP refuses the
  switch) and reached about 96 KiB/s on real hardware. Classic sends with far
  fewer CPU cycles per block.
- **Shared UART driver.** Both Spectrum models use
  [UartZX](https://github.com/IgnacioMonge/UartZX). On Next, the next block
  is requested while the current one is written to the SD card, and a UART
  error fails only the affected file.
- **Long names on Classic.** With esxDOS 0.9.0 or later and long names
  enabled (`LFN=1`), Classic keeps long names in both directions.
- **Matched updates.** From 1.3.0 on, **Check Updates** installs the Spectrum
  loader and payload together over the network.
- **New Spectrum screens.** Classic shows the bridgezx wordmark and green
  progress bars while receiving; Next shows a Layer 2 transfer list with a
  speed chart.

This release also fixes many ESP, BREAK and desktop client problems. See the
[changelog](https://github.com/IgnacioMonge/BridgeZX/blob/main/CHANGELOG.md) for the full list.

## Send from the Spectrum in three steps

1. On the computer, open BridgeZX, choose **Receive from Spectrum** and press
   **Enable reception**. If the firewall asks, allow BridgeZX on your private
   network.
2. On the Spectrum, send to the address the window shows:
   `.brzx -send 192.168.1.10 "GAME.TAP"` on Classic or
   `.brzxn -send 192.168.1.10 "GAME.TAP"` on Next.
3. Later sends reuse that address, for example `.brzxn -send "**/*.tap"`.

## Updating to 1.3.0

Install the 1.3.0 desktop client first, then copy **both Spectrum files**,
the loader and the payload, to the SD card of each machine. This is needed
when upgrading from 1.2.x: an older Classic receiver rejects the larger
payload, and the Next payload needs the loader from the same build. Later
updates install both files over the network with **Check Updates**.

| Target | Files on the SD card |
|---|---|
| Classic | `/BIN/BRZX` and `/BIN/BRZX.BIN` |
| Spectrum Next | `/DOT/BRZXN` and `/DOT/BRZXN.BIN` |

If an older Next installation is in `/BIN`, install the pair in `/DOT`, then
remove `BRZXN`, `BRZXN.BIN`, `BRZXN.BAK` and `BRZXN.NEW` from `/BIN`. For the
browser actions, extract the Next ZIP at the SD root and open `BRZXMENU.DOT`
once; your other browser actions are kept.

## Downloads

| Target | File |
|---|---|
| Classic ZX server | `BridgeZX-1.3.0-ZX.zip` |
| Spectrum Next server | `BridgeZX-1.3.0-Next.zip` |
| Windows x64 | `BridgeZX-1.3.0-Windows-x64.zip` |
| Linux x86_64 | `BridgeZX-1.3.0-Linux-x86_64.tar.gz` |
| macOS Apple Silicon | `BridgeZX-1.3.0-macOS-arm64.zip` |
| macOS Intel | `BridgeZX-1.3.0-macOS-x86_64.zip` |

## Good to know

- Classic `-send` needs memory 32128-65280 free. If a BASIC program, `CLEAR`
  or the stack uses it, the Spectrum shows
  `-send needs RAM 32128-65280 free` and changes nothing.
- The per-file limit is 2 MiB. Use BridgeZX on a trusted local network.
- The desktop applications are unsigned. Debian, Ubuntu and Linux Mint may
  need `libxcb-cursor0`.
- The raw `.bin` files and `bridgezx-update.json` are used by the automatic
  updater; install from the ZIP packages above.

---

# BridgeZX 1.3.0 — Round Trip

**Round Trip** hace que BridgeZX funcione en los dos sentidos: un ZX Spectrum
Classic o un Spectrum Next ya puede enviar ficheros y carpetas enteras al
ordenador, con la misma pantalla de BridgeZX en el Spectrum y la misma
ventana de escritorio en el ordenador.

## Novedades

- **Envío desde el Spectrum.** `.brzx -send` en Classic y `.brzxn -send` en
  Next envían un fichero, una carpeta con sus subcarpetas o los ficheros que
  coinciden con una máscara como `"*.tap"`, hasta 999 ficheros de una vez.
  Ambos recuerdan el último ordenador, así que los envíos siguientes solo
  necesitan el fichero o la carpeta.
- **Integración con el navegador de Next.** En NextZXOS 2.07 o posterior,
  abre `BRZXMENU.DOT` una vez: el navegador gana **seNd to PC** para ficheros
  y carpetas, y **Filter...** para elegir una máscara, con o sin subcarpetas.
- **Una ventana para los dos sentidos.** En el cliente de escritorio elige
  **Receive from Spectrum** y **Enable reception**. Los ficheros van a
  Descargas/BridgeZX o a una carpeta recordada, **Open folder** los muestra y
  la ventana enseña la orden del Spectrum que guarda la dirección de este
  ordenador.
- **Recepción confirmada.** El CRC-16 y la confirmación del ordenador
  distinguen ficheros confirmados, rechazados e inciertos. Un fichero enviado
  de nuevo sustituye a la copia del ordenador solo si su CRC es correcto, así
  que repetir el envío es seguro.
- **Más rápido.** Next envía a 2 Mbaudios (a 115200 baudios si el ESP
  rechaza el cambio) y alcanzó unos 96 KiB/s en hardware real. Classic envía
  con muchos menos ciclos de CPU por bloque.
- **Driver UART compartido.** Los dos modelos usan
  [UartZX](https://github.com/IgnacioMonge/UartZX). En Next, el siguiente
  bloque se pide mientras se escribe el actual en la SD, y un error de UART
  solo hace fallar el fichero afectado.
- **Nombres largos en Classic.** Con esxDOS 0.9.0 o posterior y los nombres
  largos activados (`LFN=1`), Classic conserva los nombres largos en los dos
  sentidos.
- **Actualizaciones emparejadas.** A partir de 1.3.0, **Check Updates**
  instala juntos el cargador y el binario del Spectrum por la red.
- **Pantallas nuevas en el Spectrum.** Classic muestra el logotipo bridgezx y
  barras de progreso verdes al recibir; Next muestra una lista de
  transferencia en Layer 2 con gráfica de velocidad.

Esta versión también corrige muchos problemas del ESP, de BREAK y del cliente
de escritorio. La lista completa está en el [changelog](https://github.com/IgnacioMonge/BridgeZX/blob/main/CHANGELOG.md).

## Enviar desde el Spectrum en tres pasos

1. En el ordenador, abre BridgeZX, elige **Receive from Spectrum** y pulsa
   **Enable reception**. Si el cortafuegos pregunta, permite BridgeZX en tu
   red privada.
2. En el Spectrum, envía a la dirección que muestra la ventana:
   `.brzx -send 192.168.1.10 "GAME.TAP"` en Classic o
   `.brzxn -send 192.168.1.10 "GAME.TAP"` en Next.
3. Los envíos siguientes reutilizan esa dirección, por ejemplo
   `.brzxn -send "**/*.tap"`.

## Actualizar a 1.3.0

Instala primero el cliente de escritorio 1.3.0 y después copia **los dos
ficheros del Spectrum**, el cargador y el binario, a la SD de cada máquina.
Es necesario al actualizar desde 1.2.x: un receptor Classic antiguo rechaza el
binario por su tamaño, y el binario de Next necesita el cargador de la misma
versión. Las actualizaciones siguientes instalan los dos ficheros por la red
con **Check Updates**.

| Destino | Ficheros en la SD |
|---|---|
| Classic | `/BIN/BRZX` y `/BIN/BRZX.BIN` |
| Spectrum Next | `/DOT/BRZXN` y `/DOT/BRZXN.BIN` |

Si Next sigue instalado en `/BIN`, instala la pareja en `/DOT` y después
elimina de `/BIN` los antiguos `BRZXN`, `BRZXN.BIN`, `BRZXN.BAK` y
`BRZXN.NEW`. Para las acciones del navegador, extrae el ZIP de Next en la raíz
de la SD y abre `BRZXMENU.DOT` una vez; tus otras acciones se conservan.

## Descargas

| Destino | Fichero |
|---|---|
| Servidor ZX Classic | `BridgeZX-1.3.0-ZX.zip` |
| Servidor Spectrum Next | `BridgeZX-1.3.0-Next.zip` |
| Windows x64 | `BridgeZX-1.3.0-Windows-x64.zip` |
| Linux x86_64 | `BridgeZX-1.3.0-Linux-x86_64.tar.gz` |
| macOS Apple Silicon | `BridgeZX-1.3.0-macOS-arm64.zip` |
| macOS Intel | `BridgeZX-1.3.0-macOS-x86_64.zip` |

## Conviene saber

- El `-send` de Classic necesita libre la memoria 32128-65280. Si un programa
  BASIC, `CLEAR` o la pila la usan, el Spectrum muestra
  `-send needs RAM 32128-65280 free` y no cambia nada.
- El límite por fichero es de 2 MiB. Usa BridgeZX en una red local de
  confianza.
- Las aplicaciones de escritorio no están firmadas. Debian, Ubuntu y Linux
  Mint pueden necesitar `libxcb-cursor0`.
- Los ficheros `.bin` sueltos y `bridgezx-update.json` los usa el
  actualizador automático; instala desde los paquetes ZIP de arriba.
