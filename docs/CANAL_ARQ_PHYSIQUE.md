# Canal ARQ audio semi-duplex

## Architecture

`canal_audio_arq.py` réutilise les trames HDLC, CPFSK, prétraitement DSP et
ARQ stop-and-wait existants. Une trame est encodée ainsi : porteuse f1,
séquence `10` répétée 16 fois, bits HDLC, garde f1. Le récepteur cherche le
préambule, démodule, valide HDLC/CRC, puis émet un ACK ou NAK dans une fenêtre
audio distincte. Le pair émetteur n'écoute qu'après sa lecture : il n'y a pas
de traitement simultané de sa propre émission.

L'entrée reste ouverte pendant la session. Les lectures sont découpées en
blocs courts (au plus 100 ms) et accumulées dans un tampon borné, assez grand
pour une trame HDLC complète du profil sélectionné. Les fragments sont gardés
jusqu'à validation du SYNC, des fanions et du CRC; seule la portion effectivement
traitée est consommée. Une trame complète est traitée au bloc suivant, sans
attendre la fin d'une fenêtre longue. Le silence n'entraîne pas de NAK; une
trame complète avec CRC/HDLC invalide en entraîne un. Les transmissions
tronquées restent incomplètes et n'obtiennent pas de NAK automatique.

La porteuse f1 est une annonce, pas une donnée : G8 émet au minimum 90
symboles à 7600 Hz (0,3 s), puis le SYNC et la trame. La réception autorise
une annonce prolongée (`--duree` peut l'allonger), mais attend au minimum 68
symboles f1, le SYNC complet, les fanions et le CRC. Tant que la porteuse est
encore en cours, le résultat est `incomplet`/`IDLE` : aucun ACK, NAK ou octet
n'est fabriqué à partir du bruit.

États journalisés : `IDLE`, `TRANSMISSION_I`, `ATTENTE_ACK`, `RECEPTION_I`,
`VALIDATION_CRC`, `EMISSION_ACK`, `EMISSION_NAK`, `RETRANSMISSION`, `TERMINE`
et `ABANDON`. Les temps sont monotones; le timeout et cinq tentatives restent
ceux d'`arq.py` (3 s, 5). Après la dernière trame, le récepteur reste à
l'écoute pendant une garde afin de réacquitter une retransmission causée par
la perte du dernier ACK. Le tableau ARQ sépare émission, bascule, écoute,
traitement, attente résiduelle réellement effectuée, durée monotone totale et
durée simulée. La fenêtre d'écoute qui a déjà attendu trois secondes n'est pas
comptée une seconde fois par l'ARQ; les statistiques d'octets reçus par un pair
distant ne sont pas estimées depuis un récepteur local fictif.

Le fichier est transporté sous la forme `TLM1 + données + SHA-256(32 octets)`
dans les blocs ARQ. Le SHA est donc lui-même transporté par le son. Le fichier
n'est écrit qu'après décompression, tailles et empreinte correctes, avec ouverture
exclusive pour éviter l'écrasement.

## Commandes entre deux PC

Commencer le PC B, puis le PC A. Les index sont des exemples et ne sont jamais
codés dans le programme : vérifier-les par `python recevoir.py --liste-peripheriques`.

```bash
# PC B : écoute, valide, répond par ACK/NAK et reconstruit le fichier
python transfert_audio.py recevoir --profil G8 --protection basic \
  --entree-audio 15 --sortie-audio 13 --dossier-reception recus/ \
  --fenetre 1 --session 120 --garde-fin 5

# PC A : émet puis attend chaque ACK/NAK sonore
python transfert_audio.py envoyer exemple.txt --profil G8 --protection basic \
  --entree-audio 15 --sortie-audio 13 --timeout 3
```

Pour comparer, répéter avec `--protection off` et `--protection advanced`, en
conservant gains, volume, distance, orientation et WAV bruts. Commencer avec
un message court puis 48, 144, 1 Kio et 2 Kio à 25 cm; seulement ensuite
augmenter distance et bruit.

## Audit d'amplitude

Une valeur capturée de 2,168 est un dépassement réel du flux `float32`
Sounddevice : l'acquisition ne la normalise pas. Les WAV PCM entiers sont
normalisés seulement lors de la lecture par `recevoir.py`; les WAV flottants
gardent leur amplitude. Le moyennage stéréo ne peut pas augmenter un pic.
`audio_io.statistiques` conserve donc le maximum brut et signale l'écrêtage;
aucune normalisation après capture ne masque le problème. Réduire gain micro,
volume système ou émission avant un essai matériel.

Une acquisition contenant NaN/Inf est maintenant refusée explicitement avant
le démodulateur. Le serveur tolère une fenêtre invalide, remet son compteur à
zéro dès qu'une acquisition réussit, mais s'arrête après trois échecs
consécutifs. Le message final conserve le détail PortAudio de la dernière
erreur (timeout, overflow, etc.) au lieu de le masquer. Vérifier d'abord
l'entrée seule :

Le flux conserve jusqu'à huit secondes de blocs mono à 48 kHz pendant le
traitement DSP/HDLC. Cette réserve absorbe les calculs ponctuels de
démodulation; un vrai overflow au-delà de cette capacité reste une erreur
explicite, jamais une perte silencieusement acceptée.

```bash
python recevoir.py --micro --duree 1 --device 15 \
  --delai-depart 2 --enregistrement /tmp/test_entree_15.wav --profil G8 --protection off
```

Cette commande doit soit créer un WAV et signaler clairement son amplitude/
écrêtage, soit nommer le problème d'acquisition. Si elle échoue, ne pas lancer
le transfert : vérifier la source sélectionnée et le routage avec
`pactl list short sources`, puis choisir l'index correspondant à la source
microphone réelle (pas un monitor de sortie).

## Validation et limites

Le timeout officiel est de 3 secondes. Une autre valeur ne s'emploie que
comme réglage expérimental explicite (`--experimental-timeout`, alias historique
`--timeout`).

Les tests comprennent des mocks des flux audio, le réassemblage de trames
fragmentées avec décalages aléatoires, ainsi qu'un transfert simulé bout en
bout par modulation/démodulation et blocs. TXT, PNG, ZIP et BIN, les pertes,
NAK, CRC invalide, trame partielle, doublons, adresse incorrecte, abandon et
SHA-256 avant écriture sont couverts. Ils ne prouvent pas la latence
PulseAudio, le routage des périphériques, les échos ou la réussite entre deux
ordinateurs. Aucun essai physique n'est déclaré dans ce dépôt.
