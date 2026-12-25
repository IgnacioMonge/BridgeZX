<a id="top"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/readme/hero-light.svg">
    <img src="assets/readme/hero-light.svg" alt="BridgeZX 1.4 Direct Link : transferts Wi-Fi entre ordinateur et ZX Spectrum et entre deux Spectrum" width="100%">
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
  <b>Français</b> ·
  <a href="READMEde.md">Deutsch</a> ·
  <a href="READMEzh.md">简体中文</a> ·
  <a href="READMEja.md">日本語</a> ·
  <a href="READMEpl.md">Polski</a>
</p>

<p align="center">
  <a href="https://github.com/IgnacioMonge/BridgeZX/releases/latest"><b>Télécharger</b></a> ·
  <a href="#quick-start">Démarrage rapide</a> ·
  <a href="#spectrum-commands">Commandes Spectrum</a> ·
  <a href="client/README.md">Guide du client de bureau (en anglais)</a> ·
  <a href="CHANGELOG.md">Journal des modifications</a>
</p>

<br>

**BridgeZX** transfère des fichiers par Wi-Fi entre un ordinateur et la carte
SD d'un ZX Spectrum — ou directement entre deux Spectrum sans ordinateur —, sur
un Classic (divMMC ou ZX-Uno et module ESP) ou un Spectrum Next. Ni câbles ni
échange de carte : envoyez des files entre ordinateur et Spectrum ou directement
d'un Spectrum à un autre depuis le BASIC ou le navigateur du Next. Côté
ordinateur, une application Qt (Windows, macOS, Linux) et une ligne de commande
Python ; côté Spectrum, une petite commande dot.

<a id="new-in-120--blazing-star"></a>
<a id="new-in-13--round-trip"></a>
<a id="new-in-14--direct-link"></a>

## Nouveautés de 1.4 — Direct Link

**Direct Link** relie directement deux Spectrum par Wi-Fi sans PC
intermédiaire. La version 1.4 relève aussi la limite à près de 4 Gio, ajoute le
changement entre deux cartes SD, étend le graphique de vitesse en direct aux
deux sens sur Classic, accélère la réception et le démarrage sur Next et
rassemble toutes les améliorations accumulées depuis la 1.3.0.

<p align="center">
  <img src="assets/readme/p2p.webp" alt="Transfert direct Direct Link d'un Spectrum Next (.brzxn -send) vers un ZX Spectrum Classic (.brzx) affichant [NX]" width="100%">
</p>
<p align="center"><sub>Capture réelle de Direct Link (émulateur ZEsarUX) : un Spectrum Next envoie <code>GAMES/*.TAP</code> via <code>.brzxn -send</code> directement vers un Classic, sans ordinateur.</sub></p>

### Nouveautés majeures

- **Transferts directs Spectrum ↔ Spectrum (sans PC).** `.brzx -send` et
  `.brzxn -send` fonctionnent entre Classic ↔ Next, Classic ↔ Classic et
  Next ↔ Next avec la `1.4` des deux côtés. Ils détectent automatiquement un
  ordinateur (`[PC]`), un Classic (`[ZX]`) ou un Next (`[NX]`), affichent ce
  badge devant l'IP, adaptent les noms longs ou les alias 8.3 sans collision sur
  toute l'opération, prennent en charge les fichiers vides (`0` octet) entre
  deux Spectrum 1.4 et s'interrompent aussitôt sur BREAK.
- **Fichiers et files jusqu'à 4 Gio.** Un fichier isolé ou une file jusqu'à
  999 fichiers peuvent désormais atteindre près de 4 Gio (`4 294 967 295`
  octets) dans les deux sens avec les deux extrémités à jour, supprimant
  l'ancienne limite de 2 Mio. Les fichiers compressibles de moins de 2 Gio
  envoyés du PC vers Classic sont compressés à la volée.
- **Deux cartes SD (touche `D`).** Sur Next KS3, KS1/KS2 avec seconde carte ou
  divMMC double lecteur, appuyez sur `D` au repos pour basculer de lecteur
  récepteur (`C:>`/`D:>` ou `hd0`/`hd1`). La destination, la capacité et la
  barre d'occupation suivent automatiquement, et la sortie rétablit le lecteur
  d'origine.
- **Graphique de vitesse en direct sur Classic.** Remplace l'ancienne barre
  globale par un graphique pointillé temps réel en réception comme en émission,
  affichant la vitesse UART réelle partagée avec le client de bureau, sur
  10 lignes par page avec l'en-tête de colonne `N`.

### Plus rapide et plus fluide sur Spectrum Next

- **Transferts nettement plus rapides, surtout sur ancien firmware ESP.**
  L'écriture directe sur secteurs SD avec de plus grands tampons de réception
  a atteint **122 Kio/s** (`2,0 Mio` en `16,8 s`) sur un KS2 réel avec ESP-AT
  1.2.0.0. L'envoi depuis KS2 ou KS3 avec ancien firmware ESP passe désormais à
  2 Mbauds avec contrôle de flux matériel (**93 Kio/s** sur 4 Mio ; les cartes
  antérieures reviennent à 230400 bauds).
- **Démarrage accéléré et finition visuelle.** Next démarre bien plus vite,
  adopte le logo `bridgezx` à deux brillances et la colonne `N` comme Classic,
  met à l'échelle son graphique en douceur jusqu'à 199 Ko/s sans palier initial
  à zéro ni scintillement du pourcentage, et ne joue le signal de fin qu'à
  l'issue de la file entière (les erreurs restent sonores).
- **Corrections de fiabilité.** Les fichiers contenant de longues séries
  d'octets `FF` (images flash ou ROM) ne se figent plus lors d'un envoi depuis
  Next ; la réception à 2 Mbauds récupère sans retomber à ~10 Kio/s ; les
  particularités de réponse des KS3 ne causent plus de délais dépassés ; et les
  mises à jour Wi-Fi fonctionnent quelle que soit la carte SD active.

### Classic plus rapide, contrôles sûrs et correctifs bureau

- **Classic plus rapide dans les deux sens.** Lectures/écritures UART plus
  rapides, écritures SD alignées, CRC accéléré, lecture anticipée à l'envoi et
  raffraîchissement allégé raccourcissent les transferts réels.
- **Contrôles plus sûrs et bilans complets.** Un premier appui sur BREAK au
  repos demande désormais confirmation avant de quitter ; tous les fichiers en
  échec d'une grande file multi-lots figurent dans le résumé final ; une
  annulation conserve le dernier état visible pendant la reconnexion ; les
  options `-option` inconnues sont rejetées au lieu d'être prises pour des
  dossiers ; une mise à jour refusée nettoie son entrée ; et `.brzxn -fast` est
  retiré (le mode automatique utilise déjà 2 Mbauds si possible ; `-safe` reste).
- **Correctifs du client de bureau (dont macOS).** Corrige le plantage au
  lancement sur les versions récentes de macOS (empaqueté avec Qt 6.11.3 ; les
  versions 1.2.0/1.3.0 touchées doivent être remplacées à la main) ; réessaie
  la vérification après mise à jour pendant le redémarrage du Spectrum ;
  masque les pointes initiales du tampon TCP sans compression ; et formate les
  grandes files en `GB`.

La liste complète figure dans le [journal des modifications](CHANGELOG.md).

## Points forts

<table>
  <tr>
    <td width="33%" valign="top">
      <h3>⇄ PC ↔ ZX et ZX ↔ ZX</h3>
      Ordinateur ↔ Spectrum depuis le bureau ou la CLI, et directement Spectrum ↔
      Spectrum sans PC via <code>-send</code>.
    </td>
    <td width="33%" valign="top">
      <h3>▦ Jusqu'à 999 fichiers (&lt; 4 Gio)</h3>
      Une opération, un compteur et un pourcentage, jusqu'à <code>4 Gio - 1 o</code>
      par fichier ou par file.
    </td>
    <td width="33%" valign="top">
      <h3>✓ Vérifié</h3>
      Chaque fichier est contrôlé par CRC-16. Un fichier défectueux est signalé
      et supprimé ; le reste de la file continue.
    </td>
  </tr>
  <tr>
    <td width="33%" valign="top">
      <h3>Aa Vrais noms</h3>
      Next et esxDOS 0.9.0+ conservent les noms longs ; Classic utilise des
      alias 8.3 uniques sur toute l'opération.
    </td>
    <td width="33%" valign="top">
      <h3>» Rapide sur chaque machine</h3>
      Écriture SD directe et UART 2 Mbauds sur Next, compression automatique sur
      Classic, graphique temps réel et ETA global sur les deux.
    </td>
    <td width="33%" valign="top">
      <h3>↻ Mise à jour automatique</h3>
      Le client de bureau se met à jour lui-même ainsi que le serveur Spectrum
      dès la 1.4, en conservant <code>.BAK</code>.
    </td>
  </tr>
</table>

## En action

Tous les écrans ci-dessous sont des captures réelles du build 1.4.0 exécuté
dans l'émulateur ZEsarUX avec un module ESP émulé, piloté par le vrai client
de bureau. Les vitesses mesurées dans un émulateur ne sont pas des chiffres
matériels.

<p align="center">
  <img src="assets/readme/classic-round-trip.webp" alt="Le client de bureau Qt envoie une file de dossiers à un ZX Spectrum Classic, puis le Classic les renvoie avec .brzx -send" width="100%">
</p>
<p align="center"><sub>Ordinateur ↔ Classic, le Spectrum en grand et l'émetteur à gauche : la file du bureau part vers le Classic, puis <code>.brzx -send</code> renvoie l'arborescence de dossiers.</sub></p>

<table>
  <tr>
    <td width="50%" align="center">
      <img src="assets/readme/classic-receive.webp" alt="ZX Spectrum Classic recevant une file de 13 fichiers répartis dans des dossiers" width="100%"><br>
      <sub><b>Classic</b> recevant 13 fichiers dans 7 dossiers (noms 8.3)</sub>
    </td>
    <td width="50%" align="center">
      <img src="assets/readme/next-receive.webp" alt="Spectrum Next recevant une file avec des noms longs et un graphique de vitesse" width="100%"><br>
      <sub><b>Next</b> en réception, avec noms longs et graphique de vitesse en direct</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="assets/readme/next-send.webp" alt="Spectrum Next envoyant huit fichiers TAP à l'ordinateur" width="100%"><br>
      <sub><b>Next → ordinateur</b> : <code>.brzxn -send</code> avec un masque <code>*.TAP</code></sub>
    </td>
    <td width="50%" align="center">
      <img src="assets/readme/desktop-receive.png" alt="Client de bureau Qt après la réception de fichiers depuis le Spectrum" width="100%"><br>
      <sub><b>Bureau</b> en mode <i>Receive from Spectrum</i></sub>
    </td>
  </tr>
</table>

<p align="center">
  <img src="assets/readme/round-trip.webp" alt="Le client de bureau Qt envoie une file à un Spectrum Next, puis le Next renvoie des fichiers avec .brzxn -send" width="100%">
</p>
<p align="center"><sub>Ordinateur ↔ Next, le Spectrum en grand et l'émetteur à gauche : le client de bureau envoie vers un Spectrum Next, puis <code>.brzxn -send</code> renvoie les fichiers.</sub></p>

<a id="2-what-you-need"></a>

## Ce qu'il vous faut

| | Configuration requise |
|---|---|
| **Classic** | ZX Spectrum avec divMMC ou ZX-Uno et un module Wi-Fi ESP |
| **Next** | Spectrum Next ; NextZXOS 2.07+ pour les actions du navigateur |
| **Ordinateur** | Paquet de bureau Windows, macOS ou Linux, ou Python 3.10+ pour l'exécuter depuis les sources |
| **Réseau** | Ordinateur et Spectrum sur le même réseau de confiance ; port TCP `6144` par défaut |

Les détails d'installation pour chaque plateforme de bureau se trouvent dans
le [guide du client de bureau](client/README.md).

<a id="3-install"></a>
<a id="quick-start"></a>

## Démarrage rapide

**1 · Téléchargez** les paquets pour vos machines depuis la
[dernière version](https://github.com/IgnacioMonge/BridgeZX/releases/latest).
Les serveurs Classic et Next sont des paquets distincts ; ne mélangez pas leurs
fichiers.

| Quoi | Pour | Fichier |
|---|---|---|
| Serveur Classic | ZX avec divMMC / ZX-Uno | `BridgeZX-<version>-ZX.zip` |
| Serveur Next | Spectrum Next | `BridgeZX-<version>-Next.zip` |
| Client de bureau | Windows, macOS, Linux | voir le [guide du client](client/README.md) |

**2 · Installez sur le Spectrum.**

<details open>
<summary><b>Classic</b> — copiez les deux fichiers dans <code>/BIN</code></summary>

```text
/BIN/BRZX
/BIN/BRZX.BIN
```

Lancez le récepteur depuis le BASIC :

```basic
.brzx
```

</details>

<details open>
<summary><b>Spectrum Next</b> — extrayez le ZIP à la racine de la carte SD</summary>

```text
/DOT/BRZXN
/DOT/BRZXN.BIN
/BRZXMENU.DOT
```

Sous NextZXOS 2.07 ou ultérieur, ouvrez une fois `BRZXMENU.DOT` depuis le
navigateur pour ajouter les actions d'envoi. Lancez le récepteur avec :

```basic
.brzxn
```

</details>

**3 · Transférez.**

- **Ordinateur → Spectrum :** dans le client de bureau, choisissez
  **Send to Spectrum**, saisissez l'IP affichée sur l'écran du Spectrum,
  ajoutez des fichiers ou des dossiers et cliquez sur **Send queue**.
- **Spectrum → ordinateur :** choisissez **Receive from Spectrum** et cliquez
  sur **Enable reception**, puis exécutez sur le Spectrum
  `.brzx -send 192.168.1.10 "GAME.TAP"` (Classic) ou
  `.brzxn -send 192.168.1.10 "GAME.TAP"` (Next), avec l'adresse de votre
  ordinateur. Sur le Next, vous pouvez aussi choisir **seNd to PC** dans le
  navigateur.
- **Spectrum → Spectrum (`Direct Link`) :** lancez `.brzx` ou `.brzxn` sur le
  Spectrum récepteur et exécutez `.brzx -send <IP_SPECTRUM> "GAME.TAP"` ou
  `.brzxn -send <IP_SPECTRUM> "**/*.tap"` sur l'émetteur, sans PC.

La première fois que vous activez la réception, le pare-feu Windows Defender ou
celui de macOS peut demander si BridgeZX peut accepter des connexions
entrantes. Autorisez-le sur votre réseau privé ; sinon, le Spectrum indique
qu'il ne peut pas se connecter.

<p align="center">
  <img src="assets/readme/next-ready.png" alt="Écran d'attente du Spectrum Next affichant l'IP, le port, la destination et l'occupation de la carte SD" width="55%">
</p>
<p align="center"><sub>L'écran d'attente indique l'IP et le port à saisir sur l'ordinateur, le dossier de destination et l'occupation de la carte SD.</sub></p>

<a id="1-if-you-already-use-11x"></a>
<a id="1-updating-to-121"></a>

## Mise à jour vers 1.4

> [!IMPORTANT]
> **Copie manuelle unique depuis 1.3.0 :** `1.4.0` adopte un nouveau format
> compressé du serveur et ne peut pas être mis à jour directement par le réseau
> depuis `1.3.0`. Installez le client de bureau `1.4.0`, puis copiez **les deux
> fichiers du Spectrum** une fois sur la carte SD. À partir de `1.4.0`,
> **Check Updates** et `bridgezx update` reprennent les mises à jour
> appariées par Wi-Fi.

- **Classic :** `/BIN/BRZX` et `/BIN/BRZX.BIN` du paquet Classic `1.4.0`.
- **Spectrum Next :** `/DOT/BRZXN` et `/DOT/BRZXN.BIN` du paquet Next `1.4.0`.
  Si une ancienne installation se trouve dans `/BIN`, supprimez-y `BRZXN`,
  `BRZXN.BIN`, `BRZXN.BAK` et `BRZXN.NEW` après avoir installé la paire dans
  `/DOT`. Sous NextZXOS 2.07+, ouvrez une fois `BRZXMENU.DOT` après
  l'extraction du ZIP.

Une fois sur `1.4.0`, **Check Updates** dans Qt et `bridgezx update --target classic|next IP`
installent les futures paires publiées par le réseau.

## Utiliser BridgeZX

<a id="4-use-the-desktop-client"></a>

### Le client de bureau

L'installation, la file d'attente, les mises à jour et la ligne de commande
sont documentées dans le [guide du client de bureau](client/README.md). Pour les
envois de l'ordinateur vers le Spectrum, la colonne **On Spectrum** affiche le
chemin adapté exact de chaque fichier avant tout envoi, et chaque ligne indique
son propre résultat. Pour recevoir, sélectionnez **Receive from Spectrum** et
**Enable reception** avant d'envoyer depuis le Spectrum ; la même fenêtre liste
les fichiers reçus et les résultats.

<a id="5-names-and-folders"></a>

### Noms et dossiers

Les dossiers sont créés sur la carte SD tels qu'ils apparaissent dans la file,
et les dossiers envoyés depuis le Spectrum conservent leurs sous-dossiers sur
l'ordinateur.

- **Next** conserve l'orthographe ASCII longue après adaptation des caractères
  non pris en charge, y compris dans des arborescences profondes à noms longs.
- **Classic** raccourcit chaque élément du chemin en un alias 8.3 déterministe,
  sauf s'il détecte esxDOS 0.9.0 ou ultérieur ; il se comporte alors comme
  Next. Un nom de plus de 65 caractères reçoit tout de même son alias 8.3, et
  une file contenant un chemin de plus de 126 caractères est envoyée
  entièrement avec des alias 8.3.

Par exemple, `Rainbow Islands.tap` devient `RAINBOW_.TAP` sur Classic et reste
`Rainbow Islands.tap` sur Next. Si esxDOS refuse un nom, le récepteur signale
l'erreur pour ce fichier.

<a id="6-sending-many-files"></a>

### Envoyer de nombreux fichiers

Un envoi de plus de 99 fichiers de l'ordinateur vers le Spectrum reste une
seule opération à l'écran. Le client découpe le travail en coulisses ; le
Spectrum garde un seul compteur, un seul total et un seul
pourcentage. Entre les parties, vous pouvez voir brièvement
**Preparing next batch of files...** : c'est la jonction, pas un second
transfert.

<a id="7-speed-and-remaining-time"></a>

### Vitesse et temps restant

`VEL` est la vitesse actuelle. `ETA` est le temps restant pour **tout ce qui
reste dans la file**, pas seulement pour le fichier en cours. Sur Classic,
lorsque les builds du serveur et du bureau correspondent, les fichiers qui s'y
prêtent sont compressés pendant le transfert ; le fichier sur la carte SD est
inchangé, et les fichiers qui ne se compressent pas assez voyagent tels quels.
Les chiffres dépendent de l'UART, du firmware de l'ESP, du Wi-Fi et de la carte
SD : ce sont des mesures en direct, pas une promesse.

Avec Classic 1.4 ou ultérieur, le PC utilise le même compteur de réception que le Classic pour
`VEL` et la moyenne finale `AVG`. Il compte les octets reçus sur l'UART après
compression. Avec compression, il reçoit une mesure par bloc ou groupe ; sans
compression, à la fin du fichier. La décompression et les écritures sur SD
restent comptées dans `TIME` et `ETA`. Avec des récepteurs plus anciens, le PC
continue de calculer la moyenne sur le temps total.

Sur Classic, le graphique sous ces chiffres trace chaque demi-seconde une ligne
verticale aussi haute que la vitesse transmise (en réception comme en émission). Il défile une fois plein. Les
lignes pointillées marquent le zéro, la moitié et le haut de l'échelle, qui suit
la vitesse la plus élevée visible et s'affiche à droite. Le pourcentage à côté
du compteur de fichiers porte sur toute la file.

<a id="8-when-a-file-fails"></a>

### Quand un fichier échoue

Chaque fichier est vérifié après son écriture. Un fichier défectueux est marqué
`FAIL` et supprimé de la carte SD, le reste de la file continue et le résumé
final compte les erreurs. Si vous annulez depuis l'ordinateur ou si le réseau
tombe, le client le signale ; il ne présente jamais un envoi inachevé comme une
réussite.

- **Deux cartes SD** (Next KS3, KS1/KS2 avec une seconde carte, ou divMMC à deux
  emplacements) : appuyez sur D au repos pour recevoir sur l'autre carte. La
  destination et la barre d'occupation changent avec elle. La barre indique
  l'unité : `C:>` ou `D:>` sur Next, `hd0` ou `hd1` sur Classic. Les mises à
  jour du serveur vont toujours sur la carte de démarrage de BridgeZX ou, sur
  Next, sur C:. En quittant, BridgeZX rétablit l'unité de départ.
- **Next :** BREAK annule un transfert en cours. Deux appuis sur BREAK au repos reviennent au menu
  NextZXOS et laissent l'ESP à 115200 bauds, pour que les autres commandes dot
  Wi-Fi fonctionnent immédiatement.
- **Classic :** Deux appuis sur BREAK au repos arrêtent le serveur de l'ESP et reviennent au BASIC
  sans toucher à votre programme. Si un gros programme ou un `CLEAR` bas
  atteint la RAM 32128–65280, BREAK y est ignoré ; réinitialisez alors le
  Spectrum.

<a id="10-port-and-destination-folder"></a>
<a id="spectrum-commands"></a>

## Commandes Spectrum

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

### Envoyer depuis le Spectrum

| Source après `-send` | Fichiers copiés vers l'ordinateur |
| --- | --- |
| `"."` | Contenu du répertoire courant et de ses sous-répertoires |
| `"*"` | Fichiers du répertoire courant, y compris les noms sans extension |
| `"*.tap"` | Fichiers TAP du répertoire courant |
| `"**/*.tap"` | Fichiers TAP d'ici et des sous-répertoires, avec chemins relatifs |
| `"GAMES/disk?.trd"` | Fichiers correspondants directement dans GAMES, placés sous GAMES sur le PC |
| `"GAMES/**/README"` | Fichiers nommés README n'importe où sous GAMES |

<details>
<summary><b>Toutes les règles de <code>-send</code></b></summary>

- Le port par défaut est 6144. Pour un transfert, un port explicite (1–65535)
  se place entre HOST et la source. Dans `-send pc 1942`, le dernier élément
  est le nom de fichier. Dans `-send -to pc 1942`, c'est le port à enregistrer.
- `-send -to HOST [PORT]` enregistre l'adresse de l'ordinateur à l'écoute sans
  effectuer de transfert. Classic utilise `/BIN/BRZX.CFG`, Next utilise
  `/DOT/BRZXN.CFG`. Next accepte aussi `.brzxn -send HOST`, qui ne fait
  qu'enregistrer. Une destination explicite dans un envoi met aussi à jour le
  CFG sur Next, et sur Classic après un envoi réussi.
- Avec une destination enregistrée, mettez entre guillemets un nom simple comme
  `"GAME.TAP"` ou `"GAMES"`. Un `.` ou `..` seul, un chemin contenant une barre
  oblique ou un motif à jokers peuvent rester sans guillemets. Mettez entre
  guillemets les espaces et les chemins avec lecteur.
- Les lettres ASCII correspondent sans tenir compte de la casse, `*` correspond
  à zéro caractère ou plus et `?` à un seul caractère dans un nom de fichier.
  Les motifs s'appliquent au dernier élément ; un unique `**/` placé juste
  devant inclut les sous-répertoires.
- Un répertoire nommé, comme `"GAMES"`, copie toute l'arborescence sous
  `GAMES/`. Utilisez une seule source par commande. Une sélection vide affiche
  `No files to send` et se termine avant la connexion.
- Sur Classic, `-send` s'exécute depuis `BRZX.BIN` et revient au BASIC après
  l'appui sur une touche, avec le programme, les variables et les UDG intacts.
  Il emprunte la mémoire 32128–65280 ; si un programme, `CLEAR` ou la pile
  l'utilise, il affiche `-send needs RAM 32128-65280 free` et ne modifie rien.
  Avec un `BRZX.BIN` plus ancien, il affiche `Update BRZX.BIN for -send`.

</details>

### Recevoir sur le Spectrum

<details>
<summary><b>Port, dossier de destination et modes</b></summary>

- Le dossier de destination est un seul mot sur le lecteur courant. Les chemins
  avec lettre de lecteur et deux-points sont refusés. Pour enchaîner une
  instruction BASIC après un dossier d'une seule lettre, mettez une espace
  avant les deux-points (`D :PRINT 1`).
- Un dossier existant, absolu ou relatif, est utilisé tel quel. Un dossier
  absent est créé (seulement le dernier nom ; le dossier parent doit exister).
  Sans dossier, les fichiers vont dans le répertoire courant.
- Si BridgeZX ne peut pas sélectionner ou lire la destination, il affiche
  `DIR ERR` et s'arrête avant de recevoir. Pour quitter, réinitialisez le
  Classic ou appuyez sur une touche sur le Next.
- `-unsafe` autorise les transferts vers `/SYS` et `/TMP` pour cette session ;
  l'image standard protège les deux. Le fichier du serveur en service
  (`/BIN/BRZX.BIN` ou `/DOT/BRZXN.BIN`) passe toujours par le programme de mise
  à jour.
- Sur Next, le mode automatique par défaut utilise 2 Mbauds lorsque la liaison
  UART/ESP le valide, et revient sinon au débit sûr (`SAFE MODE` s'affiche à
  l'écran). Si des fichiers échouent encore à 2 Mbauds, `-safe` force le
  débit sûr ; il ne concerne que la réception.

</details>

L'option `--destination` du client place un envoi entier sous un chemin
relatif ; voir le [guide de la ligne de commande](client/README.md#4-command-line).

<a id="9-updates"></a>

## Mises à jour et sécurité

Le client de bureau peut se mettre à jour lui-même, mettre à jour le serveur
Spectrum connecté, ou les deux ([détails](client/README.md#3-updates)). Qt met
à jour ou réinstalle le chargeur et le `.BIN` à partir du ZIP de la machine
connectée ; les anciens manifestes ne permettent qu'une mise à jour du binaire.
Le Spectrum conserve le `.BIN` précédent sous `.BAK`.

> [!IMPORTANT]
> BridgeZX vérifie la cible de la mise à jour et l'intégrité du binaire, mais
> n'authentifie pas l'expéditeur. N'exécutez le serveur Spectrum que sur un
> réseau local de confiance.

<a id="12-limits"></a>

## Limites

- Jusqu’à 999 fichiers et moins de 4 Gio (`4 294 967 295` octets) au total par
  envoi et par fichier (nécessite 1.4 ou ultérieur des deux côtés). Deux Spectrum
  `1.4.0` transfèrent aussi les fichiers vides (`0` octet) en mode direct ; la
  file du bureau omet les fichiers vides.
- Vers un récepteur Spectrum `1.3.0` en direct, l'émetteur demande une mise à
  jour avec `Update receiver to 1.4.0+`. Les options `-option` inconnues en
  CLI sont rejetées au lieu d'être traitées comme des chemins.
- Un fichier en échec n'arrête pas les suivants ; le résultat final liste
  chaque échec.
- Le client distingue un délai dépassé, une connexion fermée, une erreur de
  socket, une annulation et un envoi dont le résultat est devenu inconnu alors
  que tous les octets étaient déjà partis.

<a id="11-command-line"></a>
<a id="13-how-it-works"></a>

## Fonctionnement

```mermaid
flowchart LR
  subgraph PC["Ordinateur"]
    direction TB
    GUI["Application de bureau Qt"]
    CLI["CLI bridgezx"]
    ENG["Moteur de transfert partagé"]
    GUI --> ENG
    CLI --> ENG
  end
  ENG <-->|"TCP · port 6144"| ESP["Module Wi-Fi ESP<br/>(firmware AT d'origine)"]
  ESP <-->|"UART"| ZX["Serveur Spectrum<br/>BRZX · BRZXN"]
  ZX <--> SD[("Carte SD<br/>esxDOS · NextZXOS")]
  ESP <-.->|"Direct Link · TCP 6144<br/>Spectrum ↔ Spectrum"| PEER["Autre Spectrum<br/>ESP + BRZX / BRZXN"]
```

- **Client de bureau** — la fenêtre Qt et la ligne de commande Python appellent
  le même moteur (`client/bridgezx/transfer.py`) ; la fenêtre n'est qu'un
  adaptateur.
- **Serveur Spectrum** — un chargeur (`BRZX` / `BRZXN`) qui charge un binaire à
  `#8000` (`BRZX.BIN` / `BRZXN.BIN`). Le binaire contient aussi l'émetteur
  `-send`. Classic et Next sont des builds distincts, chacun avec son propre
  pilote UART, ses règles de noms et sa signature.
- **Module ESP** — un pont TCP vers UART qui utilise le firmware AT déjà
  installé. Rien de BridgeZX ne s'y exécute.
- **esxDOS / NextZXOS** — charge le serveur et écrit sur la carte SD.

Pas de compte, pas de cloud, et rien ne reste en cours d'exécution sur
l'ordinateur une fois la fenêtre fermée.

<details>
<summary><b>Un transfert, étape par étape</b></summary>

1. Le client constitue la file, vérifie les tailles et les noms, et en déduit
   le chemin Spectrum de chaque entrée.
2. Il ouvre une connexion TCP vers le port `6144` (ou le vôtre) et envoie un
   manifeste de 99 fichiers au maximum.
3. Le Spectrum crée les dossiers, accepte chaque fichier, l'écrit, vérifie un
   CRC-16/CCITT et répond `OK` ou `ER`.
4. S'il reste des fichiers, le client envoie le manifeste suivant sur une
   nouvelle connexion. Le Spectrum traite tous les manifestes comme une seule
   opération : la numérotation, les totaux et le résumé final ne repartent pas
   de zéro.
5. Une annulation depuis le client est corrélée : le Spectrum arrête cette même
   opération, et non ce qui se trouve par hasard sur le socket.

Pour une mise à jour appariée, le client envoie le chargeur comme un fichier
ordinaire `BRZX.LDR` ou `BRZXN.LDR`, puis le binaire. Le Spectrum valide le
fichier `.NEW`, conserve l'ancien `.BIN` sous `.BAK`, installe le nouveau,
accuse réception et redémarre ; le client interroge le serveur redémarré pour
confirmer sa version.

Le format de trame descend de [LAIN](https://github.com/nihirash/Lain), d'Alex
Nihirash. La file, les noms, les mises à jour et la séparation Classic/Next
sont propres à BridgeZX.

</details>

<a id="14-build-from-source"></a>

## Compiler depuis les sources

Le développement a lieu dans
[`BridgeZXadv`](https://github.com/IgnacioMonge/BridgeZXadv) ; les paquets
publics sont publiés depuis [`BridgeZX`](https://github.com/IgnacioMonge/BridgeZX).
Le serveur nécessite GNU Make et `sjasmplus` :

```bash
git submodule update --init vendor/UartZX
make -C server brzx next-poc senders
python3 -m pip install z80==1.2.0
make -C server test
```

(`python3 -m unittest discover -s server/tests -v` reste pris en charge pour
lancer des tests ciblés ; `make -C server test` compile puis exécute toute la
suite en parallèle via `server/run_tests.py`.)

La suite combine des vérifications du code source et l'exécution des binaires
compilés ; si les binaires manquent, ces tests sont ignorés, et s'ils sont
périmés, ils échouent avec `Stale server binaries`. Elle n'émule ni la
temporisation du matériel, ni les interruptions, ni les cartes SD : les tests
automatisés ne remplacent pas un essai sur un vrai Spectrum. Le développement,
les tests et l'empaquetage natif du client sont décrits dans le
[guide du client](client/README.md).

| Chemin | Contenu |
|---|---|
| `client/bridgezx/` | Moteur de transfert, protocole, noms, CRC, mises à jour |
| `client/bridgezx/gui/` | Fenêtre Qt |
| `server/` | Chargeur et binaire Z80 (Classic par défaut) |
| `server/build/next/` | Build Next produit par `make -C server next-poc` |
| `client/tests/`, `server/tests/` | Tests unitaires et garde-fous du code source |

<a id="15-credits"></a>

## Crédits

BridgeZX utilise le protocole de transfert LAIN, créé par
[Alex Nihirash](https://github.com/nihirash/Lain). La police 64 colonnes du
build Next provient de Bow Commander, de Shrek / MB Maniax.

<p align="center">
  <img src="assets/readme/divider.svg" alt="" width="114"><br><br>
  Copyright © 2025–2026 M. Ignacio Monge García · <a href="LICENSE">Licence MIT</a><br>
  <a href="#top">Retour en haut ↑</a>
</p>
