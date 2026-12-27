# Conception du prototype BXB2

[Accueil](../README.md) · [Résultats et limites](essais.md) · [Vue d’ensemble](architecture.svg)

## 1. Connexions du banc

Le STM32F103C8T6 est alimenté par son connecteur USB. Le CH340 reçoit les données. Le câblage décrit correspond au prototype testé. Couper les alimentations avant de modifier le montage.

| Élément | Raccordement côté STM32 | Détail |
|---|---|---|
| Module inertiel | SCL → PB10, SDA → PB11 | Alimentation 3,3 V et GND. I²C logiciel à sorties à drain ouvert, avec résistances de rappel du module |
| W25Q64 | CS → PA4, CLK → PA5, DO → PA6, DI → PA7 | 3,3 V et GND. SPI logiciel, mode 0. DO est la sortie de la mémoire |
| Boutons | PB1 → bouton gauche → GND, PB0 → bouton droit → GND | Entrées avec rappel interne au niveau haut, validation sur trois lectures |
| CH340 | PA9 → RXD, GND → GND | USART1, 9 600 bit/s, 8N1. TXD et broches d’alimentation du CH340 libres |

Le montage testé répond à l’adresse I²C 0x68 et renvoie **0x70** dans WHO_AM_I. L’adresse de bus et la valeur d’identification sont deux informations distinctes. Le programme teste les adresses 0x68 et 0x69, accepte les valeurs 0x68 et 0x70, puis relit la configuration. La référence exacte du composant n’a pas été établie à partir de la seule sérigraphie. L’identifiant JEDEC de la mémoire testée est EF4017.

## 2. Cadence et estimation

Le [démarrage](../firmware/src/boot.c) initialise les segments de données. Le [script de liaison](../firmware/src/f103.ld) réserve 64 Kio de Flash interne et 20 Kio de RAM. Le programme utilise les registres, sans HAL, DMA ni interruption de temporisation.

- HSI nominal de 8 MHz, compteur TIM3 à 1 MHz. Une échéance absolue progresse de 10 000 ticks à chaque tour. La boucle vide progressivement la file UART de 256 octets en attendant l’échéance.
- La carte lit 14 octets à partir de 0x3B. Seules les mesures AY, AZ et GX sont conservées. Les 100 premières lectures servent à estimer le biais GX au repos.
- Le premier angle filtré prend la valeur de l’angle accélérométrique. Ensuite, le calcul utilise le temps écoulé entre deux passages de boucle, en secondes.

```text
angle_acc = atan2(AY, AZ) × 180 / π
vitesse   = (GX − biais_GX) / 131                         [°/s]
roulis    = 0,98 × (roulis_précédent + vitesse × Δt) + 0,02 × angle_acc
```

Le gyroscope suit les changements rapides, mais l’intégration accumule le biais résiduel. L’accéléromètre ramène lentement l’estimation vers la direction de la gravité. Une accélération de translation peut fausser cette référence. Le coefficient 0,98 est un choix de prototype. Le banc est destiné à un roulis d’environ ±80°, sans gestion du passage à ±180°.

## 3. Séquence de capture

| État | Condition et sortie |
|---|---|
| CAL → WARMUP → READY | 100 points de calibration puis 200 points d’historique. Garder la carte immobile au démarrage |
| READY → CAPTURE | Appui bref sur PB1. La capture manuelle ne dépend pas du seuil d’inclinaison |
| READY → LEVEL | Maintenir PB0 environ 1,5 s puis relâcher. Une nouvelle pression longue annule la surveillance |
| LEVEL → ARMED | 100 angles valides consécutifs dans ±25°, étendue ≤ 5°. La moyenne fournit la référence. Abandon après environ 10 s |
| ARMED → CAPTURE | Pendant au plus 60 s, 21 points consécutifs avec un écart ≥ 30° du même côté. Une inversion ou un point invalide interrompt la série |
| CAPTURE → sauvegarde | Garder le point de déclenchement et les 99 suivants. Copier le tampon dans l’ordre chronologique. Vérifier la sauvegarde, puis reprendre à CAL |
| Relecture | Appui bref sur PB0 hors capture. La dernière entrée disponible est envoyée au PC, puis la carte se recalibre |

Pour LEVEL et ARMED, `AY² + AZ² ≥ 8192²` correspond à une projection YZ d’au moins 0,5 g. Quand elle est petite, un faible bruit peut fortement déplacer l’angle calculé. Dans [tilt.h](../firmware/src/tilt.h), 21 points représentent **20 intervalles**, soit 200 ms à la cadence nominale.

Le [tampon circulaire](../firmware/src/main.c) contient 300 structures de 10 octets. L’indice d’écriture suivant désigne le point le plus ancien après capture. Deux tableaux de 3 000 octets séparent l’historique de travail et l’événement figé. Les indices 0 à 199 précèdent le déclenchement. L’indice 200 est l’origine, le dernier correspond à +990 ms. Le CSV reconstruit le temps nominal par `(i − 200) × 10 ms`.

## 4. Format persistant

Les 16 derniers secteurs de la W25Q64 couvrent 0x7F0000 à 0x7FFFFF. Chaque secteur de 4 096 octets contient un événement. Les entiers sont enregistrés en ordre petit-boutiste.

| Décalage | Taille | Signification |
|---|---:|---|
| 0x00 | 4 | Signature ASCII BXB2, soit 0x32425842 |
| 0x04 | 4 | Longueur du contenu, 3 000 octets |
| 0x08 | 4 | CRC32 du contenu |
| 0x0C | 4 | Complément bit à bit du CRC32 du contenu |
| 0x10 | 4 | Zéro pour le bouton. Sinon 0x5431 dans les 16 bits hauts et référence signée en centièmes de degré dans les 16 bits bas |
| 0x14 | 4 | CRC32 des 20 premiers octets de l’en-tête |
| 0x100 | 3 000 | 300 × cinq entiers int16 signés, dans l’ordre AY, AZ, GX, angle accélérométrique, roulis filtré |

1. Chercher un secteur entièrement vierge après la dernière entrée valide. Aucun effacement ni retour en début de mémoire.
2. Écrire les données en 11 pages de 256 octets puis 184 octets. Relire et comparer chaque portion.
3. Écrire l’en-tête en dernier, relire l’ensemble et valider les CRC32. Le polynôme réfléchi utilisé vaut 0xEDB88320.
4. Au démarrage, parcourir les 16 secteurs et retenir le dernier valide. Le lecteur accepte aussi les en-têtes BXB1 de 16 et 24 octets. Un secteur partiellement utilisé peut réduire le nombre de places disponibles.
5. En cas d’échec de sauvegarde, `SAVE,RAM_ONLY` signale que la dernière capture est disponible en mémoire volatile. L’exporter avant toute nouvelle capture ou coupure. Seule la dernière entrée est accessible par bouton.

## 5. Sortie série et diagnostic

| Message | Interprétation |
|---|---|
| `S,70,EF4017,READY,3,-272,-266` | Identifiants, état, nombre d’entrées valides, deux angles en centièmes de degré. Environ deux messages par seconde en régime stable |
| `ARM,z` puis éventuellement `TILT,z` | Référence lors de l’armement puis avant la relecture d’un événement automatique |
| `PERF,n,min,max,sum,late_max,read_max` | Fenêtre de 500 intervalles réussis, durées en µs. Les deux derniers champs sont le retard maximal et le temps maximal de lecture du capteur |
| `SAVE,OK` | Écriture et relecture validées |
| `BEGIN,FLASH,300,200` ou `BEGIN,RAM,300,200` | Origine, nombre de points et indice de déclenchement |
| `F,i,ay,az,gx,acc,roll` puis `END,300` | 300 lignes ordonnées. Les angles sont en centièmes de degré, les trois axes sont bruts |
| `FAULT,I2C` ou `FAULT,YZ_ZERO` puis `ERR,IMU_READ` | Échec de lecture ou deux axes YZ simultanément nuls. Abandon de la capture courante et nouvelle initialisation |
| `ERR,TIMING` | Retard d’au moins 1 ms au contrôle de l’échéance. Redémarrage de l’acquisition |

La Flash est protégée par des contrôles de cohérence. L’export série utilise du texte avec contrôle des indices, sans CRC de transport. Les comparaisons avant/après fournissent une vérification supplémentaire. À 9 600 bit/s, la relecture prend plusieurs secondes. Une seconde capture simultanée serait perdue. Un double tampon et un transfert asynchrone seraient à étudier pour supprimer cette interruption.
