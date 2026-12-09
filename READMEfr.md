<a id="top"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/readme/hero-light.svg">
    <img src="assets/readme/hero-light.svg" alt="BridgeZX 1.3 Round Trip : transferts de fichiers par Wi-Fi entre un ordinateur et un ZX Spectrum, dans les deux sens" width="100%">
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
SD d'un ZX Spectrum : un Classic avec divMMC ou ZX-Uno et un module ESP, ou un
Spectrum Next. Ni câbles ni échange de carte : placez des fichiers dans la file
d'attente de l'ordinateur et ils apparaissent sur le Spectrum, ou choisissez
des fichiers sur le Spectrum et ils arrivent sur l'ordinateur. Côté ordinateur,
une application Qt pour Windows, macOS et Linux, ainsi qu'une ligne de commande
Python ; côté Spectrum, une petite commande dot.

<a id="new-in-120--blazing-star"></a>
<a id="new-in-13--round-trip"></a>

## Nouveautés de la version 1.3 — Round Trip

Le pont fonctionne désormais dans les deux sens. Le Spectrum peut renvoyer des
fichiers et des dossiers entiers vers l'ordinateur, avec le même écran, les
mêmes vérifications et la même fenêtre de bureau.

<p align="center">
  <img src="assets/readme/round-trip.webp" alt="Le client de bureau Qt envoie une file à un Spectrum Next, puis le Next renvoie des fichiers avec .brzxn -send" width="100%">
</p>
<p align="center"><sub>Capture réelle, dans les deux sens, avec le Spectrum en grand et l'expéditeur à gauche : le client de bureau envoie vers un Spectrum Next (émulé), puis le Next renvoie des fichiers avec <code>.brzxn -send</code>.</sub></p>

- **Envoi depuis le Spectrum.** `.brzx -send` sur Classic et `.brzxn -send`
  sur Next ouvrent l'écran BridgeZX avec le tableau des fichiers et les barres
  de progression. Les deux mémorisent le dernier ordinateur : les envois
  suivants n'ont besoin que du fichier ou du dossier.
- **Intégration au navigateur du Next.** Sous NextZXOS 2.07+, ouvrez une fois
  `BRZXMENU.DOT` : le navigateur de fichiers gagne **seNd to PC** pour les
  fichiers et les dossiers, et **Filter...** pour les dossiers (masque de nom,
  avec ou sans sous-dossiers). Le premier envoi demande l'ordinateur et le port
  (6144 par défaut).
- **Dossiers entiers.** Jusqu'à 999 fichiers par envoi, sous-dossiers compris ;
  l'ordinateur recrée l'arborescence. Les dossiers vides, cachés, système ou
  dont le nom commence par un point sont ignorés.
- **Réception confirmée.** Le CRC-16 et un accusé de réception de l'ordinateur
  distinguent les résultats confirmés, rejetés et incertains. Un fichier
  renvoyé ne remplace la copie de l'ordinateur qu'une fois son CRC validé.
- **Une fenêtre, deux sens.** Dans le client Qt, choisissez
  **Receive from Spectrum** puis **Enable reception** ; les fichiers arrivent
  dans Téléchargements/BridgeZX ou dans un dossier mémorisé, et
  **Open folder** les affiche.
- **Plus rapide.** Le Next envoie à 2 Mbauds lorsque l'ESP l'accepte, avec un
  repli à 115200 bauds. Le Classic envoie de gros blocs avec beaucoup moins de
  cycles CPU, et la recherche par masque de fichier est plus rapide sur les
  deux machines.
- **Pilote UART.** Les deux modèles de Spectrum pilotent désormais l'ESP via
  [UartZX](https://github.com/IgnacioMonge/UartZX), notre pilote UART Z80
  partagé pour divMMC/ZX-Uno et Next. Le Next demande le bloc de 2 Kio suivant
  pendant qu'il écrit le bloc courant sur la carte SD, capte la réponse grâce à
  l'interruption de l'UART et mémorise les erreurs de trame et de débordement :
  seul le fichier concerné échoue, et un flux endommagé est rétabli en
  réinitialisant l'ESP. Un Next qui envoie vers l'ordinateur a atteint environ
  96 Kio/s sur du matériel réel.
- **Noms longs sur Classic.** Avec esxDOS 0.9.0 ou plus récent et les noms
  longs activés (`LFN=1`), le Classic conserve les noms longs dans les deux
  sens et affiche `LFN SUPPORTED` au démarrage. Les noms avec des lettres
  accentuées Latin-1 sont envoyés en ASCII (`Ñandú.txt` devient `Nandu.txt`).
  Les versions plus anciennes d'esxDOS gardent les alias 8.3.
- **Mises à jour appariées.** Qt et la CLI installent ensemble le chargeur et
  le binaire par le réseau lorsque le récepteur installé l'accepte.

La liste complète figure dans le [journal des modifications](CHANGELOG.md).

## Points forts

<table>
  <tr>
    <td width="33%" valign="top">
      <h3>⇄ Dans les deux sens</h3>
      Ordinateur → Spectrum depuis la file du bureau, Spectrum → ordinateur
      avec <code>-send</code> ou le navigateur du Next.
    </td>
    <td width="33%" valign="top">
      <h3>▦ Jusqu'à 999 fichiers</h3>
      Une opération, un compteur, une barre de progression, quel que soit le
      nombre de manifestes dont le client a besoin en coulisses.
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
      Le Next conserve les noms longs. Le Classic écrit des alias 8.3, ou des
      noms longs avec esxDOS 0.9.0 et versions ultérieures.
    </td>
    <td width="33%" valign="top">
      <h3>» Rapide là où ça compte</h3>
      UART à 2 Mbauds sur Next, compression automatique des envois vers
      Classic, vitesse en direct et ETA pour toute la file.
    </td>
    <td width="33%" valign="top">
      <h3>↻ Mise à jour automatique</h3>
      Le client de bureau se met à jour lui-même ainsi que le serveur Spectrum,
      en conservant le serveur précédent sous <code>.BAK</code>.
    </td>
  </tr>
</table>

## En action

Tous les écrans ci-dessous sont des captures réelles du build 1.3.0 exécuté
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

## Mise à jour vers 1.3

Installez le client de bureau 1.3.0 et remplacez **les deux fichiers du
Spectrum** — le chargeur et le binaire — sur chaque machine, y compris lors
d'une mise à jour depuis 1.2.x :

- **Classic :** `/BIN/BRZX` et `/BIN/BRZX.BIN` du paquet Classic.
- **Spectrum Next :** `/DOT/BRZXN` et `/DOT/BRZXN.BIN` du paquet Next.
  Si une ancienne installation se trouve dans `/BIN`, supprimez-y `BRZXN`,
  `BRZXN.BIN`, `BRZXN.BAK` et `BRZXN.NEW` après avoir installé la paire dans
  `/DOT`.

**Check Updates** dans Qt installe une paire publiée par le réseau ; la CLI
fait de même avec `bridgezx update --target classic IP` ou
`bridgezx update --target next IP` lorsque le build correspondant se trouve sur
l'ordinateur. Pour une première installation, ou lorsqu'un ancien récepteur
Classic refuse le binaire plus volumineux, copiez la paire sur la carte SD. Le
sélecteur de masques du Next a besoin du chargeur du même build, même si le BIN
est déjà à jour.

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
Spectrum garde un seul compteur, un seul total et une seule barre de
progression. Entre les parties, vous pouvez voir brièvement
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

<a id="8-when-a-file-fails"></a>

### Quand un fichier échoue

Chaque fichier est vérifié après son écriture. Un fichier défectueux est marqué
`FAIL` et supprimé de la carte SD, le reste de la file continue et le résumé
final compte les erreurs. Si vous annulez depuis l'ordinateur ou si le réseau
tombe, le client le signale ; il ne présente jamais un envoi inachevé comme une
réussite.

- **Next :** BREAK annule un transfert en cours. BREAK au repos revient au menu
  NextZXOS et laisse l'ESP à 115200 bauds, pour que les autres commandes dot
  Wi-Fi fonctionnent immédiatement.
- **Classic :** BREAK au repos arrête le serveur de l'ESP et revient au BASIC
  sans toucher à votre programme. Si un gros programme ou un `CLEAR` bas
  atteint la RAM 32128–65280, BREAK y est ignoré ; réinitialisez alors le
  Spectrum.

<a id="10-port-and-destination-folder"></a>
<a id="spectrum-commands"></a>

## Commandes Spectrum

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
  l'écran). `-fast` et `-safe` forcent l'un ou l'autre mode.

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
> BRXQ v3 vérifie la cible de la mise à jour et l'intégrité du binaire, mais
> n'authentifie pas l'expéditeur. N'exécutez le serveur Spectrum que sur un
> réseau local de confiance.

<a id="12-limits"></a>

## Limites

- Au maximum 999 fichiers par envoi et 2 Mio par fichier.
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
python3 -m unittest discover -s server/tests -v
```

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
