<a id="top"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/readme/hero-light.svg">
    <img src="assets/readme/hero-light.svg" alt="BridgeZX 1.3 Round Trip: Dateiübertragung per WLAN zwischen einem Computer und einem ZX Spectrum, in beide Richtungen" width="100%">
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
  <a href="READMEsp.md">Español</a> ·
  <a href="READMEfr.md">Français</a> ·
  <b>Deutsch</b> ·
  <a href="READMEzh.md">简体中文</a> ·
  <a href="READMEja.md">日本語</a> ·
  <a href="READMEpl.md">Polski</a>
</p>

<p align="center">
  <a href="https://github.com/IgnacioMonge/BridgeZX/releases/latest"><b>Download</b></a> ·
  <a href="#quick-start">Schnellstart</a> ·
  <a href="#spectrum-commands">Spectrum-Befehle</a> ·
  <a href="client/README.md">Anleitung zum Desktop-Client (auf Englisch)</a> ·
  <a href="CHANGELOG.md">Änderungsprotokoll</a>
</p>

<br>

**BridgeZX** überträgt Dateien per WLAN zwischen einem Computer und der
SD-Karte eines ZX Spectrum – einem Classic mit divMMC oder ZX-Uno und
ESP-Modul oder einem Spectrum Next. Keine Kabel, kein Kartentausch: Stellen
Sie Dateien am Computer in die Warteschlange, und sie erscheinen auf dem
Spectrum – oder wählen Sie Dateien auf dem Spectrum aus, und sie landen auf
dem Computer. Auf dem Computer läuft eine Qt-Anwendung für Windows, macOS und
Linux, dazu eine Python-Kommandozeile; auf dem Spectrum ein kleiner
Dot-Befehl.

<a id="new-in-120--blazing-star"></a>
<a id="new-in-13--round-trip"></a>

## Neu in 1.3 — Round Trip

Die Brücke arbeitet jetzt in beide Richtungen. Der Spectrum kann Dateien und
ganze Ordner an den Computer zurücksenden – mit demselben Bildschirm,
denselben Prüfungen und demselben Desktop-Fenster.

<p align="center">
  <img src="assets/readme/round-trip.webp" alt="Der Qt-Desktop-Client sendet eine Warteschlange an einen Spectrum Next, danach sendet der Next mit .brzxn -send Dateien zurück" width="100%">
</p>
<p align="center"><sub>Echte Aufnahme in beide Richtungen, der Spectrum groß, der Sender jeweils links: Der Desktop-Client sendet an einen Spectrum Next (emuliert), danach sendet der Next mit <code>.brzxn -send</code> Dateien zurück.</sub></p>

- **Senden vom Spectrum.** `.brzx -send` auf dem Classic und `.brzxn -send`
  auf dem Next öffnen den BridgeZX-Bildschirm mit Dateitabelle und
  Fortschrittsbalken. Beide merken sich den zuletzt verwendeten Computer,
  sodass spätere Sendungen nur noch die Datei oder den Ordner benötigen.
- **Integration in den Next-Browser.** Öffnen Sie unter NextZXOS 2.07+
  einmalig `BRZXMENU.DOT`: Der Dateibrowser erhält **seNd to PC** für Dateien
  und Ordner sowie **Filter...** für Ordner (Dateinamensmaske, mit oder ohne
  Unterordner). Beim ersten Senden werden Computer und Port abgefragt
  (Standard: 6144).
- **Ganze Ordner.** Bis zu 999 Dateien pro Sendung, Unterordner inklusive; der
  Computer baut den Verzeichnisbaum nach. Leere, versteckte und Systemordner
  sowie Ordner, deren Name mit einem Punkt beginnt, werden übersprungen.
- **Bestätigter Empfang.** CRC-16 und eine Empfangsbestätigung des Computers
  unterscheiden bestätigte, abgelehnte und unsichere Ergebnisse. Eine erneut
  gesendete Datei ersetzt die Kopie auf dem Computer erst, wenn ihre
  CRC-Prüfung bestanden ist.
- **Ein Fenster, beide Richtungen.** Wählen Sie im Qt-Client
  **Receive from Spectrum** und **Enable reception**; die Dateien landen in
  Downloads/BridgeZX oder einem gespeicherten Ordner, und **Open folder**
  zeigt sie an.
- **Schneller.** Der Next sendet mit 2 MBaud, wenn das ESP dies akzeptiert, und
  fällt sonst auf 115200 Baud zurück. Der Classic sendet große Blöcke mit weit
  weniger CPU-Zyklen, und der Abgleich von Dateimasken ist auf beiden Rechnern
  schneller.
- **UART-Treiber.** Beide Spectrum-Modelle steuern das ESP jetzt über
  [UartZX](https://github.com/IgnacioMonge/UartZX), unseren gemeinsamen
  Z80-UART-Treiber für divMMC/ZX-Uno und Next. Der Next fordert den nächsten
  2-KiB-Block an, während er den aktuellen auf die SD-Karte schreibt, fängt die
  Antwort per UART-Interrupt ab und hält Rahmen- und Überlauffehler fest: Nur
  die betroffene Datei schlägt fehl, und ein beschädigter Datenstrom wird durch
  einen ESP-Reset wiederhergestellt. Ein Next, der an den Computer sendet,
  erreichte auf echter Hardware etwa 96 KiB/s.
- **Lange Namen auf dem Classic.** Mit esxDOS 0.9.0 oder neuer und
  aktivierten langen Namen (`LFN=1`) behält der Classic lange Namen in beide
  Richtungen und zeigt beim Start `LFN SUPPORTED`. Namen mit Latin-1-Akzenten
  werden als reines ASCII gesendet (`Ñandú.txt` wird zu `Nandu.txt`). Ältere
  esxDOS-Versionen behalten 8.3-Aliasnamen.
- **Abgestimmte Updates.** Qt und die CLI installieren Loader und
  Hauptprogramm gemeinsam über das Netzwerk, wenn der installierte Empfänger
  dies unterstützt.

Die vollständige Liste steht im [Änderungsprotokoll](CHANGELOG.md).

## Highlights

<table>
  <tr>
    <td width="33%" valign="top">
      <h3>⇄ Beide Richtungen</h3>
      Computer → Spectrum aus der Desktop-Warteschlange, Spectrum → Computer
      mit <code>-send</code> oder dem Next-Browser.
    </td>
    <td width="33%" valign="top">
      <h3>▦ Bis zu 999 Dateien</h3>
      Ein Vorgang, ein Zähler, ein Fortschrittsbalken – egal, wie viele
      Manifeste der Client im Hintergrund benötigt.
    </td>
    <td width="33%" valign="top">
      <h3>✓ Geprüft</h3>
      Jede Datei wird per CRC-16 geprüft. Eine fehlerhafte Datei wird gemeldet
      und entfernt; der Rest der Warteschlange läuft weiter.
    </td>
  </tr>
  <tr>
    <td width="33%" valign="top">
      <h3>Aa Echte Namen</h3>
      Der Next behält lange Namen. Der Classic schreibt 8.3-Aliasnamen oder,
      ab esxDOS 0.9.0, lange Namen.
    </td>
    <td width="33%" valign="top">
      <h3>» Schnell, wo es zählt</h3>
      UART mit 2 MBaud auf dem Next, automatische Kompression beim Senden an
      den Classic, Live-Geschwindigkeit und eine ETA für die gesamte
      Warteschlange.
    </td>
    <td width="33%" valign="top">
      <h3>↻ Selbstaktualisierend</h3>
      Der Desktop-Client aktualisiert sich selbst und den Spectrum-Server und
      behält den vorherigen Server als <code>.BAK</code>.
    </td>
  </tr>
</table>

## In Aktion

Alle folgenden Bildschirme sind echte Aufnahmen des Builds 1.3.0 im Emulator
ZEsarUX mit emuliertem ESP-Modul, gesteuert vom echten Desktop-Client.
Geschwindigkeiten in einem Emulator sind keine Hardware-Werte.

<p align="center">
  <img src="assets/readme/classic-round-trip.webp" alt="Der Qt-Desktop-Client sendet eine Warteschlange mit Ordnern an einen Classic ZX Spectrum, danach sendet der Classic sie mit .brzx -send zurück" width="100%">
</p>
<p align="center"><sub>Computer ↔ Classic, der Spectrum groß, der Sender jeweils links: Die Desktop-Warteschlange geht an den Classic, danach sendet <code>.brzx -send</code> den Ordnerbaum zurück.</sub></p>

<table>
  <tr>
    <td width="50%" align="center">
      <img src="assets/readme/classic-receive.webp" alt="Classic ZX Spectrum empfängt eine Warteschlange mit 13 Dateien in Ordnern" width="100%"><br>
      <sub><b>Classic</b> empfängt 13 Dateien in 7 Ordnern (8.3-Namen)</sub>
    </td>
    <td width="50%" align="center">
      <img src="assets/readme/next-receive.webp" alt="Spectrum Next empfängt eine Warteschlange mit langen Namen und einem Geschwindigkeitsdiagramm" width="100%"><br>
      <sub><b>Next</b> empfängt mit langen Namen und dem Live-Geschwindigkeitsdiagramm</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="assets/readme/next-send.webp" alt="Spectrum Next sendet acht TAP-Dateien an den Computer" width="100%"><br>
      <sub><b>Next → Computer</b>: <code>.brzxn -send</code> mit der Maske <code>*.TAP</code></sub>
    </td>
    <td width="50%" align="center">
      <img src="assets/readme/desktop-receive.png" alt="Qt-Desktop-Client nach dem Empfang von Dateien vom Spectrum" width="100%"><br>
      <sub><b>Desktop</b> im Modus <i>Receive from Spectrum</i></sub>
    </td>
  </tr>
</table>

<a id="2-what-you-need"></a>

## Was Sie brauchen

| | Voraussetzung |
|---|---|
| **Classic** | ZX Spectrum mit divMMC oder ZX-Uno und einem ESP-WLAN-Modul |
| **Next** | Spectrum Next; NextZXOS 2.07+ für die Browser-Aktionen |
| **Computer** | Desktop-Paket für Windows, macOS oder Linux oder Python 3.10+ zum Ausführen aus dem Quellcode |
| **Netzwerk** | Computer und Spectrum im selben vertrauenswürdigen Netzwerk; standardmäßig TCP-Port `6144` |

Installationsdetails für jede Desktop-Plattform finden Sie in der
[Anleitung zum Desktop-Client](client/README.md).

<a id="3-install"></a>
<a id="quick-start"></a>

## Schnellstart

**1 · Herunterladen.** Laden Sie die Pakete für Ihre Rechner aus dem
[neuesten Release](https://github.com/IgnacioMonge/BridgeZX/releases/latest)
herunter. Die Server für Classic und Next sind getrennte Pakete; mischen Sie
deren Dateien nicht.

| Was | Für | Datei |
|---|---|---|
| Classic-Server | ZX mit divMMC / ZX-Uno | `BridgeZX-<version>-ZX.zip` |
| Next-Server | Spectrum Next | `BridgeZX-<version>-Next.zip` |
| Desktop-Client | Windows, macOS, Linux | siehe [Client-Anleitung](client/README.md) |

**2 · Auf dem Spectrum installieren.**

<details open>
<summary><b>Classic</b> — beide Dateien nach <code>/BIN</code> kopieren</summary>

```text
/BIN/BRZX
/BIN/BRZX.BIN
```

Starten Sie den Empfänger in BASIC:

```basic
.brzx
```

</details>

<details open>
<summary><b>Spectrum Next</b> — das ZIP im Wurzelverzeichnis der SD-Karte entpacken</summary>

```text
/DOT/BRZXN
/DOT/BRZXN.BIN
/BRZXMENU.DOT
```

Öffnen Sie unter NextZXOS 2.07 oder neuer einmalig `BRZXMENU.DOT` im Browser,
um die Sendeaktionen hinzuzufügen. Starten Sie den Empfänger mit:

```basic
.brzxn
```

</details>

**3 · Übertragen.**

- **Computer → Spectrum:** Wählen Sie im Desktop-Client **Send to Spectrum**,
  geben Sie die auf dem Spectrum-Bildschirm angezeigte IP ein, fügen Sie
  Dateien oder Ordner hinzu und klicken Sie auf **Send queue**.
- **Spectrum → Computer:** Wählen Sie **Receive from Spectrum**, klicken Sie
  auf **Enable reception** und führen Sie dann auf dem Spectrum
  `.brzx -send 192.168.1.10 "GAME.TAP"` (Classic) oder
  `.brzxn -send 192.168.1.10 "GAME.TAP"` (Next) mit der Adresse Ihres
  Computers aus. Auf dem Next können Sie im Browser auch **seNd to PC**
  wählen.

Wenn Sie den Empfang zum ersten Mal aktivieren, fragt die
Windows-Defender-Firewall oder die macOS-Firewall möglicherweise, ob BridgeZX
eingehende Verbindungen annehmen darf. Erlauben Sie dies für Ihr privates
Netzwerk; andernfalls meldet der Spectrum, dass er keine Verbindung herstellen
kann.

<p align="center">
  <img src="assets/readme/next-ready.png" alt="Ruhebildschirm des Spectrum Next mit IP, Port, Ziel und SD-Belegung" width="55%">
</p>
<p align="center"><sub>Der Ruhebildschirm zeigt die IP und den Port, die Sie am Computer eingeben, den Zielordner und die Belegung der SD-Karte.</sub></p>

<a id="1-if-you-already-use-11x"></a>
<a id="1-updating-to-121"></a>

## Aktualisieren auf 1.3

Installieren Sie den Desktop-Client 1.3.0 und ersetzen Sie auf jedem Rechner
**beide Spectrum-Dateien** – Loader und Hauptprogramm –, auch beim Upgrade
von 1.2.x:

- **Classic:** `/BIN/BRZX` und `/BIN/BRZX.BIN` aus dem Classic-Paket.
- **Spectrum Next:** `/DOT/BRZXN` und `/DOT/BRZXN.BIN` aus dem Next-Paket.
  Liegt eine ältere Installation in `/BIN`, entfernen Sie dort `BRZXN`,
  `BRZXN.BIN`, `BRZXN.BAK` und `BRZXN.NEW`, nachdem Sie das Paar in `/DOT`
  installiert haben.

**Check Updates** in Qt installiert ein veröffentlichtes Paar über das
Netzwerk; die CLI macht dasselbe mit `bridgezx update --target classic IP` oder
`bridgezx update --target next IP`, wenn der passende Build auf dem Computer
liegt. Für eine Erstinstallation oder wenn ein älterer Classic-Empfänger das
größere Hauptprogramm ablehnt, kopieren Sie das Paar auf die SD-Karte. Die
Maskenauswahl des Next benötigt den Loader aus demselben Build, auch wenn die
BIN-Datei bereits aktuell ist.

## BridgeZX verwenden

<a id="4-use-the-desktop-client"></a>

### Der Desktop-Client

Installation, Warteschlange, Updates und Kommandozeile sind in der
[Anleitung zum Desktop-Client](client/README.md) beschrieben. Bei Sendungen
vom Computer zum Spectrum zeigt die Spalte **On Spectrum** den genauen
angepassten Pfad jeder Datei, bevor irgendetwas gesendet wird, und jede Zeile
meldet ihr eigenes Ergebnis. Zum Empfangen wählen Sie **Receive from Spectrum**
und **Enable reception**, bevor Sie vom Spectrum senden; dasselbe Fenster
listet empfangene Dateien und Ergebnisse auf.

<a id="5-names-and-folders"></a>

### Namen und Ordner

Ordner werden auf der SD-Karte so angelegt, wie sie in der Warteschlange
erscheinen, und vom Spectrum gesendete Ordner behalten auf dem Computer ihre
Unterordner.

- **Next** behält die lange ASCII-Schreibweise, nachdem nicht unterstützte
  Zeichen angepasst wurden, auch in tiefen Verzeichnisbäumen mit langen Namen.
- **Classic** kürzt jeden Pfadbestandteil auf einen deterministischen
  8.3-Alias, es sei denn, er erkennt esxDOS 0.9.0 oder neuer; dann verhält er
  sich wie Next. Ein Name mit mehr als 65 Zeichen erhält trotzdem seinen
  8.3-Alias, und eine Warteschlange mit einem Pfad über 126 Zeichen wird
  vollständig mit 8.3-Aliasen gesendet.

Zum Beispiel wird `Rainbow Islands.tap` auf dem Classic zu `RAINBOW_.TAP` und
bleibt auf dem Next `Rainbow Islands.tap`. Lehnt esxDOS einen Namen ab, meldet
der Empfänger den Fehler für diese Datei.

<a id="6-sending-many-files"></a>

### Viele Dateien senden

Eine Sendung vom Computer zum Spectrum mit mehr als 99 Dateien bleibt auf dem
Bildschirm ein einziger Vorgang. Der Client teilt die Arbeit im Hintergrund
auf; der Spectrum führt einen Zähler, eine Gesamtsumme und einen
Fortschrittsbalken. Zwischen den Teilen erscheint eventuell kurz
**Preparing next batch of files...** – das ist der Übergang, keine zweite
Übertragung.

<a id="7-speed-and-remaining-time"></a>

### Geschwindigkeit und Restzeit

`VEL` ist die aktuelle Geschwindigkeit. `ETA` ist die Restzeit für **alles,
was noch in der Warteschlange steht**, nicht nur für die aktuelle Datei. Auf
dem Classic komprimieren zueinander passende Server- und Desktop-Builds
geeignete Dateien während der Übertragung; die Datei auf der SD-Karte bleibt
unverändert, und Dateien, die sich nicht ausreichend komprimieren lassen,
werden unkomprimiert übertragen. Die Werte hängen vom UART, der ESP-Firmware,
dem WLAN und der SD-Karte ab: Sie sind eine Live-Messung, kein Versprechen.

<a id="8-when-a-file-fails"></a>

### Wenn eine Datei fehlschlägt

Jede Datei wird nach dem Schreiben geprüft. Eine fehlerhafte Datei wird mit
`FAIL` markiert und von der SD-Karte entfernt, der Rest der Warteschlange läuft
weiter, und die Abschlussübersicht zählt die Fehler. Wenn Sie am Computer
abbrechen oder das Netzwerk ausfällt, meldet der Client dies; eine halb
fertige Sendung meldet er nie als Erfolg.

- **Next:** BREAK bricht eine laufende Übertragung ab. BREAK im Leerlauf kehrt
  zum NextZXOS-Menü zurück und belässt das ESP auf 115200 Baud, sodass andere
  WLAN-Dot-Befehle sofort funktionieren.
- **Classic:** BREAK im Leerlauf stoppt den ESP-Server und kehrt zu BASIC
  zurück; Ihr Programm bleibt erhalten. Reicht ein großes Programm oder ein
  niedriges `CLEAR` in den RAM-Bereich 32128–65280, wird BREAK dort ignoriert;
  setzen Sie den Spectrum stattdessen zurück.

<a id="10-port-and-destination-folder"></a>
<a id="spectrum-commands"></a>

## Spectrum-Befehle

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

### Vom Spectrum senden

| Quelle nach `-send` | Auf den Computer kopierte Dateien |
| --- | --- |
| `"."` | Inhalt des aktuellen Verzeichnisses und seiner Unterverzeichnisse |
| `"*"` | Dateien des aktuellen Verzeichnisses, auch Namen ohne Erweiterung |
| `"*.tap"` | TAP-Dateien im aktuellen Verzeichnis |
| `"**/*.tap"` | TAP-Dateien hier und in Unterverzeichnissen, mit relativen Pfaden |
| `"GAMES/disk?.trd"` | Passende Dateien direkt in GAMES, auf dem PC unter GAMES |
| `"GAMES/**/README"` | Dateien namens README an beliebiger Stelle unter GAMES |

<details>
<summary><b>Alle Regeln für <code>-send</code></b></summary>

- Der Standardport ist 6144. Bei einer Übertragung steht ein expliziter Port
  (1–65535) zwischen HOST und der Quelle. In `-send pc 1942` ist das letzte
  Token der Dateiname. In `-send -to pc 1942` ist es der zu speichernde Port.
- `-send -to HOST [PORT]` speichert die Adresse des empfangenden Computers,
  ohne etwas zu übertragen. Classic verwendet `/BIN/BRZX.CFG`, Next
  `/DOT/BRZXN.CFG`. Next akzeptiert außerdem `.brzxn -send HOST`, das nur
  speichert. Ein explizites Ziel in einer Sendung aktualisiert die CFG auf dem
  Next ebenfalls, auf dem Classic nach erfolgreichem Abschluss.
- Bei gespeichertem Ziel setzen Sie einen einfachen Namen wie `"GAME.TAP"` oder
  `"GAMES"` in Anführungszeichen. Ein einzelnes `.` oder `..`, ein Pfad mit
  Schrägstrich oder ein Platzhaltermuster kann ohne Anführungszeichen stehen.
  Leerzeichen und Pfade mit Laufwerksangabe gehören in Anführungszeichen.
- ASCII-Buchstaben werden ohne Unterscheidung von Groß- und Kleinschreibung
  verglichen; `*` passt auf null oder mehr Zeichen und `?` auf genau ein
  Zeichen innerhalb eines Dateinamens. Muster gelten für die letzte
  Pfadkomponente; ein einzelnes `**/` unmittelbar davor schließt
  Unterverzeichnisse ein.
- Ein benanntes Verzeichnis wie `"GAMES"` kopiert den gesamten Baum unter
  `GAMES/`. Verwenden Sie eine Quelle pro Befehl. Eine leere Auswahl meldet
  `No files to send` und endet vor dem Verbindungsaufbau.
- Auf dem Classic läuft `-send` aus `BRZX.BIN` und kehrt nach einem
  Tastendruck zu BASIC zurück; Programm, Variablen und UDGs bleiben erhalten.
  Es leiht sich den Speicher 32128–65280; belegen ein Programm, `CLEAR` oder
  der Stack diesen Bereich, zeigt es `-send needs RAM 32128-65280 free` an und
  ändert nichts. Mit einer älteren `BRZX.BIN` zeigt es
  `Update BRZX.BIN for -send` an.

</details>

### Auf dem Spectrum empfangen

<details>
<summary><b>Port, Zielordner und Modi</b></summary>

- Der Zielordner ist ein einzelnes Wort auf dem aktuellen Laufwerk. Pfade mit
  Laufwerksbuchstabe und Doppelpunkt werden abgelehnt. Um nach einem Ordner
  mit nur einem Buchstaben eine BASIC-Anweisung anzuhängen, setzen Sie ein
  Leerzeichen vor den Doppelpunkt (`D :PRINT 1`).
- Ein vorhandener Ordner, absolut oder relativ, wird unverändert verwendet.
  Ein fehlender Ordner wird angelegt (nur der letzte Name; der übergeordnete
  Ordner muss existieren). Ohne Ordner landen die Dateien im aktuellen
  Verzeichnis.
- Kann BridgeZX das Ziel nicht auswählen oder lesen, zeigt es `DIR ERR` an und
  stoppt vor dem Empfang. Zum Beenden setzen Sie den Classic zurück oder
  drücken auf dem Next eine Taste.
- `-unsafe` erlaubt für diese Sitzung Übertragungen nach `/SYS` und `/TMP`;
  das Standard-Image schützt beide. Die laufende Serverdatei (`/BIN/BRZX.BIN`
  oder `/DOT/BRZXN.BIN`) wird immer über den Updater ersetzt.
- Auf dem Next verwendet der automatische Standardmodus 2 MBaud, wenn die
  UART/ESP-Verbindung dies bestätigt, und fällt andernfalls auf die sichere
  Rate zurück (auf dem Bildschirm erscheint `SAFE MODE`). `-fast` und `-safe`
  erzwingen den jeweiligen Modus.

</details>

Die Client-Option `--destination` legt eine gesamte Sendung unter einem
relativen Pfad ab; siehe [Kommandozeilen-Anleitung](client/README.md#4-command-line).

<a id="9-updates"></a>

## Updates und Sicherheit

Der Desktop-Client kann sich selbst, den verbundenen Spectrum-Server oder
beides aktualisieren ([Details](client/README.md#3-updates)). Qt aktualisiert
Loader und `.BIN` aus dem ZIP für den verbundenen Rechner oder installiert sie
neu; ältere Manifeste bieten nur ein Update des Hauptprogramms. Der Spectrum
behält die vorherige `.BIN` als `.BAK`.

> [!IMPORTANT]
> BRXQ v3 prüft das Update-Ziel und die Integrität der Nutzdaten,
> authentifiziert den Absender aber nicht. Betreiben Sie den Spectrum-Server
> nur in einem vertrauenswürdigen LAN.

<a id="12-limits"></a>

## Grenzen

- Höchstens 999 Dateien pro Sendung und 2 MiB pro Datei.
- Eine fehlgeschlagene Datei hält die nachfolgenden nicht auf; das Endergebnis
  listet jeden Fehler auf.
- Der Client unterscheidet zwischen einer Zeitüberschreitung, einer
  geschlossenen Verbindung, einem Socket-Fehler, einem Abbruch und einer
  Sendung, deren Ergebnis unbekannt wurde, nachdem bereits alle Bytes
  übertragen waren.

<a id="11-command-line"></a>
<a id="13-how-it-works"></a>

## So funktioniert es

```mermaid
flowchart LR
  subgraph PC["Computer"]
    direction TB
    GUI["Qt-Desktop-App"]
    CLI["bridgezx-CLI"]
    ENG["Gemeinsame Transfer-Engine"]
    GUI --> ENG
    CLI --> ENG
  end
  ENG <-->|"TCP · Port 6144"| ESP["ESP-WLAN-Modul<br/>(AT Firmware ab Werk)"]
  ESP <-->|"UART"| ZX["Spectrum-Server<br/>BRZX · BRZXN"]
  ZX <--> SD[("SD-Karte<br/>esxDOS · NextZXOS")]
```

- **Desktop-Client** — Das Qt-Fenster und die Python-Kommandozeile rufen
  dieselbe Engine auf (`client/bridgezx/transfer.py`); das Fenster ist nur ein
  Adapter.
- **Spectrum-Server** — ein Loader (`BRZX` / `BRZXN`), der ein Hauptprogramm
  nach `#8000` lädt (`BRZX.BIN` / `BRZXN.BIN`). Das Hauptprogramm enthält auch
  den `-send`-Sender. Classic und Next sind getrennte Builds mit eigenem
  UART-Treiber, eigenen Namensregeln und eigener Signatur.
- **ESP-Modul** — eine TCP-zu-UART-Brücke mit der AT-Firmware, die bereits
  darauf installiert ist. Von BridgeZX läuft darauf nichts.
- **esxDOS / NextZXOS** — lädt den Server und schreibt auf die SD-Karte.

Es gibt kein Konto und keine Cloud, und nach dem Schließen des Fensters läuft
auf dem Computer nichts weiter.

<details>
<summary><b>Eine Übertragung Schritt für Schritt</b></summary>

1. Der Client stellt die Warteschlange zusammen, prüft Größen und Namen und
   leitet für jeden Eintrag den Spectrum-Pfad ab.
2. Er öffnet eine TCP-Verbindung zu Port `6144` (oder Ihrem Port) und sendet
   ein Manifest mit bis zu 99 Dateien.
3. Der Spectrum legt Ordner an, nimmt jede Datei an, schreibt sie, prüft eine
   CRC-16/CCITT und antwortet mit `OK` oder `ER`.
4. Bleiben weitere Dateien übrig, sendet der Client das nächste Manifest über
   eine neue Verbindung. Der Spectrum behandelt alle Manifeste als einen
   Vorgang: Nummern, Summen und die Abschlussübersicht werden nicht
   zurückgesetzt.
5. Ein Abbruch durch den Client ist eindeutig zugeordnet: Der Spectrum stoppt
   genau diesen Vorgang, nicht das, was gerade zufällig am Socket anliegt.

Für ein gekoppeltes Update sendet der Client den Loader als gewöhnliche Datei
`BRZX.LDR` oder `BRZXN.LDR`, danach das Hauptprogramm. Der Spectrum prüft die
`.NEW`-Datei, behält die alte `.BIN` als `.BAK`, installiert die neue,
bestätigt und startet neu; der Client fragt den neu gestarteten Server ab, um
dessen Version zu bestätigen.

Das Rahmenformat geht auf [LAIN](https://github.com/nihirash/Lain) von Alex
Nihirash zurück. Warteschlange, Namen, Updates und die Aufteilung in
Classic/Next stammen von BridgeZX.

</details>

<a id="14-build-from-source"></a>

## Aus dem Quellcode bauen

Die Entwicklung findet in
[`BridgeZXadv`](https://github.com/IgnacioMonge/BridgeZXadv) statt;
öffentliche Pakete werden aus [`BridgeZX`](https://github.com/IgnacioMonge/BridgeZX)
veröffentlicht. Der Server benötigt GNU Make und `sjasmplus`:

```bash
git submodule update --init vendor/UartZX
make -C server brzx next-poc senders
python3 -m pip install z80==1.2.0
python3 -m unittest discover -s server/tests -v
```

Die Testsuite kombiniert Quellcodeprüfungen mit der Ausführung der gebauten
Binärdateien; fehlen die Binärdateien, werden diese Tests übersprungen,
veraltete schlagen mit `Stale server binaries` fehl. Sie emuliert weder
Hardware-Timing noch Interrupts oder SD-Karten – automatisierte Tests ersetzen
keinen Lauf auf einem echten Spectrum. Entwicklung, Tests und natives
Packaging des Clients sind in der [Client-Anleitung](client/README.md)
beschrieben.

| Pfad | Inhalt |
|---|---|
| `client/bridgezx/` | Transfer-Engine, Protokoll, Namen, CRC, Updates |
| `client/bridgezx/gui/` | Qt-Fenster |
| `server/` | Z80-Loader und -Hauptprogramm (standardmäßig Classic) |
| `server/build/next/` | Next-Build, erzeugt von `make -C server next-poc` |
| `client/tests/`, `server/tests/` | Unit-Tests und Quellcode-Wächter |

<a id="15-credits"></a>

## Danksagung

BridgeZX verwendet das LAIN-Übertragungsprotokoll von
[Alex Nihirash](https://github.com/nihirash/Lain). Die 64-Spalten-Schrift des
Next-Builds stammt aus Bow Commander von Shrek / MB Maniax.

<p align="center">
  <img src="assets/readme/divider.svg" alt="" width="114"><br><br>
  Copyright © 2025–2026 M. Ignacio Monge García · <a href="LICENSE">MIT-Lizenz</a><br>
  <a href="#top">Nach oben ↑</a>
</p>
