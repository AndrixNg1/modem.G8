# Rapport général de suivi — Projet Modem acoustique G8

**Université :** Université Nouveaux Horizons  
**Cours :** Télématique L3  
**Enseignant :** Ass. Nathan MBAYO  
**Année académique :** 2026–2027  
**Groupe :** G8  
**Projet :** Modem acoustique  
**Dernière actualisation :** 30 novembre 2026<br>
**Branche Git actuelle :** `feature/noise-protection`<br>
**Commit de base vérifié :** `28012ac` — `feat: module 3 phase 2 ARQ FSK et mesures AWGN`. Les corrections et la phase 3 décrites ci-dessous sont des modifications locales non encore commitées.

## Objectif

Transmettre un fichier entre deux ordinateurs exclusivement par un canal sonore, puis vérifier que le fichier reçu est strictement identique à l'original. Le critère final est l'identité octet par octet et l'égalité des empreintes SHA-256.

## Table des matières

1. [État général](#1-etat-general)
2. [Architecture](#2-architecture-generale)
3. [Configuration G8 et profils](#3-configuration-g8-et-profils)
4. [Historique chronologique](#4-historique-chronologique)
5. [Module 1 — Préparer les données](#5-module-1--preparer-les-donnees)
6. [Module 2 — Moduler et transmettre par le son](#6-module-2--moduler-et-transmettre-par-le-son)
7. [Module 3 — Fiabiliser, accélérer et valider](#7-module-3--fiabiliser-accelerer-et-valider)
8. [Registre des erreurs](#8-registre-general-des-erreurs-et-solutions)
9. [Évolution des tests](#9-evolution-des-tests-unitaires)
10. [Inventaire des fichiers](#10-inventaire-des-fichiers)
11. [Mesures et preuves](#11-inventaire-des-mesures-et-preuves-experimentales)
12. [Synthèse des performances](#12-tableau-general-de-synthese-des-performances)
13. [Conformité académique](#13-suivi-des-exigences-du-professeur)
14. [Tableau de bord](#14-tableau-de-bord-davancement)
15. [Travail restant](#15-liste-detaillee-du-travail-restant)
16. [Commandes](#16-commandes-generales-du-projet)
17. [Décisions techniques](#17-registre-des-decisions-techniques)
18. [Risques](#18-risques-et-limitations)
19. [Journal des mises à jour](#19-regles-dactualisation-et-journal)
20. [Reprise du projet](#20-reprendre-le-projet-a-partir-de-letat-actuel)
21. [Conclusion](#21-conclusion)

## 1. État général

| Élément | État vérifié |
|---|---|
| Développement | **PARTIELLEMENT TERMINÉ** |
| Module 1 numérique | **TERMINÉ** dans son périmètre local, sans validation officielle |
| Module 2 | **PARTIELLEMENT TERMINÉ** : émission/démodulation/simulation disponibles; canal physique non stable ni validé |
| Module 3 | **PARTIELLEMENT TERMINÉ** : ARQ/FSK et transfert complet de fichiers simulés; canal ARQ audio physique restant |
| Résultat historique avant audit de stabilisation | 126 tests réussis, 0 échec, 0 erreur, 74,013 s |
| Audit G8 initial avant corrections | 139 tests exécutés : 136 réussis, 3 échecs de conformité, 69,204 s |
| État du code après stabilisation | 155 tests `unittest` réussis; 155 tests et 32 sous-tests `pytest` réussis; zéro échec |
| Validation enseignant | J1–J7 non déclarés acquis sans preuve réelle |

### Protection contre les bruits extérieurs — 27 novembre 2026

Une couche DSP unique `protection_signal.py` a été ajoutée sans changement des
fréquences, débits, trames HDLC, CRC ou ARQ. Elle centralise le retrait DC, les
filtres Butterworth SOS par profil, l'estimation explicite du bruit, la mesure
S/B, les clics/saturations et la confiance I/Q. Les modes comparables sont
`off`, `basic` et `advanced`; aucune compensation de fréquence non validée ni
annulation d'écho n'est activée. Une campagne AWGN de 20 essais/niveau montre
un TEB à -12 dB de 0,05813 (`off`) et 0,04313 (`basic`/`advanced`). Voir
[l'optimisation détaillée](OPTIMISATION_PROTECTION_SIGNAL.md), le CSV et le
graphique associés. Ces résultats sont des simulations, jamais des essais
physiques.

La phase 2 ajoute un simulateur de perturbations acoustiques, un enregistreur
optionnel de bruit ambiant réel à 48 kHz et une campagne rapide appariée des
trois profils. Une faiblesse de faux préambule sur bruit passe-bande a été
mesurée puis réduite par une validation de cohérence et de contraste I/Q dans
la synchronisation. Les mesures physiques, retransmissions ARQ audio et débit
utile physique restent non réalisés et ne sont pas déclarés acquis.

La phase 3 a reproduit les faux préambules synthétiques, identifié une
coïncidence de bruit étroit après passe-bande, puis relevé le contraste I/Q de
2 à 3 sans modifier les profils ni le protocole. Une campagne de 100 captures
sans transmission par profil donne 0 faux préambule sur les trois modes (900
analyses). C'est une validation logicielle brève, non une mesure physique.
`analyser_capture_physique.py` compare désormais une capture WAV réelle avec
référence post-décodage seulement. À la fin de cette phase, le canal ARQ audio
semi-duplex n'était pas encore implémenté; sa mise en œuvre logicielle est
décrite dans la phase 4 ci-dessous. Aucune transmission physique ACK/NAK ni
vérification SHA-256 sur l'air n'est revendiquée.

La phase 4 introduit `canal_audio_arq.py` et `transfert_audio.py` : une
machine semi-duplex transmet désormais I, ACK et NAK par les primitives audio,
avec protection DSP sélectionnable et SHA-256 transporté dans la charge utile.
La valeur d'acquisition 2,168 est traitée comme saturation réelle de float32,
jamais normalisée silencieusement. Les tests utilisent des mocks; une
validation sur deux PC reste à exécuter et consigner.

### Corrections de réception et introduction de la FEC — 30 novembre 2026

La détection n'accepte plus un verrouillage sur la seule transition porteuse
f1 → start f0 : le motif complet de synchronisation de 32 bits est corrélé,
avec au plus deux décisions discordantes et un score minimal de 0,20. La
période est estimée dans ±4 % autour de la valeur nominale. Si plusieurs
décalages donnent un score voisin, le récepteur retient celui qui est le plus
proche de l'estimation de porteuse. Cela évite le décalage de phase constaté
notamment avec Bell 103 sans changer aucun profil.
Pour les trames protégées, la longueur annoncée permet d'arrêter la lecture à
la fin exacte; la garde de silence évite aussi de prendre les échos de fin pour
des caractères supplémentaires. Une trame réellement tronquée reste signalée.

La protection FEC est introduite pour le format de message audio autonome :
chaque octet du corps (MAGIC, version, longueur, charge et CRC-16) est encodé
en Hamming(12,8), puis transmis en 8N1. Le décodeur ignore les quatre bits de
remplissage du conteneur de 16 bits, corrige au plus une erreur par mot et
laisse le CRC rejeter les erreurs résiduelles. La longueur sur le fil est
calculée depuis l'en-tête décodé.

La FEC n'est pas ajoutée au protocole officiel TLM-HDLC/ARQ : `construire_trame`
et `CanalFSK` gardent leur structure et leur CRC, sans appel au code Hamming.
Le transfert audio ARQ conserve lui aussi HDLC/CRC et ARQ sans Hamming;
`transfert_audio.py` ajoute toutefois l'empreinte SHA-256 de 32 octets à la
charge TLM1, puis la vérifie après reconstruction. Le transfert ARQ/FSK simulé
compare également les empreintes après reconstruction. Ces implémentations ne
constituent pas une validation physique.

`signal_message(..., fec="off")` et `--fec off` conservent le format historique
8N1 sans encapsulation Hamming; c'est le mode par défaut. `fec="hamming"` et
`--fec hamming` activent explicitement le format renforcé. Les options
`--protection off|basic|advanced` règlent séparément le DSP. Le protocole
TLM-HDLC/ARQ reste hors de cette FEC. Les fréquences G8 officielles restent
**7400/7600 Hz**.

Pour l'audio, `device=None` choisit les entrées/sorties nommées `default
source` / `default sink` si PortAudio les expose, sinon laisse le choix au
périphérique par défaut PortAudio. Un index explicite obsolète, tel que 12,
n'est pas remplacé silencieusement : l'erreur est remontée avec le rôle,
l'index et le détail `Error querying device 12`. La liste effective reste
consultable avec `--liste-peripheriques`. Aucun résultat physique n'est ajouté
par ces corrections.

> Une simulation est une prédiction ou une mesure numérique. Elle ne constitue pas un essai physique ni une validation officielle.

### Analyse des captures microphone G8 — synchronisation et FEC

Les captures `test_final_g8.wav` et `test_final_g8_fec.wav` sont restées
inchangées. Elles contiennent chacune 720 000 échantillons à 48 kHz (15 s).
Les crêtes globales mesurées sont 0,138079 et 0,166185; elles ne sont pas
écrêtées selon l'inspection initiale, mais incluent des transitoires et ne
représentent pas le niveau utile de la trame.

| Capture | Avant corrélation temporelle complète | Après corrélation complète |
|---|---|---|
| Sans FEC | Le verrouillage était instable et le décodage 8N1 échouait. | `off` ne trouve pas la porteuse; `basic` et `advanced` valident le SYNC avec 2/32 désaccords, période estimée 159,2 échantillons, puis rejettent le tramage à partir du caractère 3. |
| Hamming | La recherche à cadence fixe échouait avant le start après la porteuse f1. | `off` ne trouve pas la porteuse; `basic` et `advanced` valident le SYNC avec 0/32 désaccord, période estimée 161,7 échantillons, puis rejettent le stop 8N1 du caractère 34. |

La recherche balaie ±4 périodes autour du candidat de porteuse et estime la
période entre 96 % et 104 % de la valeur nominale. Elle autorise au plus deux
décisions SYNC discordantes, avec un score normalisé minimal de 0,20. Ces
tolérances ne dispensent jamais du contrôle 8N1, Hamming ou CRC. L'estimation
locale antérieure de 154–166 échantillons ne prouve pas une dérive réelle de
l'horloge d'émission.

Sur la fenêtre filtrée `basic` de 3,05 à 3,25 s, les puissances estimées à
7400/7600 Hz valent respectivement `1,2505×10⁻¹¹`/`4,8582×10⁻⁸` pour la
capture sans FEC et `1,6969×10⁻¹²`/`1,7478×10⁻⁷` pour la capture Hamming. Le
pic dans 7500–7700 Hz se trouve à 7600,5 et 7600,0 Hz. Comme cette fenêtre est
la pré-porteuse f1, la puissance à 7400 Hz est au plancher et ne mesure pas
l'atténuation relative des deux tons. Le rapport du pic tonal au plus grand
pic latéral dans 7700–8000 Hz est 30,32 et 42,38 dB selon cette méthode; ce
sont des rapports spectraux locaux, pas un S/B acoustique calibré.

Le passe-bande G8 7000–8000 Hz a un écart de gain inférieur à 0,00003 dB entre
7400 et 7600 Hz. `sosfiltfilt`, utilisé sur les WAV, n'ajoute pas de retard de
phase net; le chemin causal `sosfilt` a environ 0,84 ms de retard de groupe
autour des tons. `advanced` supprime 4 impulsions sur le WAV sans FEC et 6 sur
le WAV Hamming, sans changer le résultat par rapport à `basic`. Les mesures
disponibles ne justifient pas d'égalisation f0/f1.

Le corps Hamming capturé déclare 10 octets utiles : `2 × (7 + 10) = 34`
octets protégés sur le fil, soit 340 symboles 8N1. Avec les 90 bits
d'annonce et les 32 bits SYNC, cela représente 462 bits, 73 920 échantillons
et 1,54 s à 48 kHz. Hamming corrige les données des octets, pas les start/stop
8N1; le dernier stop invalide impose donc le rejet. Des tests sur des messages
variés vérifient en parallèle que `fec="off"` conserve le format historique
et que chaque bit émis correspond à 160 échantillons.

Les captures restent rejetées après l'amélioration de synchronisation. Ces
résultats numériques ne constituent ni une réception complète ni une
validation acoustique.

### Audit et stabilisation de conformité G8 — 30 novembre 2026

L'audit complet demandé est consigné dans
[AUDIT_CONFORMITE_G8.md](AUDIT_CONFORMITE_G8.md). Le premier passage a identifié
trois écarts: bande théorique de 1000 Hz, plafond ARQ surchargeable et FEC non
désactivable. Les corrections de code sont maintenant appliquées: bande
théorique à 800 Hz, tentatives limitées à cinq (une autorisée) et FEC `off`
par défaut avec choix explicite `hamming`. Le profil et les fréquences G8 ne
sont pas modifiés. Le même travail ajoute le réassemblage des trames audio
entre blocs, les flux Sounddevice contrôlés et des essais e2e locaux. Ces
vérifications restent logicielles/simulées; aucune transmission physique n'est
certifiée.

## 2. Architecture générale

```mermaid
flowchart LR
    SRC[Fichier original] --> COD[Codage source]
    COD --> CMP[Compression zlib]
    CMP --> SPL[Découpage en blocs de 48 octets]
    SPL --> HDLC[Trames TLM-HDLC]
    HDLC --> CRC[CRC-16/CCITT-FALSE]
    CRC --> ARQ[ARQ stop-and-wait]
    ARQ --> MOD[Modulation CPFSK]
    MOD --> AIR[Canal sonore]
    AIR --> DEM[Démodulation par énergies]
    DEM --> VAL[Validation CRC]
    VAL --> RECON[Reconstruction]
    RECON --> DEC[Décompression]
    DEC --> RECU[Fichier reçu]
    RECU --> SHA[Vérification SHA-256]

    DEM -.->|ACK/NAK sonore| ARQ
```

- **Codage source :** lecture binaire, entête TLM1 et nom UTF-8.
- **Compression :** zlib; chaque fichier décide si les données compressées sont utilisées.
- **Découpage :** blocs de 48 octets conformément à `N=48`.
- **TLM-HDLC :** adresse, contrôle, longueur, données, CRC, fanions, stuffing local.
- **CRC :** contrôle CRC-16/CCITT-FALSE avant remise au récepteur ARQ.
- **ARQ :** N(S)/N(R), ACK/NAK, temporisation et retransmission.
- **CPFSK :** phase continue. Les messages du module 2 utilisent annonce porteuse et 8N1 ; le canal ARQ simulé transporte directement les bits HDLC avec stuffing et sa synchronisation provisoire.
- **Démodulation :** corrélations I/Q à f0/f1. Synchronisation/extraction 8N1 pour les messages ; alignement connu et extraction HDLC dans la simulation ARQ.
- **Reconstruction :** assemblage des charges utiles dans l'ordre, en ignorant les doublons.
- **Décompression :** restauration uniquement si l'en-tête indique la compression.
- **SHA-256 :** comparaison finale entre empreinte originale et reçue.

Dans la chaîne simulée, I, ACK et NAK traversent le canal FSK. Le code
`canal_audio_arq.py`/`transfert_audio.py` implémente aussi l'échange audio
semi-duplex; son fonctionnement matériel entre deux ordinateurs reste à
valider et n'est pas présenté comme un résultat physique acquis.

## 3. Configuration G8 et profils

### Paramètres officiels du groupe

| Paramètre | Valeur vérifiée dans le code |
|---|---:|
| Groupe | G8 |
| Adresse | `0x18` |
| Charge utile maximale | 48 octets |
| f0 | 7400 Hz |
| f1 | 7600 Hz |
| Rapidité | 300 bauds |
| Échantillonnage | 48 000 Hz |
| CRC | CRC-16/CCITT-FALSE |
| Polynôme | `0x1021` |
| Initialisation | `0xFFFF` |
| Timeout ARQ | 3 secondes |
| Maximum de tentatives | 5 |

Ces valeurs sont centralisées dans [config.py](../config.py) et vérifiées dans les trames, le code FSK et les tests.

### Trois profils

| Profil | f0 | f1 | Rapidité | Format | Utilisation |
|---|---:|---:|---:|---|---|
| G8 | 7400 Hz | 7600 Hz | 300 bauds | 8N1 | Profil officiel |
| G8_acoustique | 1800 Hz | 3600 Hz | 100 bauds | 8N1 | Essais haut-parleur/microphone expérimentaux |
| bell103 | 1070 Hz | 1270 Hz | 300 bauds | 8N1 | Compatibilité locale avec Bell 103 |

Le profil `G8_acoustique` a été introduit après les faibles énergies et erreurs observées aux fréquences officielles sur le matériel disponible. Il reste une variante expérimentale, jamais un remplacement du profil G8 officiel. Bell 103 demeure réservé aux tests de compatibilité et d'interopérabilité.

## 4. Historique chronologique

| Date/ordre | Module | Phase | Objectif | Travail effectué | Fichiers concernés | Résultat | Tests | Difficultés | Statut |
|---|---|---|---|---|---|---|---:|---|---|
| 25/11/2026 | 1 | Préparation | Implémenter le noyau numérique | Entropie, zlib, en-tête, trames, CRC, stuffing | `source.py`, `crc.py`, `trame.py` | Noyau numérique opérationnel | 33 puis 39 | Documentation initialement incomplète | TERMINÉ |
| 25/11/2026 | 1 | Finalisation | Corriger et documenter | Centralisation G8, tests limites 48/49 octets, audit | `config.py`, `tests/`, `docs/AUDIT_MODULE1.md` | 39 tests confirmés | 39 | Certaines annexes absentes | TERMINÉ numériquement |
| 26/11/2026 | 1 | Mesures | Produire les preuves | Compression, rendements, corruption, SHA-256 | `mesures_module1.py`, `mesures/*` | Valeurs conformes au recalcul | 39 | Documentation de valeurs historiques | TERMINÉ |
| 26/11/2026 | 2 | Phase 1 | Émettre en CPFSK | Modulateur, profils, annonce, WAV | `modem_fsk.py`, `emettre.py` | Émission locale créée | 46-50 à confirmer | Fréquences officielles faibles en air | TERMINÉ logiciel |
| 26/11/2026 | 2 | Phase 2 | Recevoir/décoder | Énergies I/Q, synchronisation, 8N1 | `recevoir.py`, `modem_fsk.py` | Boucles G8/Bell locales exactes | 56 confirmé | Faux verrouillage/UTF-8/stop | PARTIELLEMENT TERMINÉ |
| 26/11/2026 | 2 | Phase 3 | Mesurer AWGN | 10 000 bits à sept S/B | `mesures_module2.py`, `mesures/module2/bruit/` | TEB de 0 à 0,064 | 56 | Séquence locale, pas officielle | TERMINÉ sur périmètre simulé |
| 26/11/2026 | 2 | Phase 4 | Préparer audio physique | Périphériques, WAV bruts, diagnostic | `audio_io.py`, `diagnostic_audio.py` | Outils disponibles | 61-86 à confirmer | PulseAudio/PipeWire/saturation/écho | EN COURS |
| 27/11/2026 | 3 | Phase 1 | ARQ stop-and-wait | I, ACK, NAK, doublons, timeout | `arq.py`, `tests/test_arq.py` | Scénarios déterministes validés | Incluse dans 87 | Simulation uniquement | TERMINÉ simulé |
| 27/11/2026 | 3 | Phase 2 | Intégrer ARQ/FSK | I/ACK/NAK via FSK | `canal_fsk.py`, `tests/test_arq_fsk.py` | Chaîne locale testée | Incluse dans 87 | AWGN/physique non intégré | TERMINÉ simulé |
| 27/11/2026 | 3 | Phase 3 | Transférer un fichier complet en simulation | TLM1/zlib → ARQ/FSK → reconstruction/SHA-256 | `transfert_fichier.py`, `main.py`, tests | TXT/CSV/PNG/ZIP/BIN/vide/1 Kio/2 Kio exacts | Suite de 100 tests | Aucun canal audio réel dans cette commande | TERMINÉ simulé |
| 27/11/2026 | 3 | Phases 4-7 | Finalisation physique | Air, câble, ACK/NAK réels, jalons | À compléter | Non réalisé | — | Canal semi-duplex à implémenter | NON TERMINÉ |

Les valeurs 46, 50, 61, 62, 73, 83 et 86 sont mentionnées dans la demande historique mais ne sont pas confirmées par un document vérifié dans ce dépôt. Elles sont conservées comme jalons à confirmer, sans prétendre qu'elles représentent un résultat actuel.

## 5. Module 1 — Préparer les données

### 5.1 Fonctionnalités

- **Entropie de Shannon :** calculée sur les octets du fichier avec `H=-Σ pᵢ log₂ pᵢ`.
- **Compression :** zlib niveau de compression maximal par défaut; la taille compressée peut dépasser l'entrée.
- **En-tête TLM1 :** `TLM1 | compression | taille originale | taille transmise | longueur du nom | nom UTF-8`.
- **Tramage 8N1 :** start 0, huit bits LSB-first, stop 1.
- **Tramage 8E2 :** huit bits LSB-first, parité paire, deux stops.
- **TLM-HDLC :** fanions `0x7E`, adresse, contrôle, longueur, données, CRC big-endian.
- **CRC :** MSB-first, polynôme `0x1021`, initialisation `0xFFFF`, masque 16 bits, sans reflet ni XOR final.
- **Bit stuffing :** insertion d'un 0 après cinq 1 dans le corps; fanions exclus.
- **Reconstruction :** séparation des trames, contrôle du nombre de trames, décompression et écriture du fichier reçu.
- **SHA-256 :** calcul sur les fichiers original et reçu.

Voir [source.py](../source.py), [crc.py](../crc.py), [trame.py](../trame.py) et [protocole.md](./protocole.md).

### 5.2 Résultats numériques vérifiés

| Fichier | Taille originale | Entropie | Taille compressée | Gain |
|---|---:|---:|---:|---:|
| `texte.txt` | 2800 octets | 4,1214 bits/octet | 138 octets | 95,07 % |
| `image.png` | 12420 octets | 7,9792 bits/octet | 12431 octets | -0,09 % |
| `aleatoire.bin` | 4096 octets | 7,9533 bits/octet | 4107 octets | -0,27 % |

Les valeurs proviennent de [compression.csv](../mesures/compression.csv) et sont également reprises dans [resultats.txt](../mesures/resultats.txt).

| Format | Bits utiles | Bits émis | Rendement |
|---|---:|---:|---:|
| 8N1 | 384 | 480 | 80,00 % |
| 8E2 | 384 | 576 | 66,67 % |
| TLM-HDLC sans stuffing | 384 | 440 | 87,27 % |
| TLM-HDLC avec stuffing | 384 | 447 | 85,91 % |

Le rendement HDLC avec stuffing dépend du motif de bits. La mesure ci-dessus ne doit pas être traitée comme une constante universelle.

### 5.3 CRC et boucles locales

Le vecteur de référence `123456789` retourne bien `0x29B1`. Les empreintes vérifiées sont :

| Fichier | SHA-256 |
|---|---|
| `texte.txt` | `5c6401bb72d27766c772441494843071c2934fdda093043b4203e1c0f736def1` |

> Utiliser les empreintes complètes exactes enregistrées dans [resultats.txt](../mesures/resultats.txt) comme référence; elles sont vérifiables automatiquement par comparaison locale.

### 5.4 Expériences de corruption

| Probabilité p | Trames altérées | Rejetées | Référence CRC | Autre rejet |
|---|---:|---:|---:|---:|
| 10⁻⁴ | 43 | 43 | 38 | 5 |
| 10⁻³ | 370 | 370 | 283 | 87 |
| 10⁻² | 990 | 990 | 395 | 595 |

Aucune trame altérée n'a été acceptée. La prédiction employée est `Pe=1-(1-p)^n`, avec la longueur réelle incluant stuffing. Ces expériences sont numériques, pas physiques.

### 5.5 Difficultés et corrections

- Convention TLM1 locale documentée après l'audit: nom limité à 18 octets UTF-8.
- Octets 48/49, grands volumes et caractères accentués testés.
- CRC validé indépendamment.
- Le stuffing est effectué hors fanions.
- Les rapports historiques ont été recalculés avec les longueurs réellement transmises.

### 5.6 Validation académique

- **J1 :** référence CRC numérique réalisée; visa officiel non vérifiable.
- **J2 :** boucle locale numérique réalisée et SHA-256 identiques; visa officiel/manipulation matérielle non vérifiée.
- **Fiche A1 :** gabarit [annexe_A1.md](./annexe_A1.md) présent, énoncés externes absents.
- **Journal :** [journal_a_completer.md](./journal_a_completer.md) est un gabarit vierge.

## 6. Module 2 — Moduler et transmettre par le son

### 6.1 Fonctionnalités réalisées

- CPFSK à phase continue dans [modem_fsk.py](../modem_fsk.py).
- Démodulation par énergies I/Q sans FFT de décision.
- Détection de porteuse et synchronisation du premier start.
- Décodage 8N1 et contrôle du stop.
- Génération/réception WAV à 48 kHz.
- Compatibilité Bell 103 locale vérifiée avec Minimodem puis avec le récepteur local.
- Simulation AWGN et mesure du TEB brut.
- Émission/réception par périphériques Sounddevice.
- Prétraitement, diagnostic et rapports hors ligne.
- Diagnostic de troncature, stop invalide, écho et clics isolés.

### 6.2 TEB AWGN sur 10 000 bits

La séquence officielle n'était pas présente. La campagne utilise donc une séquence locale de 10 000 bits, graine 2026, conformément à [sequence_test_10000.txt](../mesures/module2/bruit/sequence_test_10000.txt).

| S/B demandé | S/B mesuré | Erreurs | Ambigus | TEB |
|---:|---:|---:|---:|---:|
| +6 dB | 6,000 dB | 0 | 0 | 0 |
| +3 dB | 2,999 dB | 0 | 0 | 0 |
| 0 dB | -0,001 dB | 0 | 0 | 0 |
| -3 dB | -3,001 dB | 0 | 0 | 0 |
| -6 dB | -5,998 dB | 1 | 17 | 0,0001 |
| -9 dB | -9,001 dB | 104 | 183 | 0,0104 |
| -12 dB | -11,995 dB | 640 | 604 | 0,064 |

Les graphiques réels sont [teb_en_fonction_sb.png](../mesures/module2/teb_en_fonction_sb.png), [comparaison_sb_theorique_mesure.png](../mesures/module2/comparaison_sb_theorique_mesure.png), [comparaison_signaux_bruites.png](../mesures/module2/comparaison_signaux_bruites.png), [spectres_signaux_bruites.png](../mesures/module2/spectres_signaux_bruites.png) et [erreurs_par_sb.png](../mesures/module2/erreurs_par_sb.png).

Cette campagne exclut porteuse, 8N1, synchronisation physique et CRC; elle ne valide donc pas J3/J4/J5.

### 6.3 Boucles locales

G8 et Bell 103 ont tous deux reçu exactement `BONJOUR G8` dans les fichiers texte associés. Les CSV [resultats_boucle_audio.csv](../mesures/module2/resultats_boucle_audio.csv) enregistrent 100 bits reçus, 0 erreur et 0 ambigüité pour chaque profil.

Minimodem a aussi décodé le WAV local Bell 103 à 300 bauds. Cela confirme une interopérabilité locale, pas une compatibilité avec une référence officielle absente du dépôt.

### 6.4 Transmission acoustique historique

- Plusieurs échecs ont été associés à des microphones désactivés, des périphériques absents ou un routage incorrect.
- Le G8 officiel a présenté une faible énergie aux fréquences 7400/7600 Hz sur certains matériels.
- Le verrouillage du récepteur sur du bruit a provoqué des caractères faux et des erreurs de tramage.
- Une transmission Monitor locale a été réussie avant les essais air.
- Le profil expérimental `G8_acoustique` a été introduit; une réception ponctuelle de `BONJOUR G8` est documentée avec dix caractères corrects et zéro bit ambigu.
- La réception documentée avait une amplitude maximale de 0,181; elle ne doit pas être présentée comme une stabilité permanente.
- Les essais suivants ont été instables.
- Le profil officiel G8 a été restauré comme profil de référence et les trois profils ont été séparés.

Les assertions ponctuelles doivent être confirmées par WAV, conditions expérimentales et validation enseignant avant toute conclusion durable.

### 6.5 Problèmes audio et corrections

| Problème | Résultat |
|---|---|
| PulseAudio inaccessible | Expliqué comme isolation/absence de serveur local; à confirmer par environnement |
| PipeWire / `wait()` bloqué | Résolu dans `audio_io.py` par arrêt explicite après durée bornée |
| Microphone désactivé | Détection explicite du périphérique, mais aucune preuve universelle |
| Mauvaise conversion d'indices | Corrigée par conversion des indices numériques |
| Écrêtage | Détection persistante ajoutée; gain est refusé si écrêtage |
| Clic isolé | Interpolation dans le prétraitement |
| Stop 8N1/UTF-8 | Contrôles, reprise et exceptions ajoutés |
| Porteuse fausse | Préambule f1 puis start f0 obligatoires |
| Écho/réverbération | Test simulé ajouté; canal physique non caractérisé |
| Fin tronquée/faux caractères | Silence final distingué de troncature réelle |

Voir [MODULE2_ERREURS_ET_SOLUTIONS.md](./MODULE2_ERREURS_ET_SOLUTIONS.md) et [MODULE2_CORRECTION_ROBUSTESSE.md](./MODULE2_CORRECTION_ROBUSTESSE.md).

### 6.6 Validation académique

- **J3 :** implémentation logicielle à démontrer physiquement; non validé officiellement.
- **J4 :** démodulation/synchronisation testées localement; matériel officiel non validé.
- **J5 :** aucune mesure complète à 0,25 m/0,5 m/1 m disponible.
- **Fiche A2 :** à préparer, aucune preuve officielle trouvée.
- **Audacity :** recommandations présentes, captures officielles absentes.
- **Journal :** gabarit non rempli et non visé.

## 7. Module 3 — Fiabiliser, accélérer et valider

### 7.1 Phase 1 — ARQ stop-and-wait

`arq.py` implémente le stop-and-wait semi-duplex :

- Trame I : adresse, contrôle, longueur, données, CRC et fanions.
- N(S) : 0 ou 1, alterné après ACK valide.
- N(R) : prochain numéro attendu dans les ACK/NAK.
- ACK : supervision, longueur zéro, N(R).
- NAK : supervision avec bit spécifique et N(R).
- Timeout : 3 secondes simulées.
- Tentatives : 5 maximum.
- Doublon : ré-ACK sans recopie de la charge utile.
- Échec permanent : `RuntimeError("ARQ abandonné après 5 tentatives")`.

Scénarios déterministes vérifiés : canal parfait, perte I, perte ACK, corruption I, corruption ACK, NAK, mauvais ACK et abandon permanent.

Résultats documentés et testés :

- 49 octets acceptés après perte d'une trame.
- 2 octets acceptés après perte d'un ACK; retransmission, doublon ignoré, aucune duplication.
- Un doublon est ignoré par le récepteur.
- Après cinq tentatives permanentes, la transmission est abandonnée.

Ces résultats sont strictement simulés dans `CanalSimule`.

### 7.2 Phase 2 — Intégration ARQ/FSK

[canal_fsk.py](../canal_fsk.py) relie le corps HDLC à CPFSK :

- synchronisation provisoire `10` répétée 16 fois;
- modulation FSK de l'I;
- modulation FSK de l'ACK/NAK;
- démodulation puis extraction du flux HDLC;
- CRC/CRC ARQ repris par la couche ARQ.

La séquence alternée est provisoire et ne remplace pas une spécification officielle. Les erreurs déterministes sont injectées avant ou après modulation selon le canal; les erreurs AWGN sont produites après modulation.

### 7.3 Campagnes AWGN ARQ historiques

Les résultats de cette sous-section sont conservés comme historique. La nouvelle campagne corrigée figure à la sous-section 7.3 bis ; ne pas mélanger les deux.

Les deux campagnes appariées portent sur 144 octets, 20 essais par niveau, 140 transferts avec ARQ et 140 sans retransmission, graine 2026, profil G8.

| S/B | Avec ARQ | Sans retransmission | Gain | Retransmissions |
|---:|---:|---:|---:|---:|
| +6 dB | 20/20 | 20/20 | 0 point | 0 |
| +3 dB | 20/20 | 20/20 | 0 point | 0 |
| 0 dB | 20/20 | 20/20 | 0 point | 0 |
| -3 dB | 20/20 | 20/20 | 0 point | 0 |
| -6 dB | 20/20 | 13/20 | +35 points | 9 |
| -9 dB | 0/20 | 0/20 | 0 point | 80 |
| -12 dB | 0/20 | 0/20 | 0 point | 80 |

À -6 dB l'ARQ augmente le nombre de transferts réussis. Aux niveaux -9/-12 dB, les perturbations dépassent la capacité de compensation et les 20 essais sont abandonnés après cinq tentatives. Résultats dans [synthese_awgn.csv](../mesures/module3/simulation/synthese_awgn.csv).

### 7.3 bis — Corrections et nouvelle campagne du 27 novembre

Les timeouts sont désormais comptés une seule fois par l'émetteur. Les ACK invalides attendent le timeout ; les NAK valides déclenchent une reprise immédiate. Les compteurs du récepteur sont conservés même lors d'un abandon.

Le TEB est mesuré avant CRC sur les bits démodulés, dans les deux sens et retransmissions incluses, avec alignement connu. La différence de charge après CRC utilise le XOR bit par bit et distingue pertes/insertions ; elle n'est pas présentée comme le TEB physique. Les graines de bruit sont indépendantes par essai/bloc/tentative/sens et appariées sur la première émission d'un même bloc.

| S/B | Avec ARQ | Sans retransmission | Retransmissions | Abandons ARQ |
|---:|---:|---:|---:|---:|
| +6 à −3 dB | 20/20 par niveau | 20/20 par niveau | 0 | 0 |
| −6 dB | 20/20 | 11/20 | 13 | 0 |
| −9 dB | 0/20 | 0/20 | 80 | 20 |
| −12 dB | 0/20 | 0/20 | 80 | 20 |

Preuves : [synthese_awgn.csv](../mesures/module3/simulation_corrigee/synthese_awgn.csv), [comparaison ARQ](../mesures/module3/simulation_corrigee/taux_reussite_avec_sans_arq.png) et [phase 3](MODULE3_PHASE3.md). Les anciens CSV et graphiques restent intacts.

### 7.4 Limites à auditer

- [ ] Calcul détaillé du TEB brut incluant insertions/suppressions.
- [ ] Audit du nombre réel de bits comparables.
- [ ] Rapport S/B réellement mesuré hors simulation.
- [ ] Indépendance des réalisations de bruit.
- [ ] Durées simulées : ils ne modélisent pas modulation/basculement/réponse physique.
- [ ] Débit utile réel après en-têtes et retransmissions.
- [ ] Chronologie complète des échanges physiques.
- [ ] Graphique dédié au taux d'abandon.
- [ ] Validation d'une séquence de synchronisation conforme au support.

### 7.5 Phase 3 — Transmission complète de fichiers

| Élément | État |
|---|---|
| Lecture binaire | IMPLÉMENTÉ |
| Compression | IMPLÉMENTÉ |
| En-tête source | IMPLÉMENTÉ |
| Découpage | IMPLÉMENTÉ |
| TLM-HDLC/CRC | IMPLÉMENTÉ |
| ARQ | IMPLÉMENTÉ en simulation |
| FSK | IMPLÉMENTÉ |
| Reconstruction | IMPLÉMENTÉ localement |
| Décompression | IMPLÉMENTÉ |
| SHA-256 | IMPLÉMENTÉ localement |
| Chaîne fichier ARQ/FSK simulée | INTÉGRÉE et testée via `main.py fichier-simuler` |
| Chaîne fichier ARQ audio | IMPLÉMENTÉE dans `transfert_audio.py`; non validée physiquement entre deux PC |

Tests TXT, CSV, PNG, ZIP, BIN, fichier vide, 1 Kio et 2 Kio réussis. Compression, tailles, nom, SHA-256, doublons, abandon et protection des fichiers existants contrôlés. Voir [MODULE3_PHASE3.md](MODULE3_PHASE3.md).

### 7.6 Phase 4 — Communication physique

Le code semi-duplex, les ACK/NAK sonores et les temporisations sont implémentés.
La validation physique entre ordinateurs, les retransmissions réellement
observées, les échos, le câble et l'air restent à mesurer et consigner.

### 7.7 Phase 5 — Caractérisation du canal

À mesurer : bande -3 dB, bande -10 dB, bruit blanc sur cinq secondes, signal sur cinq secondes, S/B réel, TEB à 25 cm/50 cm/1 m, débit utile et capacité de Shannon. Aucun résultat vérifiable n'est actuellement disponible pour ces exigences.

### 7.8 Phase 6 — Accélération optionnelle

Bell 202 à 1200 bauds, 4-FSK et comparaisons de débit/bande/TEB restent optionnelles. Elles ne doivent pas retarder les exigences obligatoires.

### 7.9 Phase 7 — Validation finale

J6/J7 exigent une démonstration ARQ puis un transfert par l'air d'un fichier de 2 Ko maximum, avec échange entre groupes/interopérabilité et comparaison SHA-256. Aucun jalon n'est déclaré validé faute de preuve officielle.

## 8. Registre général des erreurs et solutions

| Identifiant | Module | Message/observation | Cause confirmée ou probable | Solution | Preuve | Statut | Risque |
|---|---|---|---|---|---|---|---|
| E1 | Audio | PulseAudio inaccessible | Serveur audio isolé | Exécuter dans la session audio | Documentation | Résolu localement | Moyen |
| E2 | Audio | Microphone désactivé/signal nul | Mauvaise source/périphérique | Sélection explicite | `audio_io.py` | Partiellement résolu | Élevé |
| E3 | Audio | Périphériques introuvables | Aucun PortAudio/PipeWire exploité | Liste et diagnostics | `lister_peripheriques` | Résolu logiciel | Moyen |
| E4 | Audio | `sounddevice.wait()` bloqué | Backend ne signale pas fin | Arrêt explicite après durée | `audio_io.py` | Résolu | Faible |
| E5 | Audio | Écrêtage | Gain excessif | Détection persistante et volume limité | Tests audio | Résolu | Moyen |
| E6 | Audio | Clic plein échelle | Pic de périphérique | Interpolation isolée | `modem_fsk.py` | Résolu | Moyen |
| E7 | FSK | Faux verrouillage de porteuse | Une coïncidence f1→f0 ne prouve pas une trame | Vérifier les 32 bits de SYNC et départager les alignements par proximité de l'estimation | `recevoir.py`, test Bell 103 | Résolu logiciellement; air à valider | Élevé |
| E8 | 8N1 | Stop/UTF-8 invalide | Bits erronés/trame tronquée | Contrôle strict/reprise | Tests robustesse | Résolu logiciel | Moyen |
| E9 | FSK | Faux caractère après la fin de trame | Échos de fin interprétés comme un nouveau start | Arrêt à la longueur FEC décodée et garde de silence; une vraie troncature reste une erreur | Tests réception robuste et émission | Résolu logiciellement | Moyen |
| E10 | Canal | G8 faible en air | Hautes fréquences peu robustes | Profil expérimental séparé | Essai documenté | À vérifier | Élevé |
| E11 | Canal | Échos/réverbérations | Canal réel non modélisé | Prétraitement futur; essais | Tests écho | Partiellement résolu | Élevé |
| E12 | ARQ | Mauvais compte de doublon/octets | Mélange statistiques émetteur/récepteur | Séparer les compteurs | `test_arq.py` | Résolu | Faible |
| E13 | ARQ | ARQ configurable au-delà de 5 tentatives | `max_attempts` accepte tout entier ≥1 | Rejeter une valeur supérieure à 5 | `test_arq_refuse_un_plafond_superieur_a_cinq` | Non conforme; valeur par défaut conforme | Moyen |
| E14 | Git | GitHub 403 | Droits distants | Vérifier authentification | — | À confirmer | Moyen |
| E15 | Documentation | Valeurs contradictoires | Rapports anciens non vérifiés | Audit direct des fichiers | Rapport actuel | Résolu | Faible |
| E16 | Audio | `Error querying device 12` | Index explicite indisponible ou périmé | Remonter une erreur contextualisée; utiliser `--liste-peripheriques` ou `device=None` | Test de sélection et d'erreur PortAudio simulée | Résolu logiciellement, matériel dépendant | Moyen |
| E17 | FEC | Ancien flux binaire pris pour du Hamming | Tentative de décodage avant reconnaissance de MAGIC | Reconnaître d'abord les deux octets MAGIC; ensuite seulement propager les erreurs Hamming | Tests compatibilité sans FEC | Résolu | Moyen |
| E18 | FEC | Longueur/fin de trame mal interprétée | Remplissage du conteneur confondu avec des bits Hamming ou queue de capture lue comme données | Masquer les quatre bits de remplissage et arrêter selon la longueur décodée | Tests longueur et remplissage | Résolu | Moyen |

## 9. Évolution des tests unitaires

| Étape | Nombre confirmé | Ajout principal | Statut |
|---|---:|---|---|
| Audit initial | 33 | Module 1 | Confirmé dans l'audit historique |
| Finalisation G8 | 39 | CRC, 48/49 octets, UTF-8, configuration/WAV/import | Confirmé |
| Module 2 AWGN | 56 | Mesures 10 000 bits et graphes | Confirmé par le document |
| Audit précédent | 87 | 8 fichiers de tests | Historique conservé |
| Suite actuelle | 100 | 10 fichiers de tests ; mesures corrigées et fichiers complets inclus | Confirmé le 27/11/2026 |
| Suite après corrections FEC/synchronisation | 126 | Compatibilité des anciens flux, longueur FEC, sélection audio, synchronisation | Confirmé le 30/11/2026 |
| Audit de conformité G8 initial | 139 | 13 assertions explicites de conformité logicielle | 136 réussis; 3 échecs de conformité, conservés comme preuve historique |
| Stabilisation finale | 155 | Audio ARQ multi-blocs, captures historiques, transferts simulés, conformité et régressions | 155/155 `unittest`; 155 réussis et 32 sous-tests réussis avec `pytest` |
| Étapes 46,50,61,62,73,83,86 | À confirmer | Fonctionnalités non identifiées par des preuves versionnées | Historique non vérifiable |

Résultats exécutés après stabilisation :

- `python -m unittest discover -s tests -v` : 155 exécutés, 155 réussis,
  0 échec, 0 erreur, 174,463 s.
- `pytest -q` : 155 réussis, 32 sous-tests réussis, 177,82 s.
- `git diff --check` : réussi, aucune erreur d'espacement ni de patch.

Le bilan historique 139/136/3 décrit le dépôt avant les corrections du présent
cycle. Il ne décrit pas l'état stabilisé, dont les deux suites complètes passent.
Le rapport détaillé des paramètres est
[AUDIT_CONFORMITE_G8.md](AUDIT_CONFORMITE_G8.md).

Les tests logiciels e2e couvrent le vrai modulateur/démodulateur avec blocs,
les pertes, CRC, doublons, adresse et vérification SHA-256 avant écriture.
Restent à réaliser physiquement: ACK/NAK entre deux PC, pertes/retransmissions,
temps et mesures de bande, S/B, TEB à distance et validation intergroupes.

## 10. Inventaire des fichiers

### Arborescence réelle utile

```text
modem.G8/
├── config.py
├── source.py
├── crc.py
├── trame.py
├── modem_fsk.py
├── canal_fsk.py
├── transfert_fichier.py
├── arq.py
├── emettre.py
├── emmettre.py
├── recevoir.py
├── audio_io.py
├── diagnostic_audio.py
├── demo_arq.py
├── demo_arq_fsk.py
├── mesures_module1.py
├── mesures_module2.py
├── mesures_physiques.py
├── mesures_arq.py
├── synthese_module3.py
├── graphiques.py
├── graphiques_module2.py
├── graphiques_module3.py
├── main.py
├── tests/
├── docs/
├── donnees/
├── reception/
└── mesures/
```

| Chemin | Module | Rôle | Fonctions/classes principales | Statut |
|---|---|---|---|---|
| [config.py](../config.py) | Tous | Paramètres G8/profils | `profil`, constantes | Confirmé |
| [source.py](../source.py) | 1 | Entropie, compression, TLM1 | lecture, entropie, statistiques | Confirmé |
| [crc.py](../crc.py) | 1/3 | CRC-16 | `crc16_ccitt_false` | Confirmé |
| [trame.py](../trame.py) | 1/3 | Trames, stuffing, reconstruction | `construire_trame`, `encoder_trames`, `reconstruire` | Confirmé |
| [modem_fsk.py](../modem_fsk.py) | 2/3 | CPFSK/démodulation | `moduler`, `demoduler`, synchronisation | Confirmé |
| [arq.py](../arq.py) | 3 | Stop-and-wait | `EmetteurARQ`, `RecepteurARQ`, `CanalSimule` | Confirmé simulé |
| [canal_fsk.py](../canal_fsk.py) | 3 | ARQ/FSK | `CanalFSK` | Confirmé simulé |
| [transfert_fichier.py](../transfert_fichier.py) | 3 | Fichier complet simulé | `preparer_paquet`, `decoder_paquet`, `simuler_fichier` | Confirmé par tests et SHA-256 |
| [audio_io.py](../audio_io.py) | 2 | Sounddevice/WAV | `jouer`, `enregistrer`, `statistiques` | Confirmé tests |
| [recevoir.py](../recevoir.py) | 2 | CLI réception | lecture, synchronisation, décodage | Confirmé fichiers locaux |
| [emettre.py](../emettre.py) | 2 | CLI émission | profils, WAV, lecture | Confirmé fichiers locaux |
| [diagnostic_audio.py](../diagnostic_audio.py) | 2 | Diagnostic WAV | niveaux, spectre, porteuse | Confirmé sur WAV |

Les anciens documents sont conservés; les caches `__pycache__`, `.venv` et fichiers générés sans intérêt documentaire sont exclus de cet inventaire.

## 11. Inventaire des mesures et preuves expérimentales

| ID | Module | Profil | Canal | Résultat | Preuve | Interprétation | Limites/Statut |
|---|---|---|---|---|---|---|---|
| M1 | 1 | G8 | Boucle locale | Trois fichiers reconstruits à l'identique | [resultats.txt](../mesures/resultats.txt) | SHA-256 identiques | Simulation locale; valide techniquement |
| M2 | 1 | G8 | Canal d'inversion | 0 altération acceptée | [erreurs.csv](../mesures/erreurs.csv) | CRC et structure rejettent les corruptions | Simulation numérique |
| M3 | 2 | G8/Bell | Boucle WAV | `BONJOUR G8` exact | [resultats_boucle_audio.csv](../mesures/module2/resultats_boucle_audio.csv) | Décodage numérique exact | Pas d'air/câble |
| M4 | 2 | G8 | AWGN 10k bits | TEB 0 à 0,064 | [resultats_teb.txt](../mesures/module2/bruit/resultats_teb.txt) | TEB augmente avec bruit | Synchronisation connue, pas physique |
| M5 | 2 | G8_acoustique | Air ponctuel | `BONJOUR G8`, 10 caractères | Documentation historique | Réception ponctuelle réussie | Instabilité observée; non officialisé |
| M6 | 2 | G8 | WAV physique reçu | FSK officiel non détectable | [MODULE2_CORRECTION_ROBUSTESSE.md](./MODULE2_CORRECTION_ROBUSTESSE.md) | Pas de porteuse fiable | Expérience physique à poursuivre |
| M7 | 3 | G8 | AWGN apparié | ARQ 20/20 jusqu'à -6 dB | [synthese_awgn.csv](../mesures/module3/simulation/synthese_awgn.csv) | ARQ améliore -6 dB | Abandon -9/-12 dB; simulé |

Les transferts complets de démonstration sont archivés dans [transfert_fichier_g8.json](../mesures/module3/transfert_fichier_g8.json) et [transfert_fichier_g8_perte_ack.json](../mesures/module3/transfert_fichier_g8_perte_ack.json). Le second contient une retransmission, un doublon ignoré et des SHA-256 identiques. Ces preuves restent des simulations locales.

## 12. Tableau général de synthèse des performances

| Canal | Profil | Bauds | S/B mesuré | TEB | Débit utile | Shannon | Statut | Preuve |
|---|---|---:|---|---|---|---|---|---|
| AWGN | G8 | 300 | -12 à +6 dB | 0 à 0,064 | Non mesuré | Non calculable | Simulation | CSV/TXT/WAV |
| WAV Monitor | G8/Bell | 300 | Non mesuré | 0 localement | Non mesuré | Non calculable | Boucle locale | CSV |
| Câble jack | Tous | — | Non mesuré | Non mesuré | Non mesuré | Non calculable | À vérifier | Aucun WAV résultat |
| Air 0,25 m | G8/G8_acoustique | — | Non mesuré | Non mesuré | Non mesuré | Non calculable | À vérifier | Aucun essai complet |
| Air 0,5 m | G8/G8_acoustique | — | Non mesuré | Ponctuel non stable | Non mesuré | Non calculable | À vérifier | WAV historiques |
| Air 1 m | Tous | — | Non mesuré | Non mesuré | Non mesuré | Non calculable | Non mesuré | Aucun |

Formules :

- TEB = (bits erronés + pertes + insertions) / nombre de bits transmis.
- S/B = `10 log10(Ps/Pb)`.
- Débit utile en bit/s = `8 × octets utiles / durée`. Le débit simulé n'est pas une mesure réelle ; un transfert abandonné a un débit utile nul dans la campagne corrigée.
- Rendement = bits utiles / bits transmis.
- Capacité de Shannon : `C=B log2(1+S/N)` en bit/s.

## 13. Suivi des exigences du professeur

| Exigence | Module | Implémentation | Preuve | Statut technique | Validation officielle | Travail restant |
|---|---|---|---|---|---|---|
| J1 CRC | 1 | Calcul manuel | `0x29B1` | TERMINÉ | En attente | Visa enseignant |
| J2 boucle locale | 1 | Reconstruction/SHA | Trois fichiers | TERMINÉ | En attente | Matériel/visa |
| J3 émission FSK | 2 | Émetteur, WAV | WAV G8 | TERMINÉ logiciel | En attente | Démonstration officielle |
| J4 réception FSK | 2 | Démodulation | Boucles locales | TERMINÉ logiciel | En attente | Essai externe officiel |
| J5 canal physique | 2 | Outils audio | WAV historiques | PARTIELLEMENT | En attente | Câble/air/S/B/distance |
| J6 ARQ | 3 | Simulateur | Tests AWGN | TERMINÉ simulé | En attente | Démonstration réelle |
| J7 transfert fichier | 3 | Chaîne complète simulée | Phase 3 et SHA-256 | TERMINÉ simulé seulement | En attente | Canal audio réel + intergroupe |
| Fiche A1 | 1 | Gabarit | `annexe_A1.md` | À compléter | En attente | Réponses/visa |
| Fiche A2 | 2 | Gabarit absent | — | NON COMMENCÉ | En attente | Fiche/captures |
| Fiche A3 | 3 | Gabarit absent | — | NON COMMENCÉ | En attente | ARQ/canal |
| Journal | Tous | Gabarit | `journal_a_completer.md` | À compléter | En attente | Mesures/signatures |
| IA | Tous | Déclaration | `declaration_IA.md` | À vérifier | En attente | Compléter/viser |

## 14. Tableau de bord d'avancement

| Domaine/phase | Avancement technique | Expérimental | Documentaire | Académique |
|---|---|---|---|---|
| Module 1 | TERMINÉ | TERMINÉ en boucle locale | TERMINÉ | J1/J2 à valider |
| Module 2 phases 1-3 | TERMINÉ | Simulation/boucles terminées | TERMINÉ | J3/J4 à valider |
| Module 2 phase 4 | PARTIELLEMENT TERMINÉ | EN COURS | PARTIELLEMENT | J5 en attente |
| Module 3 phases 1-2 | TERMINÉ simulé | Simulation disponible | TERMINÉ | J6 non validé |
| Module 3 phase 3 | TERMINÉ simulé | Tests locaux réalisés | DOCUMENTÉ | J6/J7 non validés |
| Module 3 phases 4-7 | NON TERMINÉ | Canal physique à implémenter/mesurer | Guide deux PC disponible | J6/J7 en attente |
| Rapport | ACTUALISÉ après corrections | À actualiser | TERMINÉ | À viser |

Aucun pourcentage global n'est attribué, car aucune liste de jalons pondérés vérifiés n'a été fournie par l'enseignant.

## 15. Liste détaillée du travail restant

### P0 — Obligatoire et bloquant

- [x] Finaliser l'intégration lecture/compression/découpage/CRC/ARQ/FSK/reconstruction/décompression/SHA **en simulation locale**.
  - **Prérequis :** composants actuels stabilisés.
  - **Fichiers :** `main.py`, `arq.py`, `canal_fsk.py`, `source.py`, `trame.py`, `modem_fsk.py`, `recevoir.py`.
  - **Critère :** fichier égal à l'original pour TXT, CSV, PNG, ZIP, BIN, vide, 1 Kio et 2 Kio.
- [ ] Valider le canal ARQ audio semi-duplex entre deux ordinateurs.
  - **Critère :** ACK/NAK reçus, retransmissions limitées, aucun doublon accepté.
- [ ] Obtenir un transfert fiable par câble.
  - **Critère :** deux machines, SHA-256 égal, répétitions documentées.
- [ ] Obtenir un transfert fiable par air.
  - **Critère :** fichier reçu égal, environnement enregistré, J6/J7 visés.

### P1 — Mesures et conformité

- [ ] Auditer le TEB brut avec pertes/insertions et séquence officielle.
- [ ] Mesurer les bandes -3 dB et -10 dB.
- [ ] Enregistrer cinq secondes de bruit et cinq secondes de signal.
- [ ] Mesurer S/B réel et TEB à 25 cm, 50 cm et 1 m.
- [ ] Calculer débit utile et capacité de Shannon.
- [ ] Compléter fiches A1/A2/A3 et journaux visés.
- [ ] Compléter la déclaration d'usage de l'IA.

### P2 — Documentation et présentation

- [ ] Produire le rapport final académique et préserver cet historique.
- [ ] Ajouter les captures Audacity manquantes.
- [ ] Mettre à jour README avec les commandes confirmées.
- [ ] Préparer une présentation de 8 à 10 diapositives.
- [ ] Préparer démonstration et questions de défense.

### P3 — Optionnel

- [ ] Bell 202 à 1200 bauds sur câble.
- [ ] Modulation 4-FSK.
- [ ] Comparer débits, bandes et TEB.
- [ ] Améliorer synchronisation et robustesse audio.

## 16. Commandes générales du projet

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python crc.py
python trame.py donnees/texte.txt
python main.py environnement
python main.py crc
python main.py boucle donnees/texte.txt
python main.py mesures
python emettre.py "BONJOUR G8" --profil G8 --sortie mesures/module2/fsk_message_G8.wav
python recevoir.py mesures/module2/fsk_message_G8.wav --profil G8
python mesures_module2.py --bits 10000 --seed 2026
python graphiques_module2.py
python demo_arq.py
python demo_arq_fsk.py
python diagnostic_audio.py mesures/module2/physique/air/test_local_recu.wav --profil G8
python recevoir.py --liste-peripheriques
python emettre.py --liste-peripheriques
```

Toutes les commandes dépendantes du matériel exigent PortAudio/Sounddevice et un périphérique disponible. Elles ne doivent pas être présentées comme des succès physiques automatiques.

## 17. Registre des décisions techniques

| Décision | Contexte | Justification | Avantages | Limites/alternative |
|---|---|---|---|---|
| Python | Développement rapide académique | Lisibilité, tests, SciPy | Portable | Performance limitée pour temps réel |
| zlib | Compression standard | Réversible et disponible | Gain pour texte | Peut augmenter PNG/BIN |
| CRC-16/CCITT-FALSE | Protection locale | Conformité G8 | Détection simple | Ne corrige pas les erreurs |
| TLM-HDLC | Cadre de trames | Adresse/contrôle/longueur/stuffing | Structuration robuste | Convention et stuffing locaux |
| CPFSK | Canal acoustique | Phase continue | Compatibilité FSK | Fréquences officielles élevées sensibles au matériel |
| Énergie I/Q | Démodulation | Indépendante de phase | Simple/robuste | Synchronisation encore critique |
| Trois profils | Conformité et expérimentation | Séparer officiel/acoustique/compatibilité | Évite les confusions | Interopérabilité à valider |
| Stop-and-wait | Fiabilité | Simple à démontrer | Doublons gérables | Temps de transfert important |
| Hamming(12,8) | FEC du format de message audio autonome | Corriger une erreur par octet; CRC après décodage | Correction légère | Hors format TLM-HDLC/ARQ |
| Cinq tentatives | Limite ARQ | Évite boucle infinie | Abandon clair | Peut abandonner le fichier |
| SHA-256 | Validation finale | Empreinte standard | Comparaison fiable | Ne fournit pas correction |
| WAV bruts conservés | Audit | Preuve reproductible | Permet diagnostic | Gros fichiers/coordination |
| Gestion PipeWire explicite | Audio Linux | Évite blocage | Acquisition bornée | Dépend du backend/routage |

## 18. Risques et limitations

| Risque | Impact | Action correctrice | Vérification |
|---|---|---|---|
| Instabilité acoustique | Perte de caractère/trame | Répétitions, profil adapté, synchronisation robuste | Taux de succès sur plusieurs essais |
| Blocage audio | Processus suspendu | Durée bornée/arrêt explicite | Finir les commandes sous timeout |
| Atténuation hautes fréquences | G8 faible | Profil acoustique expérimentale | Mesure spectrale/S/B |
| Échos/réverbération | Décision erronée | Prétraitement, plus d'espace | Test réel à plusieurs distances |
| Synchronisation | Faux verrouillage/troncature | Préambule robuste/localisation fine | 100 caractères sans pertes |
| Temps de transfert | Démonstration trop lente | 300/1200 bauds, compression | Durée réelle mesurée |
| Cinq tentatives | Abandon | Canal plus robuste/timeout adapté | Scénarios permanents |
| Mesures incomplètes | Conformité incertaine | Exécuter campagne physique | CSV/WAV/conditions |
| Droits GitHub | Sauvegarde/partage | Vérifier authentification | Clone/push autorisé |
| Validation officielle | Mise en conformité incertaine | Réunion/visa enseignant | Signature/annotation réelle |

## 19. Règles d'actualisation et journal

À chaque phase : ajouter date, travail, fichiers, tests, mesures, erreurs, solutions, tâches terminées, tâches restantes et prochaine étape. Ne jamais effacer les anciennes preuves ou modifier les anciens CSV.

### Journal des mises à jour

| Date | Travail réalisé | Fichiers créés/modifiés | Résultats | Erreurs/solutions | Statut suivant |
|---|---|---|---|---|---|
| 27/11/2026 | Audit intégral des fichiers, Git, tests, docs, CSV/WAV/PNG | Création de [RAPPORT_EVOLUTION_PROJET.md](./RAPPORT_EVOLUTION_PROJET.md); lien ajouté au README | 87 tests réussis | Confusion entre simulations et essais physiques corrigée | Finaliser intégration fichiers/audio physique |
| 27/11/2026 | Timeouts/TEB corrigés, campagnes préservées, transfert complet simulé | `transfert_fichier.py`, tests, CLI, guide deux PC | 100 tests réussis ; nouvelle campagne à −6 dB : 20/20 contre 11/20 | Double timeout, comptage des bits et bilans d'abandon corrigés | Implémenter le canal ARQ audio semi-duplex |
| 30/11/2026 | Audit de conformité et stabilisation G8 | [AUDIT_CONFORMITE_G8.md](AUDIT_CONFORMITE_G8.md), audio ARQ, I/O audio, tests et rapports | 155 tests `unittest` réussis; 155 tests et 32 sous-tests `pytest` réussis | Trois anomalies initiales corrigées; incompatibilité du détecteur de longueur FEC avec les flux binaires historiques corrigée; mesures physiques non vérifiées | Effectuer les essais acoustiques sur deux PC |

## 20. Reprendre le projet à partir de l'état actuel

- **Projet :** transmettre un fichier 2 Ko maximum par voie acoustique entre deux ordinateurs et vérifier SHA-256.
- **Paramètres :** G8 adresse `0x18`, 48 octets, f0/f1 `7400/7600 Hz`, 300 bauds, 48 kHz, CRC `0x1021/0xFFFF`, timeout 3 s, cinq tentatives.
- **Architecture :** source → compression → découpage → HDLC/CRC → ARQ → CPFSK → canal → démodulation → reconstruction → décompression → SHA-256.
- **Terminé logiciellement :** modules 1–3 simulés; 8N1 historique par défaut et FEC Hamming optionnelle; réassemblage de trames audio multi-blocs; I/O audio contrôlées; transferts simulés ARQ/FSK et audio à blocs jusqu'à 2 Kio.
- **Derniers résultats :** voir le bilan réel de stabilisation ci-dessus; le résultat historique 139/136/3 appartient au premier audit et ne décrit pas le code corrigé. Les WAV historiques sont inchangés.
- **Intégration des protections :** CRC est contrôlé après Hamming dans le format audio autonome; le chemin officiel HDLC/ARQ n'emploie pas Hamming; SHA-256 est comparé après reconstruction du transfert simulé, pas transporté par la FEC.
- **Problèmes restants :** mesures S/B/TEB physiques, essais audio complets entre deux PC, preuve de retransmissions physiques et validation officielle J6/J7.
- **Phase actuelle :** corrections logicielles des trois écarts initiaux et stabilisation audio intégrées; la validation physique n'est pas faite.
- **Priorités :** exécuter les commandes du [guide deux PC](GUIDE_DEUX_PC.md), documenter les conditions et SHA-256 mesurés; ne pas confondre simulations et essais physiques.
- **Fichiers clés :** `config.py`, `source.py`, `trame.py`, `arq.py`, `modem_fsk.py`, `canal_fsk.py`, `audio_io.py`, `recevoir.py`, `emettre.py` et ce rapport.
- **Première commande :** `python -m unittest discover -s tests -v`.
- **Prochaine action concrète :** suivre le [guide deux PC](GUIDE_DEUX_PC.md), relever les périphériques avec `--liste-peripheriques`, puis consigner les essais A→B/B→A, les conditions, les pertes et les empreintes réellement mesurées.

## 21. Conclusion

La stabilisation corrige les trois écarts du premier audit, ajoute une FEC désactivable, un réassemblage audio continu borné et des transferts simulés indépendants. Les suites complètes passent : 155 tests `unittest`, puis 155 tests et 32 sous-tests avec `pytest`. Aucun essai physique n'est revendiqué : le canal acoustique réel, les mesures S/B/TEB et la validation officielle J6/J7 restent à documenter.
