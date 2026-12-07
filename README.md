# RFPlayer NG

Intégration Home Assistant pour le **RFPlayer RFP1000** (Ziblue / GCE Electronics), la clé USB radio 433/868 MHz.

Ce qui est géré :

- **Chacon/DIO (433 MHz)** : prises, modules et variateurs pilotés ; télécommandes et interrupteurs muraux ; détecteurs d'ouverture ou de mouvement ;
- **Edisio (868 MHz)** : modules et éclairages pilotés ;
- **Oregon Scientific** : sondes de température et d'humidité, avec l'alerte de pile faible ;
- tout se configure depuis l'interface de Home Assistant, sans YAML.

## Installation

1. Dans Home Assistant : **Paramètres → Marketplace**, menu en haut à droite, **Ajouter depuis un lien**, puis colle `https://github.com/edshot45-ha/ha-rfplayer`.
2. Installe **RFPlayer NG** et redémarre Home Assistant.
3. **Paramètres → Appareils et services → Ajouter une intégration → RFPlayer NG**, puis choisis le port série du RFPlayer.

L'intégration vérifie que c'est bien un RFPlayer qui répond (commande `HELLO`) avant de l'ajouter.

## Ajouter des appareils

Sur la carte de l'intégration RFPlayer NG, utilise le bouton d'ajout qui correspond : appareil piloté, télécommande, détecteur ou sonde Oregon.

Le capteur **Dernière trame reçue** du RFPlayer affiche tout ce qu'il capte (par exemple `CHACON 1544005257 ON` ou `OREGON 19713 +21.4°C`) : c'est là qu'on lit l'identifiant d'une télécommande, d'un détecteur ou d'une sonde.

### Appareil piloté (Chacon/DIO ou Edisio)

- **Protocole** : Chacon/DIO ou Edisio.
- **Adresse** : de `A1` à `P16` (ou de `0` à `255`). L'adresse radio réellement émise est calculée par le RFPlayer à partir de cette adresse et de son identifiant interne : avec le **même RFPlayer et la même adresse qu'avant** (Jeedom par exemple), tes modules restent appairés.
- **Type** : prise ou module marche/arrêt, éclairage marche/arrêt, ou éclairage avec variateur (Chacon/DIO uniquement).
- **Nouveau module** : choisis une adresse libre, mets le module en mode appairage (en général : le brancher ou appuyer sur son bouton), puis appuie sur le bouton **Appairer** de l'appareil dans Home Assistant.

Les modules pilotés ne renvoient pas leur état : Home Assistant affiche le dernier ordre envoyé (état « supposé »), qui est conservé après un redémarrage.

### Télécommande ou interrupteur mural

1. Appuie sur un bouton de la télécommande près du RFPlayer.
2. Lis son identifiant dans le capteur **Dernière trame reçue** du RFPlayer (par exemple `CHACON 146139014 ON`).
3. Ajoute la télécommande avec cet identifiant. Elle apparaît comme une entité **événement** (Marche, Arrêt, Tout allumer, Tout éteindre), utilisable dans les automatisations.

### Détecteur Chacon/DIO

Choisis le type (porte, fenêtre, porte de garage, mouvement…) et saisis l'identifiant reçu. Un identifiant noté en hexadécimal (comme dans Jeedom) se saisit avec le préfixe `0x`, par exemple `0x5c07a689`. Le détecteur passe à « ouvert » sur la trame ON et à « fermé » sur la trame OFF.

### Sonde Oregon

Saisis l'identifiant affiché dans **Dernière trame reçue** (par exemple `19713`). Il regroupe l'adresse et le canal de la sonde ; l'adresse change quand on remplace les piles : il suffit alors de modifier la sonde avec le nouvel identifiant. La sonde fournit la température, l'humidité, la pile faible et le niveau du signal (désactivé par défaut).

### Appareil appris (Parrot)

Le mode Parrot copie la trame d'une télécommande que l'intégration ne sait pas décoder (portail, store, prise d'une autre marque, détecteur…), puis la rejoue.

1. Ajoute un **appareil appris (Parrot)** et choisis son type :
   - **Appareil marche/arrêt** : un interrupteur qui rejoue la trame ON ou OFF, avec les boutons *Apprendre ON* et *Apprendre OFF*.
   - **Commande unique** (portail, sonnette…) : un bouton qui rejoue la trame, avec un bouton *Apprendre*.
   - **Détecteur** : un capteur qui passe à « activé » quand le RFPlayer reconnaît la trame ON, et à « désactivé » sur la trame OFF.
2. Appuie sur le bouton d'apprentissage : le RFPlayer écoute pendant 2 minutes au plus.
3. Tiens la télécommande d'origine à 2-3 m et appuie plusieurs fois sur sa touche. Le dongle clignote en bleu, puis passe au rose si la trame est apprise, au rouge si la capture est mauvaise (rapproche-toi alors un peu et recommence).

Les adresses vont de A1 à O16 (P1 à P16 sont réservées). Seules les adresses **A1 à B16** sont aussi reconnues en réception : obligatoires pour un détecteur, et pour un appareil marche/arrêt elles permettent de suivre les appuis faits avec la télécommande d'origine. Les trames apprises sont gardées dans le dongle, même débranché.

L'action `rfplayer_ng.parrot_learn` (adresse, entrée ON ou OFF, mémo) lance aussi un apprentissage sans créer d'appareil.

## Pour les automatisations

- Chaque trame radio décodée, quel que soit le protocole, déclenche l'événement `rfplayer_ng_frame` avec `protocol`, `id`, `action`, `rf_level` et le détail `infos`.
- L'action `rfplayer_ng.send_command` envoie une commande brute au RFPlayer (sans le préfixe `ZIA++`), par exemple `ON CHACON ID 3` ou `ALL_OFF CHACON ID 0`.

## Remarques

- Au démarrage, l'intégration active la réception des trames au format JSON (`FORMAT JSON`). Comme le prévoit le RFPlayer, cela coupe sa fonction répéteur tant qu'il est piloté par Home Assistant.
- En cas de débranchement du RFPlayer, l'intégration retente la connexion automatiquement.
- Journaux détaillés : active le débogage sur la carte de l'intégration, ou ajoute `custom_components.rfplayer_ng: debug` dans `logger`.

## Développement

```bash
pip install pytest-homeassistant-custom-component pyserial-asyncio-fast
python -m pytest
```

Les tests simulent un RFPlayer sur un faux port série.
