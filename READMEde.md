<a id="top"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/readme/hero-light.svg">
    <img src="assets/readme/hero-light.svg" alt="BridgeZX 1.4 Direct Link: WLAN-Dateiübertragung zwischen Computer und ZX Spectrum sowie direkt zwischen zwei Spectrums" width="100%">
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
SD-Karte eines ZX Spectrum – oder direkt zwischen zwei Spectrums ohne Computer –,
für Classic (divMMC oder ZX-Uno mit ESP-Modul) und Spectrum Next. Keine Kabel,
kein Kartentausch: Warteschlangen laufen zwischen PC und Spectrum oder direkt
von Spectrum zu Spectrum über BASIC oder den Next-Browser. Am Computer laufen
eine Qt-App (Windows, macOS, Linux) und eine Python-CLI; auf dem Spectrum ein
kleiner Dot-Befehl.

<a id="new-in-120--blazing-star"></a>
<a id="new-in-13--round-trip"></a>
<a id="new-in-14--direct-link"></a>

## Neu in 1.4 — Direct Link

**Direct Link** verbindet zwei Spectrums direkt per WLAN ganz ohne Computer.
Darüber hinaus hebt Version 1.4 das Größenlimit auf fast 4 GiB, ergänzt den
Wechsel zwischen zwei SD-Karten, bringt dem Classic ein Live-Diagramm in beiden
Richtungen, beschleunigt Start und Empfang auf dem Next und bündelt alle
Verbesserungen seit 1.3.0.

<p align="center">
  <img src="assets/readme/p2p.webp" alt="Direkte Direct-Link-Übertragung von einem Spectrum Next (.brzxn -send) zu einem ZX Spectrum Classic (.brzx) mit Anzeige [NX]" width="100%">
</p>
<p align="center"><sub>Echte Aufnahme von Direct Link (ZEsarUX-Emulator): Ein Spectrum Next sendet <code>GAMES/*.TAP</code> über <code>.brzxn -send</code> direkt an einen Classic, ganz ohne Computer.</sub></p>

### Wichtigste Neuerungen

- **Direkte Übertragung Spectrum ↔ Spectrum (ohne PC).** `.brzx -send` und
  `.brzxn -send` funktionieren zwischen Classic ↔ Next, Classic ↔ Classic und
  Next ↔ Next mit `1.4` auf beiden Seiten. Sie erkennen automatisch Computer
  (`[PC]`), Classic (`[ZX]`) oder Next (`[NX]`), zeigen das Kürzel vor der IP,
  passen lange Namen oder vorgangsweit eindeutige 8.3-Aliase an, unterstützen
  leere Dateien (`0` Bytes) zwischen zwei 1.4-Spectrums und brechen bei BREAK
  sofort ab.
- **Dateien und Warteschlangen bis 4 GiB.** Einzeldateien oder Warteschlangen
  bis 999 Dateien dürfen nun auf beiden Seiten bis zu fast 4 GiB
  (`4.294.967.295` Bytes) umfassen und heben das alte 2-MiB-Limit auf.
  Komprimierbare Dateien unter 2 GiB vom PC zum Classic werden unterwegs
  automatisch gepackt.
- **Zwei SD-Karten (`D`-Taste).** Auf einem Next KS3, KS1/KS2 mit zweiter
  Karte oder divMMC mit zwei Steckplätzen schaltet `D` im Leerlauf das
  Ziellaufwerk um (`C:>`/`D:>` oder `hd0`/`hd1`). Zielpfad, freie Kapazität
  und Belegungsbalken folgen automatisch; beim Beenden wird das Startlaufwerk
  wiederhergestellt.
- **Live-Geschwindigkeitsdiagramm auf dem Classic.** Ersetzt den alten
  Gesamtbalken durch ein gepunktetes Echtzeit-Diagramm beim Empfangen und
  Senden samt präziser UART-Messung, die auch der Desktop-Client übernimmt,
  mit 10 Zeilen pro Seite und `N`-Kopfzeile.

### Schneller und geschmeidiger auf dem Spectrum Next

- **Deutlich höheres Tempo, besonders bei älterer ESP-Firmware.** Direktes
  Schreiben in SD-Sektoren mit größeren Empfangspuffern erreichte auf einem
  echten KS2 mit ESP-AT 1.2.0.0 **122 KiB/s** (`2,0 MiB` in `16,8 s`). Beim
  Senden von einem KS2 oder KS3 mit älterer ESP-Firmware nutzt Next nun
  2 MBaud mit Hardware-Flusskontrolle (**93 KiB/s** bei 4 MiB; ältere Boards
  weichen sauber auf 230400 Baud aus).
- **Schnellerer Start und Feinschliff.** Der Next startet spürbar schneller,
  trägt nun das zweistufig helle `bridgezx`-Logo und die `N`-Spalte wie der
  Classic, skaliert sein Diagramm ohne flachen Start oder Prozentflimmern bis
  199 KB/s und spielt den Abschlusston nur noch am Ende der gesamten
  Warteschlange (Fehler tönen sofort).
- **Zuverlässigkeits-Fixes.** Dateien mit langen Folgen aus `FF`-Bytes (z. B.
  Flash- oder ROM-Images) bleiben beim Senden vom Next nicht mehr stecken; der
  2-MBaud-Empfang erholt sich sauber, ohne auf ~10 KiB/s abzurutschen;
  Antwort-Eigenheiten auf KS3 führen nicht mehr zu Handshake-Timeouts; und
  WLAN-Updates funktionieren unabhängig vom aktiven SD-Laufwerk.

### Schnellerer Classic, sichere Steuerung und Desktop-Fixes

- **Mehr Tempo in beiden Richtungen auf dem Classic.** Schnellere
  UART-Routinen, ausgerichtete SD-Schreibvorgänge, schnelleres CRC,
  Vorauslesen beim Senden und schlankeres Neuzeichnen verkürzen reale
  Übertragungen merklich.
- **Sicherere Bedienung und klarere Ergebnisse.** BREAK im Leerlauf fragt vor
  dem Beenden nach Bestätigung; fehlgeschlagene Dateien mehrteiliger
  Warteschlangen bleiben komplett in der Zusammenfassung; Abbrüche behalten den
  letzten Fortschritt beim Neuverbinden sichtbar; unbekannte `-Option`-Flags
  werden abgewiesen statt als Ordnernamen gedeutet; abgelehnte Updates räumen
  ihren Eintrag sauber auf; `.brzxn -fast` entfällt (Automatik nutzt 2 MBaud,
  wo möglich; `-safe` bleibt).
- **Desktop-Client-Fixes (einschließlich macOS).** Behebt den Absturz beim
  Start auf neueren macOS-Versionen (jetzt Qt 6.11.3 – betroffene
  1.2.0/1.3.0-Pakete müssen einmal von Hand ersetzt werden); prüft nach
  Updates länger während des Spectrum-Neustarts; blendet anfängliche
  Pufferspitzen ohne Kompression aus; und formatiert große Warteschlangen in `GB`.

Die vollständige Liste steht im [Änderungsprotokoll](CHANGELOG.md).

## Highlights

<table>
  <tr>
    <td width="33%" valign="top">
      <h3>⇄ PC ↔ ZX &amp; ZX ↔ ZX</h3>
      Computer ↔ Spectrum über Desktop oder CLI sowie direkt Spectrum ↔
      Spectrum ohne PC per <code>-send</code>.
    </td>
    <td width="33%" valign="top">
      <h3>▦ Bis zu 999 Dateien (&lt; 4 GiB)</h3>
      Ein Vorgang, ein Zähler, eine Prozentangabe – bis zu <code>4 GiB - 1 B</code>
      pro Datei oder Warteschlange.
    </td>
    <td width="33%" valign="top">
      <h3>✓ Geprüft</h3>
      Jede Datei wird per CRC-16 geprüft. Eine fehlerhafte Datei wird gemeldet
      und gelöscht; der Rest der Warteschlange läuft weiter.
    </td>
  </tr>
  <tr>
    <td width="33%" valign="top">
      <h3>Aa Echte Namen</h3>
      Next und esxDOS 0.9.0+ behalten lange Namen; der Classic nutzt vorgangsweit
      kollisionsfreie 8.3-Aliase.
    </td>
    <td width="33%" valign="top">
      <h3>» Überall schnell</h3>
      Direkte SD-Schreibvorgänge und 2 MBaud UART auf dem Next, automatische
      Kompression auf dem Classic sowie Live-Diagramme und Gesamt-ETA auf beiden.
    </td>
    <td width="33%" valign="top">
      <h3>↻ Selbstaktualisierend</h3>
      Der Desktop-Client aktualisiert sich selbst und den Spectrum-Server ab
      1.4 und behält die vorherige Version als <code>.BAK</code>.
    </td>
  </tr>
</table>

## In Aktion

Alle folgenden Bildschirme sind echte Aufnahmen des Builds 1.4.0 im Emulator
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

<p align="center">
  <img src="assets/readme/round-trip.webp" alt="Der Qt-Desktop-Client sendet eine Warteschlange an einen Spectrum Next, danach sendet der Next mit .brzxn -send Dateien zurück" width="100%">
</p>
<p align="center"><sub>Computer ↔ Next, der Spectrum groß, der Sender jeweils links: Der Desktop-Client sendet an einen Spectrum Next, danach sendet <code>.brzxn -send</code> die Dateien zurück.</sub></p>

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
- **Spectrum → Spectrum (`Direct Link`):** Starten Sie `.brzx` oder `.brzxn`
  auf dem empfangenden Spectrum und führen Sie auf dem Sender
  `.brzx -send <SPECTRUM-IP> "GAME.TAP"` oder
  `.brzxn -send <SPECTRUM-IP> "**/*.tap"` aus – ohne PC.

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

## Aktualisieren auf 1.4

> [!IMPORTANT]
> **Einmaliger manueller Wechsel von 1.3.0:** `1.4.0` nutzt ein neues
> komprimiertes Serverformat und lässt sich nicht direkt per WLAN von `1.3.0`
> aktualisieren. Installieren Sie den Desktop-Client `1.4.0` und kopieren Sie
> **beide Spectrum-Dateien** einmal manuell auf die SD-Karte. Ab `1.4.0`
> aktualisieren **Check Updates** und `bridgezx update` das Paar wieder
> gemeinsam per WLAN.

- **Classic:** `/BIN/BRZX` und `/BIN/BRZX.BIN` aus dem Classic-Paket `1.4.0`.
- **Spectrum Next:** `/DOT/BRZXN` und `/DOT/BRZXN.BIN` aus dem Next-Paket `1.4.0`.
  Liegt eine ältere Installation in `/BIN`, entfernen Sie dort `BRZXN`,
  `BRZXN.BIN`, `BRZXN.BAK` und `BRZXN.NEW`, nachdem Sie das Paar in `/DOT`
  installiert haben. Öffnen Sie unter NextZXOS 2.07+ nach dem Entpacken
  einmalig `BRZXMENU.DOT`.

Ab `1.4.0` installieren **Check Updates** in Qt sowie
`bridgezx update --target classic|next IP` zukünftige Paare über das Netzwerk.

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
auf; der Spectrum führt einen Zähler, eine Gesamtsumme und eine
Prozentangabe. Zwischen den Teilen erscheint eventuell kurz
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

Mit Classic 1.4 oder neuer verwendet der PC denselben Empfangszähler wie der Classic für `VEL`
und den Schlusswert `AVG`. Er zählt die komprimiert über UART eintreffenden
Nutzbytes; bei Kompression folgt eine Messung pro Block oder Gruppe,
unkomprimiert am Dateiende. Entpacken und SD-Schreibvorgänge zählen weiter in
`TIME` und `ETA`. Ältere Empfänger bleiben bei der Gesamtlaufzeit des PCs.

Auf dem Classic zeichnet das Diagramm unter diesen Werten jede halbe Sekunde
eine senkrechte Linie, so hoch wie die Übertragungsgeschwindigkeit (sowohl beim
Empfangen als auch beim Senden). Ist es voll,
läuft es weiter. Die gepunkteten Linien markieren null, die Hälfte und das Ende
der Skala, die sich nach der höchsten sichtbaren Geschwindigkeit richtet und
rechts angegeben ist. Der Prozentwert neben dem Dateizähler gilt für die gesamte
Warteschlange.

<a id="8-when-a-file-fails"></a>

### Wenn eine Datei fehlschlägt

Jede Datei wird nach dem Schreiben geprüft. Eine fehlerhafte Datei wird mit
`FAIL` markiert und von der SD-Karte entfernt, der Rest der Warteschlange läuft
weiter, und die Abschlussübersicht zählt die Fehler. Wenn Sie am Computer
abbrechen oder das Netzwerk ausfällt, meldet der Client dies; eine halb
fertige Sendung meldet er nie als Erfolg.

- **Zwei SD-Karten** (Next KS3, KS1/KS2 mit zweiter Karte oder divMMC mit zwei
  Steckplätzen): Drücke im Leerlauf D, um auf der anderen Karte zu empfangen.
  Ziel und Belegungsbalken wechseln mit. Der Balken zeigt das Laufwerk: `C:>`
  oder `D:>` auf dem Next, `hd0` oder `hd1` auf Classic. Server-Updates gehen
  immer auf die Karte, von der BridgeZX gestartet wurde, auf dem Next auf C:.
  Beim Beenden stellt BridgeZX das ursprüngliche Laufwerk wieder her.
- **Next:** BREAK bricht eine laufende Übertragung ab. Zweimal BREAK im Leerlauf kehrt
  zum NextZXOS-Menü zurück und belässt das ESP auf 115200 Baud, sodass andere
  WLAN-Dot-Befehle sofort funktionieren.
- **Classic:** Zweimal BREAK im Leerlauf stoppt den ESP-Server und kehrt zu BASIC
  zurück; Ihr Programm bleibt erhalten. Reicht ein großes Programm oder ein
  niedriges `CLEAR` in den RAM-Bereich 32128–65280, wird BREAK dort ignoriert;
  setzen Sie den Spectrum stattdessen zurück.

<a id="10-port-and-destination-folder"></a>
<a id="spectrum-commands"></a>

## Spectrum-Befehle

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
  Rate zurück (auf dem Bildschirm erscheint `SAFE MODE`). Wenn Dateien
  bei 2 MBaud weiterhin fehlschlagen, erzwingt `-safe` die sichere Rate; es
  betrifft nur den Empfang.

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
> BridgeZX prüft das Update-Ziel und die Integrität der Nutzdaten,
> authentifiziert den Absender aber nicht. Betreiben Sie den Spectrum-Server
> nur in einem vertrauenswürdigen LAN.

<a id="12-limits"></a>

## Grenzen

- Bis zu 999 Dateien und insgesamt weniger als 4 GiB (`4.294.967.295` Bytes)
  pro Sendung und pro Datei (erfordert 1.4 oder neuer auf beiden Seiten).
  Zwei Spectrums mit `1.4.0` übertragen im Direktmodus auch leere
  (`0`-Byte-)Dateien; die Desktop-Warteschlange lässt leere Dateien aus.
- Bei direkten Spectrum → Spectrum-Sendungen an einen `1.3.0`-Empfänger
  fordert der Sender ein Update (`Update receiver to 1.4.0+`). Unbekannte
  CLI-Schalter wie `-sned` werden abgelehnt statt als Ordnernamen angelegt.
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
  ESP <-.->|"Direct Link · TCP 6144<br/>Spectrum ↔ Spectrum"| PEER["Zweiter Spectrum<br/>ESP + BRZX / BRZXN"]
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
make -C server test
```

(`python3 -m unittest discover -s server/tests -v` bleibt für gezielte
Einzeltests kompatibel; `make -C server test` baut und startet die gesamte
Suite parallel über `server/run_tests.py`.)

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
