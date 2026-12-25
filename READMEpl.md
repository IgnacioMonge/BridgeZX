<a id="top"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/readme/hero-light.svg">
    <img src="assets/readme/hero-light.svg" alt="BridgeZX 1.4 Direct Link: przesyłanie plików przez Wi-Fi między komputerem a ZX Spectrum oraz między dwoma Spectrum" width="100%">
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
ZX Spectrum — lub bezpośrednio między dwoma Spectrum bez udziału komputera —
na modelu Classic (z divMMC lub ZX-Uno i modułem ESP) albo Spectrum Next.
Bez kabli i przekładania karty: wysyłaj kolejki między komputerem a Spectrum
albo bezpośrednio z jednego Spectrum na drugie z BASIC-a lub przeglądarki Next.
Po stronie komputera działa aplikacja Qt (Windows, macOS, Linux) oraz CLI
w Pythonie; po stronie Spectrum — niewielkie polecenie kropkowe.

<a id="new-in-120--blazing-star"></a>
<a id="new-in-13--round-trip"></a>
<a id="new-in-14--direct-link"></a>

## Co nowego w 1.4 — Direct Link

**Direct Link** łączy dwa komputery ZX Spectrum bezpośrednio przez Wi-Fi bez
użycia komputera PC. Wydanie 1.4 podnosi też limit rozmiaru prawie do 4 GiB,
dodaje przełączanie dwóch kart SD, daje Classicowi wykres prędkości na żywo w
obu kierunkach, przyspiesza odbiór i start na Next oraz zbiera wszystkie
poprawki od wersji 1.3.0.

<p align="center">
  <img src="assets/readme/p2p.webp" alt="Bezpośredni transfer Direct Link ze Spectrum Next (.brzxn -send) do ZX Spectrum Classic (.brzx) z plakietką [NX]" width="100%">
</p>
<p align="center"><sub>Rzeczywisty zapis Direct Link (emulator ZEsarUX): Spectrum Next wysyła <code>GAMES/*.TAP</code> poleceniem <code>.brzxn -send</code> bezpośrednio do Classic, bez komputera.</sub></p>

### Najważniejsze nowości

- **Bezpośrednie transfery Spectrum ↔ Spectrum (bez PC).** `.brzx -send` i
  `.brzxn -send` działają między Classic ↔ Next, Classic ↔ Classic i
  Next ↔ Next z wersją `1.4` po obu stronach. Automatycznie rozpoznają PC
  (`[PC]`), Classic (`[ZX]`) lub Next (`[NX]`), pokazują ten znacznik przed
  adresem IP, dopasowują długie nazwy albo aliasy 8.3 bez kolizji w całej
  kolejce, obsługują puste pliki (`0` bajtów) między dwoma Spectrum 1.4 i
  zatrzymują się natychmiast po naciśnięciu BREAK.
- **Pliki i kolejki do 4 GiB.** Pojedynczy plik lub kolejka do 999 plików mogą
  osiągnąć prawie 4 GiB (`4 294 967 295` bajtów) w obu kierunkach po
  aktualizacji obu stron, znosząc dawny limit 2 MiB. Pliki podatne na
  kompresję poniżej 2 GiB wysyłane z PC do Classic są pakowane w locie.
- **Dwie karty SD (klawisz `D`).** Na Next KS3, KS1/KS2 z drugą kartą albo
  divMMC z dwoma gniazdami naciśnij `D` podczas oczekiwania, aby przełączyć
  dysk odbioru (`C:>`/`D:>` lub `hd0`/`hd1`). Cel, pojemność i pasek zajętości
  zmieniają się automatycznie, a wyjście przywraca pierwotny napęd.
- **Wykres prędkości na żywo na Classic.** Zastępuje dawny pasek ogólny
  kropkowanym wykresem czasu rzeczywistego zarówno przy odbiorze, jak i przy
  wysyłaniu, z rzeczywistym pomiarem UART współdzielonym z klientem na PC,
  10 liniami na stronę i nagłówkiem kolumny `N`.

### Szybciej i płynniej na Spectrum Next

- **Znacznie szybsze transfery, zwłaszcza ze starszym firmware'em ESP.**
  Bezpośredni zapis sektorów na karcie SD i większe bufory odbioru osiągnęły
  **122 KiB/s** (`2,0 MiB` w `16,8 s`) na fizycznym KS2 z fabrycznym ESP-AT
  1.2.0.0. Wysyłanie z KS2 lub KS3 ze starszym firmware'em ESP działa teraz
  z prędkością 2 Mbaud i sprzętową kontrolą przepływu (**93 KiB/s** przy
  4 MiB; wcześniejsze płyty przechodzą płynnie na 230400 baudów).
- **Szybszy start i szlify wizualne.** Next uruchamia się znacznie szybciej,
  wprowadza dwupoziomowe logo `bridgezx` i kolumnę `N` jak Classic, płynnie
  skaluje wykres do 199 KB/s bez płaskiego startu ani migotania procentu i
  odtwarza sygnał zakończenia raz na końcu kolejki (błędy sygnalizuje od razu).
- **Poprawki niezawodności.** Pliki z długimi ciągami bajtów `FF` (np. obrazy
  flash lub ROM) nie blokują się już przy wysyłaniu z Next; odbiór przy
  2 Mbaud wraca do normy bez zacinania się na ~10 KiB/s; drobne anomalie
  odpowiedzi w KS3 nie wywołują błędów uzgadniania; a aktualizacje przez
  Wi-Fi działają niezależnie od aktywnego napędu SD.

### Szybszy Classic, bezpieczna obsługa i poprawki klienta

- **Szybszy Classic w obu kierunkach.** Szybsza obsługa UART, wyrównany zapis
  SD, szybsze CRC, odczyt z wyprzedzeniem przy wysyłaniu i lżejsze rysowanie
  listy wyraźnie skracają realny czas transferów.
- **Bezpieczniejsza obsługa i pełne raporty.** BREAK w stanie bezczynności
  prosi teraz o potwierdzenie przed wyjściem; w podsumowaniu końcowym zostają
  wszystkie nieudane pliki z dużych kolejek wieloczęściowych; po anulowaniu
  ostatni postęp pozostaje widoczny podczas ponownego łączenia; nieznane opcje
  `-opcja` są odrzucane zamiast tworzenia katalogów; nieudana aktualizacja
  usuwa swój wpis; wycofano `.brzxn -fast` (tryb automatyczny już korzysta
  z 2 Mbaud tam, gdzie działa; pozostaje `-safe`).
- **Poprawki klienta na komputer (w tym macOS).** Usuwa awarię przy starcie
  na nowszych wersjach macOS (pakiety z Qt 6.11.3 — w dotkniętych wersjach
  1.2.0/1.3.0 wymagana jest ręczna podmiana); ponawia sprawdzenie po
  aktualizacji podczas restartu Spectrum; pomija początkowe skoki bufora przy
  transferze bez kompresji; i wyświetla duże kolejki w `GB`.

Pełną listę zawiera [lista zmian](CHANGELOG.md).

## Najważniejsze cechy

<table>
  <tr>
    <td width="33%" valign="top">
      <h3>⇄ PC ↔ ZX i ZX ↔ ZX</h3>
      Komputer ↔ Spectrum z aplikacji lub CLI oraz bezpośrednio Spectrum ↔
      Spectrum bez PC przez <code>-send</code>.
    </td>
    <td width="33%" valign="top">
      <h3>▦ Do 999 plików (&lt; 4 GiB)</h3>
      Jedna operacja, jeden licznik i jeden procent — do <code>4 GiB - 1 B</code>
      na plik lub kolejkę.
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
      Next i esxDOS 0.9.0+ zachowują długie nazwy; Classic używa aliasów 8.3
      unikalnych w skali całej operacji.
    </td>
    <td width="33%" valign="top">
      <h3>» Szybko na obu</h3>
      Bezpośredni zapis na SD i UART 2 Mbaud na Next, automatyczna kompresja na
      Classic, wykres na żywo i ETA całej kolejki na obu.
    </td>
    <td width="33%" valign="top">
      <h3>↻ Samoaktualizacja</h3>
      Klient aktualizuje siebie i serwer na Spectrum od wersji 1.4,
      zachowując poprzednią wersję jako <code>.BAK</code>.
    </td>
  </tr>
</table>

## Zobacz w działaniu

Każdy poniższy ekran to rzeczywisty zapis wersji 1.4.0 uruchomionej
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

<p align="center">
  <img src="assets/readme/round-trip.webp" alt="Klient Qt wysyła kolejkę do Spectrum Next, a potem Next odsyła pliki poleceniem .brzxn -send" width="100%">
</p>
<p align="center"><sub>Komputer ↔ Next, Spectrum w powiększeniu, nadawca po lewej: kolejka z komputera trafia do Spectrum Next, a potem <code>.brzxn -send</code> odsyła pliki.</sub></p>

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
- **Spectrum → Spectrum (`Direct Link`):** uruchom `.brzx` lub `.brzxn` na
  docelowym Spectrum, a na nadawcy wykonaj `.brzx -send <IP_SPECTRUM> "GAME.TAP"`
  lub `.brzxn -send <IP_SPECTRUM> "**/*.tap"` — bez udziału komputera.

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

## Aktualizacja do 1.4

> [!IMPORTANT]
> **Jednorazowa ręczna wymiana z 1.3.0:** `1.4.0` przechodzi na nowy
> skompresowany format plików serwera i nie może zaktualizować się przez sieć
> bezpośrednio z `1.3.0`. Zainstaluj klienta `1.4.0`, a następnie skopiuj
> **oba pliki na Spectrum** jeden raz na kartę SD. Od wersji `1.4.0`
> **Check Updates** oraz `bridgezx update` ponownie aktualizują parę przez
> Wi-Fi.

- **Classic:** `/BIN/BRZX` i `/BIN/BRZX.BIN` z pakietu Classic `1.4.0`.
- **Spectrum Next:** `/DOT/BRZXN` i `/DOT/BRZXN.BIN` z pakietu Next `1.4.0`.
  Jeśli starsza instalacja znajduje się w `/BIN`, po zainstalowaniu pary
  w `/DOT` usuń z niej `BRZXN`, `BRZXN.BIN`, `BRZXN.BAK` i `BRZXN.NEW`.
  W NextZXOS 2.07+ otwórz raz `BRZXMENU.DOT` po rozpakowaniu archiwum ZIP.

Od `1.4.0` **Check Updates** w Qt i `bridgezx update --target classic|next IP`
instalują kolejne pary przez sieć.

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
sumę i jeden procent postępu. Między częściami może na chwilę pojawić się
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

Z Classic 1.4 lub nowszym komputer używa tego samego licznika odbioru co Classic dla `VEL`
i średniej końcowej `AVG`. Liczy bajty po kompresji przychodzące przez UART;
przy kompresji pomiar trafia po każdym bloku lub grupie, a bez kompresji na
końcu pliku. Dekompresja i zapis na kartę SD nadal liczą się do `TIME` i `ETA`.
Ze starszymi odbiornikami komputer pozostaje przy całkowitym czasie trwania.

Na Classic wykres pod tymi wartościami rysuje co pół sekundy pionową linię
o wysokości odpowiadającej prędkości transmisji (zarówno przy odbiorze, jak i przy
wysyłaniu). Po zapełnieniu przewija się.
Kropkowane linie oznaczają zero, połowę i szczyt skali, która dopasowuje się do
najwyższej widocznej prędkości i jest podana po prawej stronie. Procent obok
licznika plików dotyczy całej kolejki.

<a id="8-when-a-file-fails"></a>

### Gdy przesyłanie pliku się nie powiedzie

Każdy plik jest sprawdzany po zapisaniu. Uszkodzony plik zostaje oznaczony
jako `FAIL` i usunięty z karty SD, reszta kolejki jest przesyłana dalej,
a końcowe podsumowanie liczy błędy. Jeśli anulujesz z komputera lub sieć
zostanie przerwana, klient to zgłosi; nigdy nie przedstawia przerwanego
wysyłania jako sukcesu.

- **Dwie karty SD** (Next KS3, KS1/KS2 z drugą kartą albo divMMC z dwoma
  gniazdami): naciśnij D w stanie bezczynności, aby odbierać na drugiej karcie.
  Zmieniają się też folder docelowy i pasek zajętości. Pasek pokazuje dysk:
  `C:>` lub `D:>` na Next, `hd0` lub `hd1` na Classic. Aktualizacje serwera
  trafiają zawsze na kartę, z której uruchomiono BridgeZX, a na Next na C:. Przy
  wyjściu BridgeZX przywraca początkowy dysk.
- **Next:** BREAK anuluje aktywny transfer. Dwukrotny BREAK w stanie bezczynności wraca
  do menu NextZXOS i pozostawia ESP na 115200 bodach, więc inne polecenia
  kropkowe Wi-Fi działają od razu.
- **Classic:** Dwukrotny BREAK w stanie bezczynności zatrzymuje serwer ESP i wraca do
  BASIC-a z nienaruszonym programem. Jeśli duży program lub niski `CLEAR`
  sięga RAM 32128–65280, BREAK jest wtedy ignorowany; zresetuj Spectrum.

<a id="10-port-and-destination-folder"></a>
<a id="spectrum-commands"></a>

## Polecenia Spectrum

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
  ekranie pojawia się `SAFE MODE`). Jeśli pliki nadal zawodzą przy
  2 Mbaud, `-safe` wymusza bezpieczną prędkość; dotyczy to tylko odbioru.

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
> BridgeZX sprawdza cel aktualizacji i integralność payloadu, ale nie
> uwierzytelnia nadawcy. Uruchamiaj serwer Spectrum wyłącznie w zaufanej
> sieci LAN.

<a id="12-limits"></a>

## Ograniczenia

- Do 999 plików i łącznie mniej niż 4 GiB (`4 294 967 295` bajtów) na jedną
  wysyłkę i na jeden plik (wymaga 1.4 lub nowszego po obu stronach). Dwa
  Spectrum z `1.4.0` przesyłają bezpośrednio również puste pliki (`0` bajtów);
  kolejka na komputerze pomija puste pliki.
- Przy bezpośredniej wysyłce do odbiornika Spectrum `1.3.0` nadawca prosi
  o aktualizację (`Update receiver to 1.4.0+`). Nieznane opcje `-opcja` w CLI
  są odrzucane zamiast traktowania ich jako ścieżek.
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
  ESP <-.->|"Direct Link · TCP 6144<br/>Spectrum ↔ Spectrum"| PEER["Drugie Spectrum<br/>ESP + BRZX / BRZXN"]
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
make -C server test
```

(`python3 -m unittest discover -s server/tests -v` pozostaje zgodne do
uruchamiania pojedynczych testów; `make -C server test` kompiluje i uruchamia
cały zestaw równolegle przez `server/run_tests.py`.)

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
