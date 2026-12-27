# Essais sur carte et injection de défauts

[Accueil](../README.md) · [Conception](technique.md) · [Script de vérification](../verify.py)

## Trois événements sur carte

Les coupures d’alimentation sont intervenues **après** la sauvegarde. Chaque lien pointe vers 300 lignes. Les cinq mesures, l’indice et le temps nominal sont comparés, ainsi que les octets des deux exports CSV. Les traces UART sont recoupées avec les champs des CSV.

| Essai | Origine avant coupure | Relecture après coupure | Résultat |
|---|---|---|---|
| 01 · bouton, version initiale | [UART](../data/20261226_223953_217970_FLASH.csv) | [UART](../data/20261226_224653_965814_FLASH.csv) | 300/300 |
| 02 · inclinaison, avant BXB2 | [Mémoire lue par SWD](../data/20261226_230456_632214_SWD.csv) | [UART](../data/20261226_231007_944222_FLASH.csv) | 300/300 |
| 03 · bouton, BXB2 | [UART](../data/20261227_175529_748137_manual_before.csv) | [UART](../data/20261227_175858_993942_manual_after.csv) | 300/300 |

**Essai 02** — Référence −0,80°. À l’indice 179, le roulis vaut −30,66° et l’écart vaut −29,86°. À l’indice 180, l’écart atteint −30,14°. Les 21 points de 180 à 200 restent du même côté avec une projection YZ d’au moins 0,838 g. Le déclenchement est confirmé à −35,45°, soit −34,65° relativement à la référence.

Une erreur `ERR,IMU_READ` figure dans la [trace de redémarrage](../data/20261226_230936_038432_cold_uart.txt). La carte a repris son fonctionnement. La cause reste inconnue. Une [autre observation](../data/20261227_142500_677248_watch180.txt) contient 360 messages READY sans erreur en trois minutes.

**Essai 03** — La projection YZ reste sous 0,5 g. Le bouton permet de tester la persistance dans cette orientation. Cet essai ne valide ni le seuil automatique BXB2 sur carte ni la justesse de l’angle. Les trois événements sont des cas observés, sans estimation d’un taux de fiabilité.

## Dispersion au repos

[600 messages READY sur cinq minutes](../data/20261227_145628_723242_watch300.txt), antérieurs à BXB2. Sur ce montage incliné et immobile, l’écart-type de population du roulis filtré vaut 0,0504°, contre 0,1693° avec l’accéléromètre seul. La baisse de 70,2 % est calculée avant arrondi par `100 × (1 − σ_filtré / σ_acc)`. Les moyennes diffèrent de −1,105°. La série est transmise à environ 2 Hz. Elle ne contient pas les 30 000 échantillons internes.

Avec BXB2, cinq séquences complémentaires ont été exploitées à raison de 60 états READY après exclusion des dix premiers. L’ordre réel de manipulation prime sur les lettres des fichiers.

| Début | Moyenne du roulis | Écart-type | Interprétation |
|---|---:|---:|---|
| [18 h 31](../data/20261227_183148_011982_pose_A.csv) | −2,66° | 0,019° | Orientation initiale |
| [18 h 33](../data/20261227_183332_522923_pose_B.csv) | −2,80° | 0,009° | Toujours dans le sens initial |
| [18 h 35](../data/20261227_183527_904315_pose_B.csv) | −178,41° | 0,066° | Hors domaine, exclue |
| [18 h 36](../data/20261227_183646_775362_pose_opposite.csv) | −1,42° | 6,673° | En mouvement, exclue |
| [18 h 37](../data/20261227_183725_342830_pose_supported.csv) | −5,06° | 0,039° | Demi-tour dans le plan, maintien au doigt |

Limites de sélection : ±80° sur les deux angles, étendue ≤ 1° sur le roulis et ≤ 3° sur l’angle accélérométrique. Le support et la pression ont changé. Aucune correction du zéro n’a été déduite. Pour mesurer la justesse, il faudrait fixer le capteur sur un support reproductible et utiliser une référence angulaire indépendante.

## Cadence BXB2

Le [tableau TIM3](../data/20261227_BXB2_TIM3.csv) distingue le test RAM, le contrôle initial et la série prolongée `soak`. Seule cette dernière est utilisée ici. Sur 14 fenêtres de 500 intervalles entre débuts de lecture, la moyenne est de 9 999,9999 µs, les extrêmes de 9 992 et 10 008 µs. Le retard maximal observé est de 27 µs et la lecture la plus longue de 5 928 µs. TIM3 cadence et mesure les lectures. Une référence externe serait nécessaire pour vérifier la fréquence absolue.

## La coupure au 3016e octet

Le lecteur BXB1 savait interpréter un en-tête historique de 16 octets suivi de huit octets vierges. Si une écriture automatique de 3 000 octets de mesures et 24 octets d’en-tête s’arrêtait à **3 000 + 16**, cette même configuration pouvait apparaître. Les mesures étaient présentes, mais le type et la référence manquaient.

BXB2 possède sa propre signature et exige la validation des 24 octets. Le [test de régression](../tests/recovery.py) compile l’application avec [des périphériques simulés](../tests/board.h) et exécute le code ARM sous Unicorn. La Flash simulée conserve exactement le préfixe écrit au moment de la coupure.

| Groupe | Cas validés | Critère |
|---|---:|---|
| Compatibilité BXB1 | 2 | Lecture des deux formats antérieurs |
| Altération d’un bit | 9 | Rejet de l’entrée corrompue et récupération de la précédente |
| Défaut ponctuel IMU | 4 | Diagnostic différencié et reprise sans événement incomplet |
| Écriture interrompue | 28 | 5 positions dans les données ou à leur fin et 23 dans l’en-tête. Retour à l’événement précédent |
| Écriture complète | 1 | À 3 024 octets, nouvelle entrée automatique lisible |

Les 44 scénarios sont déterministes. Le modèle ne simule ni chute de tension analogique, ni états intermédiaires des cellules, ni signaux physiques des bus.

## Identification du firmware

Compilation locale avec Arm GNU Toolchain 14.3.1+st.2, options dans [compile.py](../firmware/compile.py). Le fichier binaire reconstruit de 7 216 octets est identique à l’image BXB2 du banc. Une autre chaîne de compilation peut modifier cette empreinte.

```text
SHA-256 main.c        28f334ff82393d98c111fa95ec69cf3ca9744d3766cd69e2b817e5fddee3c3a3
SHA-256 blackbox.bin  eb02cbd772550851729f556fb457d2bdd69c2b500d7783e0394aa4561ae8557b
```
