<a id="top"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/readme/hero-light.svg">
    <img src="assets/readme/hero-light.svg" alt="BridgeZX 1.3 Round Trip: przesyłanie plików przez Wi-Fi między komputerem a ZX Spectrum w obu kierunkach" width="100%">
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
  <a href="READMEde.md">Deutsch</a> ·
  <a href="READMEzh.md">简体中文</a> ·
  <a href="READMEja.md">日本語</a> ·
  <b>Polski</b>
</p>

<p align="center">
  <a href="https://github.com/IgnacioMonge/BridgeZX/releases/latest"><b>Pobierz</b></a> ·
  <a href="#quick-start">Szybki start</a> ·
  <a href="#spectrum-commands">Polecenia Spectrum</a> ·
  <a href="client/README.md">Przewodnik po kliencie (po angielsku)</a> ·
  <a href="CHANGELOG.md">Lista zmian</a>
</p>

<br>

**BridgeZX** przesyła pliki przez Wi-Fi między komputerem a kartą SD
ZX Spectrum — modelu Classic z divMMC lub ZX-Uno i modułem ESP albo
Spectrum Next. Bez kabli i bez przekładania karty: dodaj pliki do kolejki na
komputerze, a pojawią się na Spectrum, albo wybierz pliki na Spectrum, a trafią
na komputer. Po stronie komputera działa aplikacja Qt dla systemów Windows,
macOS i Linux oraz wiersz poleceń w Pythonie; po stronie Spectrum — niewielkie
polecenie kropkowe.

<a id="new-in-120--blazing-star"></a>
<a id="new-in-13--round-trip"></a>

## Co nowego w 1.3 — Round Trip

Most przenosi teraz dane w obu kierunkach. Spectrum może odsyłać na komputer
pliki i całe foldery — z tym samym ekranem, tymi samymi kontrolami i tym samym
oknem aplikacji na komputerze.

<p align="center">
  <img src="assets/readme/round-trip.webp" alt="Klient Qt wysyła kolejkę do Spectrum Next, a następnie Next odsyła pliki poleceniem .brzxn -send" width="100%">
</p>
<p align="center"><sub>Rzeczywisty zapis ekranu w obu kierunkach, ze Spectrum w powiększeniu i nadawcą po lewej: klient na komputerze wysyła pliki do Spectrum Next (emulowanego), a następnie Next odsyła pliki poleceniem <code>.brzxn -send</code>.</sub></p>

- **Wysyłanie ze Spectrum.** `.brzx -send` na Classic i `.brzxn -send` na
  Next otwierają ekran BridgeZX z tabelą plików i paskami postępu. Oba
  zapamiętują ostatni komputer, więc przy kolejnych wysyłkach wystarczy podać
  plik lub folder.
- **Integracja z przeglądarką Next.** W NextZXOS 2.07+ otwórz raz
  `BRZXMENU.DOT`: przeglądarka plików zyska akcję **seNd to PC** dla plików
  i folderów oraz **Filter...** dla folderów (maska nazw plików, z podfolderami
  lub bez). Przy pierwszym wysyłaniu pojawi się pytanie o komputer i port
  (domyślnie 6144).
- **Całe foldery.** Do 999 plików na jedno wysłanie, łącznie z podfolderami;
  komputer odtwarza drzewo folderów. Foldery puste, zaczynające się od kropki,
  ukryte i systemowe są pomijane.
- **Potwierdzony odbiór.** CRC-16 i potwierdzenie od komputera pozwalają
  odróżnić wyniki potwierdzone, odrzucone i niepewne. Ponownie wysłany plik
  zastępuje kopię na komputerze dopiero wtedy, gdy przejdzie kontrolę CRC.
- **Jedno okno, oba kierunki.** W kliencie Qt wybierz
  **Receive from Spectrum** i **Enable reception**; pliki trafiają do
  Downloads/BridgeZX lub zapamiętanego folderu, a **Open folder** je pokazuje.
- **Szybciej.** Next wysyła z prędkością 2 Mbaud, jeśli ESP ją akceptuje,
  a w przeciwnym razie wraca do 115200 bodów. Classic wysyła duże bloki przy
  znacznie mniejszej liczbie cykli procesora, a dopasowywanie masek plików jest
  szybsze na obu maszynach.
- **Sterownik UART.** Oba modele Spectrum sterują teraz modułem ESP przez
  [UartZX](https://github.com/IgnacioMonge/UartZX), nasz wspólny sterownik
  UART w Z80 dla divMMC/ZX-Uno i Next. Next prosi o kolejny blok 2 KiB,
  zapisując bieżący na kartę SD, odbiera odpowiedź przez przerwanie UART
  i zapamiętuje błędy ramki i przepełnienia: zawodzi tylko dany plik,
  a uszkodzony strumień jest odzyskiwany przez reset ESP. Next wysyłający
  do komputera osiągnął na prawdziwym sprzęcie około 96 KiB/s.
- **Długie nazwy na Classic.** Z esxDOS 0.9.0 lub nowszym i włączonymi
  długimi nazwami (`LFN=1`) Classic zachowuje długie nazwy w obu kierunkach
  i pokazuje przy starcie `LFN SUPPORTED`. Nazwy z akcentowanymi literami
  Latin-1 są wysyłane jako czyste ASCII (`Ñandú.txt` staje się `Nandu.txt`).
  Starsze wersje esxDOS zachowują aliasy 8.3.
- **Dopasowane aktualizacje.** Qt i CLI instalują loader i payload razem przez
  sieć, jeśli zainstalowany odbiornik to akceptuje.

Pełną listę zawiera [lista zmian](CHANGELOG.md).

## Najważniejsze cechy

<table>
  <tr>
    <td width="33%" valign="top">
      <h3>⇄ Oba kierunki</h3>
      Komputer → Spectrum z kolejki na komputerze, Spectrum → komputer
      poleceniem <code>-send</code> lub z przeglądarki Next.
    </td>
    <td width="33%" valign="top">
      <h3>▦ Do 999 plików</h3>
      Jedna operacja, jeden licznik, jeden pasek postępu — bez względu na to,
      ilu manifestów klient potrzebuje w tle.
    </td>
    <td width="33%" valign="top">
      <h3>✓ Weryfikacja</h3>
      Każdy plik jest sprawdzany sumą CRC-16. Uszkodzony plik zostaje zgłoszony
      i usunięty; reszta kolejki jest przesyłana dalej.
    </td>
  </tr>
  <tr>
    <td width="33%" valign="top">
      <h3>Aa Prawdziwe nazwy</h3>
      Next zachowuje długie nazwy. Classic zapisuje aliasy 8.3 albo długie nazwy
      z esxDOS 0.9.0 i nowszym.
    </td>
    <td width="33%" valign="top">
      <h3>» Szybko tam, gdzie to ważne</h3>
      UART 2 Mbaud na Next, automatyczna kompresja przy wysyłaniu na Classic,
      bieżąca prędkość i ETA dla całej kolejki.
    </td>
    <td width="33%" valign="top">
      <h3>↻ Samoaktualizacja</h3>
      Klient aktualizuje siebie i serwer na Spectrum, zachowując poprzednią
      wersję serwera jako <code>.BAK</code>.
    </td>
  </tr>
</table>

## Zobacz w działaniu

Każdy poniższy ekran to rzeczywisty zapis wersji 1.3.0 uruchomionej
w emulatorze ZEsarUX z emulowanym modułem ESP i sterowanej prawdziwym klientem
na komputerze. Prędkości w emulatorze nie są wynikami ze sprzętu.

<p align="center">
  <img src="assets/readme/classic-round-trip.webp" alt="Klient Qt wysyła kolejkę folderów do ZX Spectrum Classic, a potem Classic odsyła je poleceniem .brzx -send" width="100%">
</p>
<p align="center"><sub>Komputer ↔ Classic, Spectrum w powiększeniu, nadawca po lewej: kolejka z komputera trafia do Classic, a potem <code>.brzx -send</code> odsyła całe drzewo folderów.</sub></p>

<table>
  <tr>
    <td width="50%" align="center">
      <img src="assets/readme/classic-receive.webp" alt="ZX Spectrum Classic odbiera kolejkę 13 plików w folderach" width="100%"><br>
      <sub><b>Classic</b> odbiera 13 plików w 7 folderach (nazwy 8.3)</sub>
    </td>
    <td width="50%" align="center">
      <img src="assets/readme/next-receive.webp" alt="Spectrum Next odbiera kolejkę z długimi nazwami i wykresem prędkości" width="100%"><br>
      <sub><b>Next</b> odbiera pliki z długimi nazwami, z wykresem prędkości na żywo</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="assets/readme/next-send.webp" alt="Spectrum Next wysyła osiem plików TAP na komputer" width="100%"><br>
      <sub><b>Next → komputer</b>: <code>.brzxn -send</code> z maską <code>*.TAP</code></sub>
    </td>
    <td width="50%" align="center">
      <img src="assets/readme/desktop-receive.png" alt="Klient Qt po odebraniu plików ze Spectrum" width="100%"><br>
      <sub><b>Klient</b> w trybie <i>Receive from Spectrum</i></sub>
    </td>
  </tr>
</table>

<a id="2-what-you-need"></a>

## Czego potrzebujesz

| | Wymagania |
|---|---|
| **Classic** | ZX Spectrum z divMMC lub ZX-Uno i modułem Wi-Fi ESP |
| **Next** | Spectrum Next; NextZXOS 2.07+ dla akcji w przeglądarce |
| **Komputer** | Pakiet dla Windows, macOS lub Linuksa albo Python 3.10+ do uruchomienia ze źródeł |
| **Sieć** | Komputer i Spectrum w tej samej zaufanej sieci; domyślnie port TCP `6144` |

Szczegóły instalacji na poszczególnych platformach znajdziesz w
[przewodniku po kliencie](client/README.md).

<a id="3-install"></a>
<a id="quick-start"></a>

## Szybki start

**1 · Pobierz** pakiety dla swoich maszyn z
[najnowszego wydania](https://github.com/IgnacioMonge/BridgeZX/releases/latest).
Serwery Classic i Next to osobne pakiety; nie mieszaj ich plików.

| Co | Dla | Plik |
|---|---|---|
| Serwer Classic | ZX z divMMC / ZX-Uno | `BridgeZX-<version>-ZX.zip` |
| Serwer Next | Spectrum Next | `BridgeZX-<version>-Next.zip` |
| Klient na komputer | Windows, macOS, Linux | zob. [przewodnik po kliencie](client/README.md) |

**2 · Zainstaluj na Spectrum.**

<details open>
<summary><b>Classic</b> — skopiuj oba pliki do <code>/BIN</code></summary>

```text
/BIN/BRZX
/BIN/BRZX.BIN
```

Uruchom odbiornik z BASIC-a:

```basic
.brzx
```

</details>

<details open>
<summary><b>Spectrum Next</b> — rozpakuj ZIP w katalogu głównym karty SD</summary>

```text
/DOT/BRZXN
/DOT/BRZXN.BIN
/BRZXMENU.DOT
```

W NextZXOS 2.07 lub nowszym otwórz raz `BRZXMENU.DOT` z przeglądarki, aby
dodać akcje wysyłania. Uruchom odbiornik poleceniem:

```basic
.brzxn
```

</details>

**3 · Przesyłaj.**

- **Komputer → Spectrum:** w kliencie wybierz **Send to Spectrum**, wpisz
  adres IP widoczny na ekranie Spectrum, dodaj pliki lub foldery i naciśnij
  **Send queue**.
- **Spectrum → komputer:** wybierz **Receive from Spectrum** i naciśnij
  **Enable reception**, a następnie na Spectrum uruchom
  `.brzx -send 192.168.1.10 "GAME.TAP"` (Classic) lub
  `.brzxn -send 192.168.1.10 "GAME.TAP"` (Next), podając adres swojego
  komputera. Na Next możesz też wybrać **seNd to PC** w przeglądarce.

Przy pierwszym włączeniu odbioru Zapora Windows Defender lub zapora macOS może
zapytać, czy BridgeZX może przyjmować połączenia przychodzące. Zezwól na to
w swojej sieci prywatnej; w przeciwnym razie Spectrum zgłosi, że nie może się
połączyć.

<p align="center">
  <img src="assets/readme/next-ready.png" alt="Ekran oczekiwania Spectrum Next z adresem IP, portem, folderem docelowym i zajętością karty SD" width="55%">
</p>
<p align="center"><sub>Ekran oczekiwania pokazuje adres IP i port do wpisania na komputerze, folder docelowy oraz zajętość karty SD.</sub></p>

<a id="1-if-you-already-use-11x"></a>
<a id="1-updating-to-121"></a>

## Aktualizacja do 1.3

Zainstaluj klienta 1.3.0 i wymień **oba pliki na Spectrum** — loader
i payload — na każdej maszynie, także przy aktualizacji z 1.2.x:

- **Classic:** `/BIN/BRZX` i `/BIN/BRZX.BIN` z pakietu Classic.
- **Spectrum Next:** `/DOT/BRZXN` i `/DOT/BRZXN.BIN` z pakietu Next.
  Jeśli starsza instalacja znajduje się w `/BIN`, po zainstalowaniu pary
  w `/DOT` usuń z niej `BRZXN`, `BRZXN.BIN`, `BRZXN.BAK` i `BRZXN.NEW`.

**Check Updates** w Qt instaluje opublikowaną parę przez sieć; CLI robi to samo
poleceniem `bridgezx update --target classic IP` lub
`bridgezx update --target next IP`, gdy pasująca kompilacja jest na
komputerze. Przy pierwszej instalacji albo gdy starszy odbiornik Classic
odrzuca większy payload, skopiuj parę na kartę SD. Selektor masek na Next
wymaga loadera z tej samej kompilacji, nawet jeśli plik BIN jest już aktualny.

## Korzystanie z BridgeZX

<a id="4-use-the-desktop-client"></a>

### Klient na komputerze

Instalację, kolejkę, aktualizacje i wiersz poleceń opisuje
[przewodnik po kliencie](client/README.md). Przy wysyłaniu z komputera na
Spectrum kolumna **On Spectrum** pokazuje dokładną, dostosowaną ścieżkę każdego
pliku, zanim cokolwiek zostanie wysłane, a każdy wiersz zgłasza własny wynik.
Aby odbierać, wybierz **Receive from Spectrum** i **Enable reception**, zanim
zaczniesz wysyłać ze Spectrum; to samo okno wyświetla odebrane pliki i wyniki.

<a id="5-names-and-folders"></a>

### Nazwy i foldery

Foldery są tworzone na karcie SD tak, jak występują w kolejce, a foldery
wysłane ze Spectrum zachowują na komputerze swoje podfoldery.

- **Next** zachowuje długą pisownię ASCII po dostosowaniu nieobsługiwanych
  znaków, także w głębokich drzewach z długimi nazwami.
- **Classic** skraca każdy element ścieżki do deterministycznego aliasu 8.3,
  chyba że wykryje esxDOS 0.9.0 lub nowszy; wtedy zachowuje się jak Next.
  Nazwa dłuższa niż 65 znaków nadal dostaje alias 8.3, a kolejka ze ścieżką
  dłuższą niż 126 znaków jest wysyłana w całości z aliasami 8.3.

Na przykład `Rainbow Islands.tap` na Classic staje się `RAINBOW_.TAP`, a na
Next pozostaje `Rainbow Islands.tap`. Jeśli esxDOS odrzuci nazwę, odbiornik
zgłasza błąd tego pliku.

<a id="6-sending-many-files"></a>

### Wysyłanie wielu plików

Wysłanie z komputera na Spectrum ponad 99 plików nadal jest na ekranie jedną
operacją. Klient dzieli pracę w tle; Spectrum utrzymuje jeden licznik, jedną
sumę i jeden pasek postępu. Między częściami może na chwilę pojawić się
**Preparing next batch of files...** — to łączenie części, a nie drugi
transfer.

<a id="7-speed-and-remaining-time"></a>

### Prędkość i pozostały czas

`VEL` to bieżąca prędkość. `ETA` to czas pozostały dla **wszystkiego, co jest
jeszcze w kolejce**, a nie tylko dla bieżącego pliku. Na Classic zgodne wersje
serwera i klienta kompresują odpowiednie pliki podczas transferu; plik na
karcie SD pozostaje niezmieniony, a pliki, które nie kompresują się
wystarczająco, są przesyłane w oryginalnej postaci. Wartości zależą od UART,
firmware'u ESP, Wi-Fi i karty SD: to odczyt na żywo, a nie obietnica.

<a id="8-when-a-file-fails"></a>

### Gdy przesyłanie pliku się nie powiedzie

Każdy plik jest sprawdzany po zapisaniu. Uszkodzony plik zostaje oznaczony
jako `FAIL` i usunięty z karty SD, reszta kolejki jest przesyłana dalej,
a końcowe podsumowanie liczy błędy. Jeśli anulujesz z komputera lub sieć
zostanie przerwana, klient to zgłosi; nigdy nie przedstawia przerwanego
wysyłania jako sukcesu.

- **Next:** BREAK anuluje aktywny transfer. BREAK w stanie bezczynności wraca
  do menu NextZXOS i pozostawia ESP na 115200 bodach, więc inne polecenia
  kropkowe Wi-Fi działają od razu.
- **Classic:** BREAK w stanie bezczynności zatrzymuje serwer ESP i wraca do
  BASIC-a z nienaruszonym programem. Jeśli duży program lub niski `CLEAR`
  sięga RAM 32128–65280, BREAK jest wtedy ignorowany; zresetuj Spectrum.

<a id="10-port-and-destination-folder"></a>
<a id="spectrum-commands"></a>

## Polecenia Spectrum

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

### Wysyłanie ze Spectrum

| Źródło po `-send` | Pliki kopiowane na komputer |
| --- | --- |
| `"."` | Zawartość bieżącego katalogu i jego podkatalogów |
| `"*"` | Pliki z bieżącego katalogu, także o nazwach bez rozszerzenia |
| `"*.tap"` | Pliki TAP w bieżącym katalogu |
| `"**/*.tap"` | Pliki TAP tutaj i w podkatalogach, ze ścieżkami względnymi |
| `"GAMES/disk?.trd"` | Pasujące pliki bezpośrednio w GAMES, zapisywane w GAMES na komputerze |
| `"GAMES/**/README"` | Pliki o nazwie README w dowolnym miejscu pod GAMES |

<details>
<summary><b>Wszystkie zasady dla <code>-send</code></b></summary>

- Domyślny port to 6144. Przy transferze jawnie podany port (1–65535) wpisuje
  się między HOST a źródłem. W `-send pc 1942` ostatni element to nazwa pliku.
  W `-send -to pc 1942` jest to port do zapisania.
- `-send -to HOST [PORT]` zapisuje adres nasłuchującego komputera bez
  transferu. Classic używa `/BIN/BRZX.CFG`, Next używa `/DOT/BRZXN.CFG`. Next
  przyjmuje też wariant służący tylko do zapisu: `.brzxn -send HOST`. Jawnie
  podany cel przy wysyłaniu nadal aktualizuje CFG na Next, a na Classic — po
  udanym transferze.
- Przy zapisanym celu ujmij w cudzysłów zwykłą nazwę, taką jak `"GAME.TAP"`
  lub `"GAMES"`. Pojedyncze `.`, `..`, ścieżkę z ukośnikiem lub wzorzec
  z symbolami wieloznacznymi można podać bez cudzysłowu. Spacje i ścieżki
  z oznaczeniem napędu ujmij w cudzysłów.
- Litery ASCII są dopasowywane bez względu na wielkość, `*` dopasowuje zero
  lub więcej znaków, a `?` — jeden znak w obrębie nazwy pliku. Wzorce dotyczą
  ostatniego elementu ścieżki; pojedyncze `**/` tuż przed nim obejmuje
  podkatalogi.
- Nazwany katalog, taki jak `"GAMES"`, kopiuje całe drzewo pod `GAMES/`.
  Używaj jednego źródła na polecenie. Pusty wybór zgłasza `No files to send`
  i kończy działanie przed nawiązaniem połączenia.
- `-send` na Classic działa z `BRZX.BIN` i po naciśnięciu klawisza wraca do
  BASIC-a z nienaruszonym programem, zmiennymi i UDG. Pożycza pamięć
  32128–65280; jeśli używa jej program, `CLEAR` lub stos, wyświetla
  `-send needs RAM 32128-65280 free` i niczego nie zmienia. Ze starszym
  `BRZX.BIN` wyświetla `Update BRZX.BIN for -send`.

</details>

### Odbieranie na Spectrum

<details>
<summary><b>Port, folder docelowy i tryby</b></summary>

- Folder docelowy to pojedyncze słowo na bieżącym napędzie. Ścieżki z literą
  napędu i dwukropkiem są odrzucane. Aby po jednoliterowym folderze dopisać
  instrukcję BASIC-a, postaw spację przed dwukropkiem (`D :PRINT 1`).
- Istniejący folder, bezwzględny lub względny, jest używany bez zmian.
  Brakujący folder zostaje utworzony (tylko ostatni człon; folder nadrzędny
  musi istnieć). Bez folderu pliki trafiają do bieżącego katalogu.
- Jeśli BridgeZX nie może wybrać ani odczytać folderu docelowego, wyświetla
  `DIR ERR` i zatrzymuje się przed odbiorem. Aby wyjść, zresetuj Classic lub
  naciśnij klawisz na Next.
- `-unsafe` zezwala w tej sesji na transfery do `/SYS` i `/TMP`; standardowy
  obraz chroni oba katalogi. Aktywny plik serwera (`/BIN/BRZX.BIN` lub
  `/DOT/BRZXN.BIN`) zawsze przechodzi przez aktualizator.
- Na Next domyślny tryb automatyczny używa 2 Mbaud, gdy łącze UART/ESP to
  potwierdzi, a w przeciwnym razie przechodzi na bezpieczną prędkość (na
  ekranie pojawia się `SAFE MODE`). `-fast` i `-safe` wymuszają jeden
  z trybów.

</details>

Opcja `--destination` klienta umieszcza całe wysyłanie pod ścieżką względną;
zob. [przewodnik po wierszu poleceń](client/README.md#4-command-line).

<a id="9-updates"></a>

## Aktualizacje i bezpieczeństwo

Klient może aktualizować siebie, podłączony serwer Spectrum lub oba
([szczegóły](client/README.md#3-updates)). Qt aktualizuje lub ponownie
instaluje loader i `.BIN` z archiwum ZIP przeznaczonego dla podłączonej
maszyny; starsze manifesty zapewniają aktualizację samego payloadu. Spectrum
zachowuje poprzedni `.BIN` jako `.BAK`.

> [!IMPORTANT]
> BRXQ v3 sprawdza cel aktualizacji i integralność payloadu, ale nie
> uwierzytelnia nadawcy. Uruchamiaj serwer Spectrum wyłącznie w zaufanej
> sieci LAN.

<a id="12-limits"></a>

## Ograniczenia

- Maksymalnie 999 plików na jedno wysłanie i 2 MiB na plik.
- Błąd jednego pliku nie zatrzymuje kolejnych plików; końcowy wynik wymienia
  każdy błąd.
- Klient rozróżnia przekroczenie czasu, zamknięte połączenie, błąd gniazda,
  anulowanie oraz wysyłanie, którego wynik stał się nieznany, gdy wszystkie
  bajty zostały już wysłane.

<a id="11-command-line"></a>
<a id="13-how-it-works"></a>

## Jak to działa

```mermaid
flowchart LR
  subgraph PC["Komputer"]
    direction TB
    GUI["Aplikacja desktopowa Qt"]
    CLI["bridgezx CLI"]
    ENG["Wspólny silnik transferu"]
    GUI --> ENG
    CLI --> ENG
  end
  ENG <-->|"TCP · port 6144"| ESP["Moduł ESP Wi-Fi<br/>(standardowy firmware AT)"]
  ESP <-->|"UART"| ZX["Serwer Spectrum<br/>BRZX · BRZXN"]
  ZX <--> SD[("Karta SD<br/>esxDOS · NextZXOS")]
```

- **Klient na komputerze** — okno Qt i wiersz poleceń w Pythonie wywołują ten
  sam silnik (`client/bridgezx/transfer.py`); okno jest tylko adapterem.
- **Serwer Spectrum** — loader (`BRZX` / `BRZXN`), który ładuje payload pod
  adres `#8000` (`BRZX.BIN` / `BRZXN.BIN`). Payload zawiera także nadajnik
  `-send`. Classic i Next to osobne kompilacje z własnym sterownikiem UART,
  regułami nazw i sygnaturą.
- **Moduł ESP** — most TCP–UART korzystający z firmware'u AT, który już ma
  zainstalowany. Nie działa na nim nic z BridgeZX.
- **esxDOS / NextZXOS** — ładuje serwer i zapisuje kartę SD.

Nie ma konta ani chmury, a po zamknięciu okna nic nie pozostaje uruchomione na
komputerze.

<details>
<summary><b>Transfer krok po kroku</b></summary>

1. Klient buduje kolejkę, sprawdza rozmiary i nazwy oraz wyznacza ścieżkę na
   Spectrum dla każdej pozycji.
2. Otwiera jedno połączenie TCP z portem `6144` (lub Twoim portem) i wysyła
   manifest obejmujący do 99 plików.
3. Spectrum tworzy foldery, przyjmuje każdy plik, zapisuje go, sprawdza
   CRC-16/CCITT i odpowiada `OK` lub `ER`.
4. Jeśli zostały jeszcze pliki, klient wysyła następny manifest w nowym
   połączeniu. Spectrum traktuje wszystkie manifesty jako jedną operację:
   numeracja, sumy i końcowe podsumowanie nie są zerowane.
5. Anulowanie z klienta jest skorelowane: Spectrum zatrzymuje tę samą
   operację, a nie cokolwiek akurat znajduje się w gnieździe.

Przy aktualizacji pary klient wysyła loader jako zwykły plik `BRZX.LDR` lub
`BRZXN.LDR`, a potem payload. Spectrum weryfikuje plik `.NEW`, zachowuje stary
`.BIN` jako `.BAK`, instaluje nowy, potwierdza i uruchamia się ponownie; klient
odpytuje ponownie uruchomiony serwer, aby potwierdzić jego wersję.

Ramkowanie wywodzi się z [LAIN](https://github.com/nihirash/Lain) autorstwa
Alexa Nihirasha. Kolejka, nazwy, aktualizacje i podział na Classic/Next są
dziełem BridgeZX.

</details>

<a id="14-build-from-source"></a>

## Kompilacja ze źródeł

Rozwój odbywa się w
[`BridgeZXadv`](https://github.com/IgnacioMonge/BridgeZXadv); publiczne pakiety
są publikowane z [`BridgeZX`](https://github.com/IgnacioMonge/BridgeZX).
Serwer wymaga GNU Make i `sjasmplus`:

```bash
git submodule update --init vendor/UartZX
make -C server brzx next-poc senders
python3 -m pip install z80==1.2.0
python3 -m unittest discover -s server/tests -v
```

Zestaw testów łączy kontrole kodu źródłowego z uruchamianiem zbudowanych
binariów; przy braku payloadów te testy są pomijane, a nieaktualne kończą się
błędem `Stale server binaries`. Zestaw nie emuluje taktowania sprzętu,
przerwań ani kart SD — testy automatyczne nie zastąpią uruchomienia na
prawdziwym Spectrum. Rozwój klienta, testy i natywne pakowanie opisuje
[przewodnik po kliencie](client/README.md).

| Ścieżka | Co zawiera |
|---|---|
| `client/bridgezx/` | Silnik transferu, protokół, nazwy, CRC, aktualizacje |
| `client/bridgezx/gui/` | Okno Qt |
| `server/` | Loader i payload Z80 (domyślnie Classic) |
| `server/build/next/` | Kompilacja Next tworzona przez `make -C server next-poc` |
| `client/tests/`, `server/tests/` | Testy jednostkowe i zabezpieczenia kodu źródłowego |

<a id="15-credits"></a>

## Podziękowania

BridgeZX korzysta z protokołu transferu LAIN autorstwa
[Alexa Nihirasha](https://github.com/nihirash/Lain). 64-kolumnowa czcionka
kompilacji Next pochodzi z programu Bow Commander autorstwa Shrek / MB Maniax.

<p align="center">
  <img src="assets/readme/divider.svg" alt="" width="114"><br><br>
  Copyright © 2025–2026 M. Ignacio Monge García · <a href="LICENSE">Licencja MIT</a><br>
  <a href="#top">Powrót na górę ↑</a>
</p>
