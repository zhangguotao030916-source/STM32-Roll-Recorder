# Enregistreur de roulis sur STM32

Ce système embarqué enregistre le roulis à 100 Hz sur une fenêtre de trois secondes. Un tampon circulaire conserve les deux secondes précédant le déclenchement. Les mesures sont sauvegardées en mémoire Flash puis relues sur PC par liaison série.

**STM32F103C8T6 · C sans RTOS · I²C et SPI par GPIO · Flash W25Q64 · UART · Python**

[Architecture](docs/architecture.svg) · [Conception et protocole](docs/technique.md) · [Essais](docs/essais.md) · [中文导读](docs/guide-zh.md)

![Essai automatique. À l’indice 200, le roulis atteint −35,45° pour une référence de −0,80°.](docs/replay.png)

## Relecture des essais sur carte

Téléchargez le dépôt et ouvrez [Relecture_STM32.html](demo/Relecture_STM32.html) dans un navigateur. Le fichier fonctionne hors ligne, en français et en chinois. Sur GitHub, le lien affiche le code source. Utilisez **Download raw file** pour récupérer le fichier seul.

Sélectionnez **02 Inclinaison** et déplacez le curseur de l’indice 179 à 200. L’écart par rapport à la référence passe de 29,86° à 34,65° en valeur absolue. La zone grisée couvre les 21 échantillons consécutifs qui valident le déclenchement. Les onglets **01** et **03** montrent les deux captures manuelles. Les trois jeux de données sont exportables en CSV.

## Résultats de validation

| Essai | Résultat observé | Périmètre |
|---|---|---|
| Persistance après redémarrage | 300/300 échantillons identiques pour chacun des trois événements | Coupure après écriture. Deux essais antérieurs et un essai BXB2 |
| Période de lecture | De 9 992 à 10 008 µs sur 7 000 intervalles | BXB2, même horloge TIM3 pour le pilotage et la mesure |
| Dispersion au repos | Écart-type de 0,1693° à 0,0504° sur 600 messages | Série de cinq minutes, carte inclinée et immobile, angle réel inconnu |
| Interruption d’écriture simulée | Retour à la dernière entrée complète dans les 28 cas simulés | Sous-ensemble de 44 tests sur émulateur ARM |

## Architecture

![Chaîne de mesure, de capture et de relecture](docs/architecture.svg)

La validation d’une entrée repose sur la vérification des données et de leur en-tête. Une coupure simulée juste après le 16ᵉ octet de l’en-tête pouvait faire passer un événement automatique partiel pour une ancienne capture manuelle. Le format BXB2 impose un en-tête de 24 octets et vérifie son CRC32. [Voir le cas de régression](docs/essais.md#la-coupure-au-3016e-octet).

## Compilation et vérification

Depuis la racine, avec Python 3.10 ou plus récent. La première commande utilise uniquement la bibliothèque standard.

```sh
python verify.py
```

| Commande | Fonction | Prérequis supplémentaires |
|---|---|---|
| `python verify.py --rebuild` | Régénérer la page hors ligne à partir des données et du modèle | Aucun |
| `python firmware/compile.py` | Compiler le firmware dans `firmware/build/`, sans le programmer | Arm GNU Toolchain avec newlib |
| `python tests/recovery.py` | Injecter des défauts dans l’application ARM | Même compilateur et Unicorn |
| `python tests/test_host.py` | Tester le récepteur et l’interface avec un port simulé | pySerial, Tk et un bureau graphique |
| `python host/desk.py` | Ouvrir le moniteur en chinois, d’abord sur les données historiques | Tk et pySerial pour la connexion |
| `python host/monitor.py COM8` | Recevoir le flux et exporter la dernière capture | pySerial, carte branchée, port à adapter |

Dépendances facultatives : `python -m pip install -r requirements.txt`. Le compilateur `arm-none-eabi-gcc` peut être placé dans le PATH. Sous Windows, les scripts recherchent aussi l’installation STM32Cube locale.

**Organisation du code** — [périphériques](firmware/src/board.h) → [boucle principale, filtre et stockage](firmware/src/main.c) → [détection](firmware/src/tilt.h) → [récepteur](host/monitor.py). Les [données originales](data/) permettent de contrôler les résultats sans matériel.

Ce prototype de banc fonctionne en acquisition discontinue. Il suspend la mesure pendant l’écriture et la relecture. Le mode automatique s’arme sur demande. Aucun usage de sécurité ni aucune précision angulaire absolue ne sont revendiqués.
