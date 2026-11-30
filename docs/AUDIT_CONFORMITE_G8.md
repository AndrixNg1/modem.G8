# Audit final — conformité aux paramètres officiels G8

**Date :** 30 novembre 2026  
**Périmètre :** code source et tests présents après les corrections DSP/FEC  
**Méthode :** inspection statique, lecture des chemins d'exécution, sondes Python
sur les profils et le modulateur, puis tests ciblés et suite complète. Aucun
matériel audio n'a été sollicité et aucun code de production n'a été modifié
pour cet audit.

## Résumé

Les paramètres d'émission G8, le CRC, le tramage, les fanions HDLC et les
trames I/ACK/NAK sont conformes dans les chemins logiciels testés. Le profil
par défaut reste G8; les profils expérimentaux sont explicitement nommés.
Hamming ne modifie pas les trames TLM-HDLC/ARQ ni les encodeurs élémentaires
8N1/8E2, et la réception conserve un chemin de repli pour les anciennes
trames binaires.

Trois non-conformités sont détectées et reproduites par les nouveaux tests :

1. La constante `BANDWIDTH_THEORIQUE` vaut **1000 Hz**, contre les **800 Hz**
   spécifiés.
2. `signal_message` applique Hamming sans option `fec=False`; la FEC n'est
   donc pas désactivable pour ce format de message.
3. La limite ARQ par défaut est cinq, mais une valeur `max_attempts` supérieure
   à cinq est acceptée par l'API et permet de dépasser ce plafond.

La suite complète se termine sur **139 tests, 136 réussis et 3 échecs**,
correspondant exactement à ces trois non-conformités. Les résultats décrivent
le logiciel et des simulations uniquement, pas la conformité physique ni
l'interopérabilité acoustique.

## Tableau de conformité

Dans la colonne « Valeur réellement utilisée », les valeurs d'émission
proviennent des dictionnaires de profils utilisés par `signal_message`,
`CanalFSK` et `CanalAudioARQ`, et non seulement des alias de configuration.
Les liens de code pointent vers les fichiers et lignes concernés.

| Paramètre/exigence | Valeur officielle | Valeur réellement utilisée | Code (fichier:ligne) | Test et résultat | Statut |
|---|---:|---|---|---|---|
| Groupe | G8 | `GROUPE="G8"` | [config.py](../config.py#L2) | `test_parametres_officiels_et_profil_par_defaut` — réussi | CONFORME |
| Adresse | `0x18` | `0x18` par défaut des trames et récepteurs ARQ | [config.py](../config.py#L3), [arq.py](../arq.py#L18) | `test_trames_i_ack_nak_adresse_sequence_et_crc` — réussi | CONFORME |
| Fréquence f0 | 7400 Hz | G8: 7400 Hz; énergie de modulation maximale à f0 sur un symbole 0 | [config.py](../config.py#L10), [modem_fsk.py](../modem_fsk.py#L7-L30) | `test_frequences_reellement_emises_et_amplitude` — réussi | CONFORME |
| Fréquence f1 | 7600 Hz | G8: 7600 Hz; énergie de modulation maximale à f1 sur un symbole 1 | [config.py](../config.py#L10), [modem_fsk.py](../modem_fsk.py#L7-L30) | `test_frequences_reellement_emises_et_amplitude` — réussi | CONFORME |
| Rapidité | 300 bauds | G8: 300 symboles/s | [config.py](../config.py#L10), [modem_fsk.py](../modem_fsk.py#L7-L26) | `test_debit_duree_et_echantillons_par_bit` — réussi | CONFORME |
| Débit binaire de modulation | 300 bit/s | Un bit binaire par symbole FSK, donc 300 bit/s brut | [modem_fsk.py](../modem_fsk.py#L7-L26) | `test_debit_duree_et_echantillons_par_bit` — réussi | CONFORME |
| Débit utile | Distinct du débit brut | Inférieur à 300 bit/s avec 8N1, annonces, synchronisation, FEC et tramage | [emmettre.py](../emmettre.py#L21-L41), [trame.py](../trame.py#L32-L39) | Vérification du format et du nombre de bits; aucun débit physique mesuré | NON VÉRIFIÉ |
| Échantillonnage | 48000 Hz | 48000 Hz dans les profils et valeur par défaut du modulateur | [config.py](../config.py#L5-L15), [modem_fsk.py](../modem_fsk.py#L7) | `test_parametres_officiels_et_profil_par_defaut` et `test_frequences_reellement_emises_et_amplitude` — réussis | CONFORME |
| Amplitude nominale | 0,5 | Le signal modulé est multiplié par `AMPLITUDE=0.5`; un test d'émission à 2 bits donne 320 échantillons, crête ≤ 0,5 | [config.py](../config.py#L6), [modem_fsk.py](../modem_fsk.py#L30) | `test_frequences_reellement_emises_et_amplitude` — réussi | CONFORME |
| Échantillons par bit | 160 | `48000 // 300 = 160` | [config.py](../config.py#L28), [modem_fsk.py](../modem_fsk.py#L22-L26) | `test_debit_duree_et_echantillons_par_bit` — réussi | CONFORME |
| Durée d'un bit | 3,333 ms | `1/300 s = 3,333333… ms` | [config.py](../config.py#L27) | `test_debit_duree_et_echantillons_par_bit` — réussi à 3 décimales | CONFORME |
| Bande occupée théorique | 800 Hz | Calcul effectif `2*(7600-7400)+2*300 = 1000 Hz` | [config.py](../config.py#L29) | `test_bande_occupee_theorique_officielle_800_hz` — **échec : 1000 != 800** | NON CONFORME |
| Porteuse d'annonce G8 | 0,3 s | 90 symboles 1 à 300 bauds, soit 0,3 s avant le motif SYNC | [config.py](../config.py#L10), [emmettre.py](../emmettre.py#L13-L35) | `test_porteuse_annonce_et_motif_de_synchronisation` — réussi | CONFORME |
| Détection de l'annonce | Détecter le préambule transmis | Le récepteur exige au minimum `round(0.75*0.3*300)=68` symboles f1; émission conserve 90 | [recevoir.py](../recevoir.py#L123-L137) | `test_synchronisation_silences_et_decalage` — réussi; seuil inférieur à l'annonce complète | CONFORME |
| Charge utile maximale HDLC | 48 octets | `N=48`, contrôle `len(donnees)>N` dans `construire_trame` | [config.py](../config.py#L4), [trame.py](../trame.py#L75-L82) | `test_tramage_8n1_8e2_et_hdlc_fanions_stuffing` — accepte 48, rejette 49 | CONFORME |
| CRC | CRC-16/CCITT-FALSE | Poly `0x1021`, init `0xFFFF`, sans réflexion ni XOR final | [crc.py](../crc.py#L1-L16), [config.py](../config.py#L7-L8) | `test_crc_ccitt_false_et_vecteur_de_reference` — réussi | CONFORME |
| Polynôme CRC | `0x1021` | `0x1021` | [config.py](../config.py#L7), [crc.py](../crc.py#L1-L15) | `test_crc_ccitt_false_et_vecteur_de_reference` — réussi | CONFORME |
| Initialisation CRC | `0xFFFF` | `0xFFFF` par défaut; argument `init` reste surchargeable explicitement | [config.py](../config.py#L8), [crc.py](../crc.py#L5) | `test_crc_ccitt_false_et_vecteur_de_reference` — réussi | CONFORME |
| Vecteur CRC | `123456789 → 0x29B1` | `0x29B1` | [crc.py](../crc.py#L18-L21) | `test_crc_ccitt_false_et_vecteur_de_reference` — réussi; assertion du script aussi | CONFORME |
| Tramage 8N1 | start + 8 bits LSB-first + stop | 10 bits par octet; fonction encodeur et décodeur présents | [trame.py](../trame.py#L32-L34), [trame.py](../trame.py#L42-L54) | `test_tramage_8n1_8e2_et_hdlc_fanions_stuffing` — réussi; anciennes trames binaires testées par `test_boucles_utf8_longue_et_binaire` | CONFORME |
| Tramage 8E2 | start + 8 bits + parité paire + 2 stops | 12 bits; parité et stops contrôlés | [trame.py](../trame.py#L36-L39), [trame.py](../trame.py#L56-L68) | `test_tramage_8n1_8e2_et_hdlc_fanions_stuffing` — aller-retour réussi | CONFORME |
| TLM-HDLC | adresse, contrôle, longueur, données, CRC, fanions | Présent; CRC couvre adresse à données | [trame.py](../trame.py#L75-L82), [trame.py](../trame.py#L125-L138) | `test_trames_i_ack_nak_adresse_sequence_et_crc` — réussi | CONFORME |
| Fanion HDLC | `0x7E` | Octet `0x7E`, bits LSB-first `[0,1,1,1,1,1,1,0]` | [trame.py](../trame.py#L12-L13) | `test_tramage_8n1_8e2_et_hdlc_fanions_stuffing` — réussi | CONFORME |
| Bit stuffing | Insérer 0 après cinq 1 consécutifs dans le corps | Implémenté sur le corps, fanions exclus | [trame.py](../trame.py#L85-L116), [trame.py](../trame.py#L118-L123) | `test_tramage_8n1_8e2_et_hdlc_fanions_stuffing` — insertion/retrait réussi | CONFORME |
| ARQ | Stop-and-wait | Une I en attente de supervision avant séquence suivante; retransmission en cas d'échec | [arq.py](../arq.py#L66-L97) | `test_normal`, `test_perte_i`, `test_perte_ack_doublon`, `test_nak` — réussis | CONFORME |
| Timeout ARQ par défaut | 3 s | `ARQ_TIMEOUT=3.0`, utilisé par `EmetteurARQ` et par défaut au transfert audio | [arq.py](../arq.py#L6-L7), [arq.py](../arq.py#L67), [transfert_audio.py](../transfert_audio.py#L12) | `test_arq_timeout_et_limite_par_defaut` — réussi | CONFORME |
| Maximum de tentatives ARQ | 5 par trame | Valeur par défaut 5; l'API accepte explicitement `max_attempts=6` ou davantage | [arq.py](../arq.py#L7), [arq.py](../arq.py#L67-L68), [arq.py](../arq.py#L81) | `test_arq_refuse_un_plafond_superieur_a_cinq` — **échec : aucun rejet** | NON CONFORME |
| ACK | Trame de supervision, N(R), longueur nulle | Adresse 0x18, contrôle supervision, CRC valide et prochain numéro attendu | [arq.py](../arq.py#L18-L20), [arq.py](../arq.py#L30-L44) | `test_trames_i_ack_nak_adresse_sequence_et_crc` — réussi | CONFORME |
| NAK | Trame de supervision, indicateur NAK, longueur nulle | Bit `0x20` ajouté au contrôle supervision; CRC recalculé | [arq.py](../arq.py#L8), [arq.py](../arq.py#L18-L20) | `test_trames_i_ack_nak_adresse_sequence_et_crc` — réussi | CONFORME |
| Trame I | Données en trame HDLC | Adresse, contrôle de séquence/dernière trame, longueur, charge, CRC et fanions | [arq.py](../arq.py#L76-L82), [trame.py](../trame.py#L75-L82) | `test_trames_i_ack_nak_adresse_sequence_et_crc` — réussi | CONFORME |
| Semi-duplex audio | I puis écoute ACK/NAK; récepteur répond après écoute | Émission, bascule puis acquisition; récepteur traite I puis émet la supervision | [canal_audio_arq.py](../canal_audio_arq.py#L68-L94), [canal_audio_arq.py](../canal_audio_arq.py#L96-L116) | `test_emetteur_recoit_ack_sonore_simule` et `test_recepteur_emet_ack_et_nak` — réussis avec mocks | CONFORME |
| Validation physique du canal semi-duplex | Échange I/ACK/NAK réel entre appareils | Aucun échange acoustique physique n'a été exécuté dans cet audit | [canal_audio_arq.py](../canal_audio_arq.py#L68-L116), [GUIDE_DEUX_PC.md](./GUIDE_DEUX_PC.md) | Tests avec mocks seulement; essai entre deux PC non effectué | NON VÉRIFIÉ |
| SHA-256 transfert | Comparaison avant/après reconstruction | Empreinte de 32 octets incluse par `transfert_audio`; vérification à la réception; aussi comparée en simulation fichier FSK | [transfert_audio.py](../transfert_audio.py#L12-L25), [transfert_audio.py](../transfert_audio.py#L40-L49), [transfert_fichier.py](../transfert_fichier.py#L67-L74) | `test_sha256_est_verifie_dans_les_transferts_simules` et `test_fichiers_complets_arq_fsk_sha256` — réussis en simulation | CONFORME |
| G8 profil par défaut | G8 officiel | `profil()`, émission, réception, ARQ et CLI choisissent G8 par défaut | [config.py](../config.py#L19), [emmettre.py](../emmettre.py#L37-L38), [recevoir.py](../recevoir.py#L100), [main.py](../main.py#L21) | `test_parametres_officiels_et_profil_par_defaut` — réussi | CONFORME |
| G8_acoustique | Profil expérimental seulement | 1800/3600 Hz, 100 bauds; sélection explicite par nom | [config.py](../config.py#L12-L14) | `test_profils_experimentaux_et_bell103_ne_remplacent_pas_g8` — réussi | CONFORME |
| Bell 103 | 1070/1270 Hz, 300 bauds | Valeurs du profil Bell; aucun remplacement implicite du G8 par défaut | [config.py](../config.py#L15-L16) | `test_profils_experimentaux_et_bell103_ne_remplacent_pas_g8` — réussi; échanges intergroupes physiques non réalisés | NON VÉRIFIÉ |
| DSP et fréquences émises | Le DSP ne doit pas déplacer f0/f1 | Le prétraitement est sur la voie de réception/canal; l'émetteur passe les fréquences du profil directement à `moduler` | [emmettre.py](../emmettre.py#L37-L43), [protection_signal.py](../protection_signal.py#L138-L163), [canal_fsk.py](../canal_fsk.py#L24-L49) | `test_frequences_reellement_emises_et_amplitude` — réussi; tests de prétraitement existants — réussis | CONFORME |
| Préambule et synchronisation | Porteuse d'annonce G8 0,3 s et validation du motif complet | 90 bits f1 émis puis 32 bits `SYNC_BITS`; le récepteur vérifie une correspondance exacte et choisit l'alignement le plus proche | [emmettre.py](../emmettre.py#L13-L35), [recevoir.py](../recevoir.py#L123-L162), [protection_trame.py](../protection_trame.py#L14) | `test_porteuse_annonce_et_motif_de_synchronisation`, `test_bell103_troncature_silence_et_tramage_invalide` — réussis | CONFORME |
| FEC désactivable | Hamming doit pouvoir être désactivé pour revenir au message 8N1 sans wrapper | Aucun argument `fec` dans `signal_message`; Hamming est appliqué systématiquement sur ce chemin | [emmettre.py](../emmettre.py#L37-L43) | `test_fec_peut_etre_desactive_pour_le_message_8n1` — **échec : paramètre absent** | NON CONFORME |
| FEC et formats officiels | Aucun changement des sérialiseurs 8N1/8E2 ni des trames HDLC/ARQ | Sérialiseurs génériques inchangés; FEC autonome séparée; `decoder_trame_protegee` renvoie `None` sur une trame HDLC non FEC | [trame.py](../trame.py#L32-L39), [protection_trame.py](../protection_trame.py#L43-L95), [arq.py](../arq.py#L18-L20) | `test_tramage_8n1_8e2_et_hdlc_fanions_stuffing`, `test_trame_officielle_hdlc_reste_sans_hamming` — réussis | CONFORME |
| Anciennes trames binaires | Le format historique 8N1 doit rester décodable | Le décodeur renvoie `None` si MAGIC Hamming absent, puis le flux reste traité comme ancien; le test de boucle binaire couvre 256 octets | [protection_trame.py](../protection_trame.py#L57-L77), [recevoir.py](../recevoir.py#L301-L315) | `test_boucles_utf8_longue_et_binaire` — réussi dans la suite complète | CONFORME |
| Paramètres expérimentaux | Pas de substitution silencieuse des valeurs officielles | Profil choisi explicitement; défauts des API G8; profils expérimentaux distincts | [config.py](../config.py#L10-L19), [emmettre.py](../emmettre.py#L37-L38), [canal_audio_arq.py](../canal_audio_arq.py#L33-L42) | `test_parametres_officiels_et_profil_par_defaut`, `test_profils_experimentaux_et_bell103_ne_remplacent_pas_g8` — réussis | CONFORME |

## Corrections proposées — non appliquées

1. **Bande théorique :** confirmer la formule normative associée à la valeur
   exigée, puis aligner `BANDWIDTH_THEORIQUE` et ses graphiques/tests sur
   800 Hz. L'expression actuellement codée produit bien 1000 Hz.
2. **Plafond ARQ :** dans `EmetteurARQ.__init__`, refuser une valeur
   `max_attempts > ARQ_MAX_ATTEMPTS` (ou borner explicitement l'exécution à
   cinq) et couvrir la validation des paramètres transférés depuis
   `transfert_fichier`.
3. **FEC optionnelle :** ajouter un choix explicite `fec` à `signal_message`
   (et au CLI/WAV si nécessaire). Le chemin `fec=False` doit émettre les
   octets 8N1 historiques; le chemin activé peut garder le format protégé.
   Ne pas placer Hamming dans `trame.py`, `arq.py` ou le format officiel
   TLM-HDLC.
4. **Annonce côté réception :** le transmetteur envoie bien 90 symboles f1,
   mais la synchronisation ne requiert que 68 symboles. Si la conformité
   impose une annonce complète à la réception, remplacer le seuil à 75 % par
   le nombre total de symboles attendu; cela peut réduire la tolérance aux
   captures tronquées.

## Résultat exact des tests

Commande complète :

```text
python -m unittest discover -s tests -v
Ran 139 tests in 69.204s
FAILED (failures=3)
```

Échecs ajoutés par cet audit :

- `test_arq_refuse_un_plafond_superieur_a_cinq` — la limite six est acceptée.
- `test_bande_occupee_theorique_officielle_800_hz` — résultat 1000 Hz au lieu
  de 800 Hz.
- `test_fec_peut_etre_desactive_pour_le_message_8n1` — option FEC absente.

Les **136 autres tests réussissent**. La suite actuelle vérifie notamment les
fréquences générées, le nombre d'échantillons, le préambule, les trames
HDLC/ARQ, le CRC et le SHA-256 simulé. Les tests de communication audio
utilisent des mocks; aucun résultat physique, échange intergroupes, TEB
acoustique, bande mesurée ou validation enseignant ne peut être conclu de
cet audit.
