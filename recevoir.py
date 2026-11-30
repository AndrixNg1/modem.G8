"""Réception WAV FSK : prétraitement, synchronisation et tramage 8N1."""
from pathlib import Path
import argparse
import sys
import time
import numpy as np
from scipy.io import wavfile
from config import FE, PROFILS
from emettre import profils
from modem_fsk import (
    energie,
    demoduler,
    estimer_seuil_activite,
    pretraiter_signal,
    synchroniser_porteuse,
)
from audio_io import enregistrer, formater_peripheriques
from trame import octet_vers_bits_8N1
from protection_trame import SYNC_BITS, decoder_trame_protegee, longueur_fil_protege


def lire_wav(chemin):
    """Lit mono/stéréo; le stéréo est moyenné et l'entier mis à l'échelle."""
    fe, donnees = wavfile.read(chemin)
    x = np.asarray(donnees)
    if np.issubdtype(x.dtype, np.integer):
        maximum = max(abs(np.iinfo(x.dtype).min), np.iinfo(x.dtype).max)
        x = x.astype(np.float64) / maximum
    else:
        x = x.astype(np.float64)
    if x.ndim == 2:
        x = x.mean(axis=1)
    elif x.ndim != 1:
        raise ValueError("WAV mono ou stéréo requis")
    return int(fe), x


def _mesurer_symbole(signal, debut, periode, f0, f1, fe):
    fin = debut + periode
    if debut < 0 or fin > len(signal):
        return None
    fenetre = signal[debut:fin]
    e0, e1 = energie(fenetre, f0, fe), energie(fenetre, f1, fe)
    return e0, e1, (e1 - e0) / (e0 + e1 + np.finfo(float).eps)


def _ajuster_caractere(signal, centre, periode_nominale, f0, f1, fe, seuil, rayon=3,
                       periode_fixee=False):
    """Ajuste la phase et la période locale sur les bits start/stop et données."""
    # La plage ±4 % couvre les échos et la dérive d'horloge, mais le score
    # pénalise fortement ses extrêmes pour ne pas accumuler un faux recalage.
    variation = 0 if periode_fixee else max(2, round(periode_nominale * .04))
    meilleur = None
    for periode in range(periode_nominale - variation, periode_nominale + variation + 1):
        if periode <= 0:
            continue
        for debut in range(max(0, centre - rayon), centre + rayon + 1):
            mesures = [_mesurer_symbole(signal, debut + k * periode, periode, f0, f1, fe)
                       for k in range(10)]
            if any(m is None for m in mesures):
                continue
            energies = [(m[0], m[1]) for m in mesures]
            niveaux = [np.sqrt(e0 + e1) for e0, e1 in energies]
            if niveaux[0] < seuil:
                continue
            confiances = [m[2] for m in mesures]
            score = -2 * confiances[0] + 2 * confiances[9] + .2 * np.mean(
                np.abs(confiances[1:9])) \
                - .05 * abs(periode - periode_nominale) \
                - .01 * abs(debut - centre)
            if meilleur is None or score > meilleur["score"]:
                meilleur = {
                    "debut": debut,
                    "periode": periode,
                    "energies": energies,
                    "bits": [int(e1 > e0) for e0, e1 in energies],
                    "confiances": confiances,
                    "score": float(score),
                    "niveau_start": float(niveaux[0]),
                }
    return meilleur


def _start_actif(signal, debut, periode, f0, f1, fe, seuil):
    mesure = _mesurer_symbole(signal, debut, periode, f0, f1, fe)
    return bool(mesure and np.sqrt(mesure[0] + mesure[1]) > seuil
                and mesure[0] > mesure[1])


def _chercher_reprise(signal, debut, periode, p, fe, seuil):
    borne = min(len(signal) - 10 * periode, debut + 12 * periode)
    for candidat in range(debut + periode, max(debut + periode, borne) + 1, max(1, periode // 4)):
        ajuste = _ajuster_caractere(signal, candidat, periode, p["f0"], p["f1"], fe, seuil, 1)
        if (ajuste and ajuste["confiances"][0] < -.15
                and ajuste["confiances"][9] > .15):
            return ajuste["debut"]
    return None


def recevoir_signal(signal, profil="G8", decoder_utf8=True, fe=FE, debug=False,
                    protection="basic", octets_attendus=None):
    """Décode une capture sans aligner les bits sur le début ni la fin du WAV."""
    p = profils(profil)
    signal = np.asarray(signal, dtype=np.float64)
    if fe != p["fe"] or fe != FE:
        raise ValueError(f"Fe WAV {fe} Hz incompatible (attendu {p['fe']} Hz)")
    if signal.ndim != 1 or not np.isfinite(signal).all():
        raise ValueError("Signal mono fini requis")
    if octets_attendus is not None and (not isinstance(octets_attendus, int) or octets_attendus < 1):
        raise ValueError("octets_attendus doit être un entier positif")
    if not np.any(np.abs(signal) > 1e-12):
        raise ValueError("Signal silencieux : aucune transmission détectée")

    brut = signal.copy()
    traite, protection_infos = pretraiter_signal(
        brut, p["f0"], p["f1"], fe, protection=protection,
        nom_profil=p["nom"], retourner_infos=True)
    seuil, bruit = estimer_seuil_activite(traite, fe)
    periode_nominale = fe // p["R"]
    if debug:
        print(f"Protection={protection}; prétraitement {p['nom']}: RMS bas de référence={bruit:.6g}, "
              f"seuil porteuse={seuil:.6g}; WAV brut conservé.", file=sys.stderr)
    min_porteuse = max(1, round(.75 * p["annonce_secondes"] * p["R"]))
    try:
        debut = synchroniser_porteuse(
            traite, p["f0"], p["f1"], p["R"], fe,
            min_porteuse_bits=min_porteuse)
        synchronisation_sensible = False
    except ValueError as strict_exc:
        # Le mot SYNC connu, vérifié juste après, permet de relâcher la
        # détection de porteuse dans un bruit modéré sans accepter une trame
        # dès cette étape. Les seuils stricts restent prioritaires.
        try:
            debut = synchroniser_porteuse(
                traite, p["f0"], p["f1"], p["R"], fe,
                min_porteuse_bits=min_porteuse,
                contraste_min=1.5, coherence_min=3.0, mot_sync=SYNC_BITS)
            synchronisation_sensible = True
        except ValueError:
            raise strict_exc
    debut_porteuse = debut
    # Les émissions nouvelles portent une alternance puis un mot connu.  Cette
    # corrélation logique élimine les verrouillages qui imiteraient seulement
    # la transition f1 -> f0. Les anciens WAV restent recevables.
    synchronisation_robuste = False
    taille = fe // p["R"]
    # L'estimation initiale peut être décalée de quelques échantillons,
    # surtout à 100 bauds. Chercher le meilleur alignement du mot connu.
    meilleur_sync = (len(SYNC_BITS) + 1, 0, debut)
    for candidat in range(max(0, debut - taille // 2),
                           min(len(traite) - len(SYNC_BITS) * taille, debut + taille // 2) + 1):
        bits_sync, _, _, _ = demoduler(
            traite[candidat:candidat + len(SYNC_BITS) * taille], p["f0"], p["f1"], p["R"], fe,
            retourner_infos=True)
        erreurs_sync = sum(a != b for a, b in zip(bits_sync, SYNC_BITS))
        score_sync = (erreurs_sync, abs(candidat - debut))
        if score_sync < meilleur_sync[:2]:
            meilleur_sync = (*score_sync, candidat)
    if meilleur_sync[0] == 0:
        synchronisation_robuste = True
        debut = meilleur_sync[2] + len(SYNC_BITS) * taille
    limite_octets = (2 * (7 + octets_attendus) if synchronisation_robuste
                     and octets_attendus is not None else octets_attendus)
    if debug:
        print(f"Porteuse f1 détectée; début estimé du start={debut} "
              f"({debut / fe:.6f} s).", file=sys.stderr)

    octets = bytearray()
    bits_recus = []
    energies_recues = []
    debuts_caracteres = []
    erreurs_tramage = []
    avertissements = []
    niveaux_starts_valides = []
    position = debut
    periode_estimee = float(periode_nominale)
    caracteres = 0
    while True:
        # Cette limite est un contrat applicatif explicite (p. ex. message de
        # démonstration connu), jamais une aide à la synchronisation ni à une
        # décision de bit. Elle évite d'interpréter la réverbération suivant
        # une fin de message déjà intégralement validée.
        if synchronisation_robuste and limite_octets is None:
            limite_octets = longueur_fil_protege(octets)
        if limite_octets is not None and len(octets) >= limite_octets:
            break
        centre = round(position)
        restant = len(traite) - centre
        # La synchronisation peut être décalée de quelques échantillons :
        # laisser l'ajustement local examiner le dernier caractère avant de
        # conclure à une troncature.
        tolerance_fin = max(24, round(.04 * periode_nominale))
        if restant < 10 * periode_nominale - tolerance_fin:
            # Une erreur de tramage déjà relevée reste l'erreur utile à
            # rapporter, même si la recherche de reprise aboutit près de la
            # fin de la capture.
            if erreurs_tramage:
                break
            if _start_actif(traite, centre, periode_nominale, p["f0"], p["f1"], fe, seuil):
                raise ValueError(
                    f"Transmission tronquée avant le caractère {caracteres + 1}: "
                    f"{max(0, restant)} échantillons après le début du bit de start")
            break

        # Dans la nouvelle trame, le mot de synchronisation fournit déjà une
        # horloge précise. Garder une période fixe évite que l'optimisation
        # locale fasse dériver artificiellement les 34 octets FEC. Une large
        # recherche de phase suit néanmoins une dérive réelle entre appareils.
        ajuste = _ajuster_caractere(
            traite, centre,
            periode_nominale if synchronisation_robuste else round(periode_estimee),
            p["f0"], p["f1"], fe, seuil,
            rayon=max(3, round(.20 * periode_nominale)) if synchronisation_robuste else 3,
            periode_fixee=synchronisation_robuste)
        if ajuste is None:
            if _start_actif(traite, centre, periode_nominale, p["f0"], p["f1"], fe, seuil):
                raise ValueError(
                    f"Transmission tronquée avant le caractère {caracteres + 1}: "
                    f"{max(0, restant)} échantillons après le début du bit de start")
            break
        if (synchronisation_robuste and limite_octets is not None
                and len(octets) + 1 == limite_octets
                and abs(ajuste["debut"] - centre) > max(8, round(.03 * periode_nominale))):
            raise ValueError(
                f"Transmission tronquée avant le caractère {caracteres + 1}: "
                "fin de symbole artificiellement avancée")
        # Un start doit être franchement f0. Le seuil historique -0,05
        # laissait les échos de la garde f1 créer de faux caractères après le
        # dernier stop valide; -0,15 conserve les starts mesurés et rejette
        # cette queue de transmission.
        if ajuste["confiances"][0] >= -.15:
            break

        bits = ajuste["bits"]
        energies = ajuste["energies"]
        confiance_stop = ajuste["confiances"][9]
        position_stop = ajuste["debut"] + 9 * ajuste["periode"]
        caracteres += 1
        debuts_caracteres.append(ajuste["debut"])
        bits_recus.extend(bits)
        energies_recues.extend(energies)

        if debug:
            print(f"Caractère {caracteres}: start={ajuste['debut']}, "
                  f"stop={position_stop}, période={ajuste['periode']} échantillons, "
                  f"bits={''.join(map(str, bits))}, "
                  f"confiance_stop={confiance_stop:.3f}.", file=sys.stderr)

        if bits[9] != 1:
            reprise = _chercher_reprise(
                traite, ajuste["debut"], ajuste["periode"], p, fe, seuil)
            detail = (
                f"Caractère {caracteres}, position={ajuste['debut']}, "
                f"bits={bits}, E0/E1 stop={energies[9][0]:.6g}/"
                f"{energies[9][1]:.6g}, confiance={confiance_stop:.3f}, "
                f"start={ajuste['debut']}, stop={position_stop}; "
                f"bit de stop 8N1 invalide"
            )
            if reprise is not None:
                detail += f"; resynchronisation possible à {reprise} (donnée précédente invalide)"
            else:
                detail += "; aucune reprise 8N1 valide détectée"
            if debug:
                print(detail, file=sys.stderr)
            # Après une série valide, une décision stop presque indécise et
            # nettement plus faible que les starts précédents est typique du
            # bruit/de la réverbération de fin de capture. Ne pas la présenter
            # comme un caractère corrompu; les inversions franches restent des
            # erreurs de tramage, donc ne sont jamais masquées.
            reference_start = float(np.median(niveaux_starts_valides)) if niveaux_starts_valides else None
            if (reference_start is not None and abs(confiance_stop) < .15
                    and ajuste["niveau_start"] < .5 * reference_start):
                caracteres -= 1
                debuts_caracteres.pop()
                del bits_recus[-10:]
                del energies_recues[-10:]
                avertissements.append("Queue de capture ambiguë ignorée après trame 8N1 valide")
                break
            erreurs_tramage.append(detail)
            if reprise is None:
                raise ValueError(f"Erreur de tramage 8N1 : {detail}")
            position = reprise
            continue

        octet = sum(bits[i + 1] << i for i in range(8))
        octets.append(octet)
        niveaux_starts_valides.append(ajuste["niveau_start"])
        if synchronisation_robuste:
            position = ajuste["debut"] + 10 * periode_nominale
        else:
            periode_estimee = (periode_estimee * (caracteres - 1) + ajuste["periode"]) / caracteres
            position = ajuste["debut"] + 10 * periode_estimee

    if not caracteres:
        raise ValueError("Porteuse détectée mais aucun caractère 8N1 complet trouvé")
    if erreurs_tramage:
        raise ValueError(
            "Erreur de tramage 8N1; données invalides/perdues après resynchronisation : "
            + " | ".join(erreurs_tramage)
        )

    trame_protegee = decoder_trame_protegee(octets)
    corrections_fec = 0
    if trame_protegee is not None:
        octets, corrections_fec = trame_protegee
        # L'API expose les bits de la charge utile, jamais les redondances.
        bits_recus = [bit for octet in octets for bit in octet_vers_bits_8N1(octet)]
    elif synchronisation_robuste:
        # Une émission ayant présenté le mot de synchronisation doit se
        # terminer par une trame FEC+CRC complète; ne jamais la livrer comme
        # un ancien flux 8N1 après une coupure.
        raise ValueError("Transmission tronquée ou trame protégée invalide")
    texte = None
    if decoder_utf8:
        try:
            texte = bytes(octets).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(f"Erreur de décodage UTF-8 : {exc}") from exc
    ambigus = sum(abs(e1 - e0) / (e0 + e1 + np.finfo(float).eps) < .10
                  for e0, e1 in energies_recues)
    return {
        "profil": p["nom"],
        "debut_echantillon": debut_porteuse,
        "debut_donnees": debut,
        "fin_echantillon": round(position),
        "debits_caracteres": debuts_caracteres,
        "bits": bits_recus,
        "ambigus": ambigus,
        "energies": energies_recues,
        "confiances": [abs(e1 - e0) / (e0 + e1 + np.finfo(float).eps)
                        for e0, e1 in energies_recues],
        "avertissements": avertissements,
        "synchronisation_robuste": synchronisation_robuste,
        "synchronisation_sensible": synchronisation_sensible,
        "corrections_fec": corrections_fec,
        "protection": protection_infos,
        "octets": bytes(octets),
        "texte": texte,
    }


def recevoir_wav(chemin, profil="G8", decoder_utf8=True, debug=False, protection="basic", octets_attendus=None):
    fe, signal = lire_wav(chemin)
    return recevoir_signal(signal, profil, decoder_utf8, fe, debug, protection, octets_attendus)


def main():
    parser = argparse.ArgumentParser(description="Récepteur WAV CPFSK + 8N1")
    parser.add_argument("wav", nargs="?")
    parser.add_argument("--profil", choices=tuple(PROFILS), default="G8")
    parser.add_argument("--sortie-octets", help="fichier de sauvegarde des octets reçus")
    parser.add_argument("--binaire", action="store_true", help="ne pas interpréter les octets comme UTF-8")
    parser.add_argument("--micro", action="store_true", help="acquérir puis décoder (pas une réception temps réel)")
    parser.add_argument("--duree", type=float, default=10.0)
    parser.add_argument("--delai-depart", type=float, default=2.0,
                        help="attente avant de commencer la capture microphone (secondes)")
    parser.add_argument("--device")
    parser.add_argument("--enregistrement", help="WAV brut acquis")
    parser.add_argument("--liste-peripheriques", action="store_true")
    parser.add_argument("--debug", action="store_true", help="afficher les mesures et la synchronisation")
    parser.add_argument("--protection", choices=("off", "basic", "advanced"), default="basic",
                        help="off=brut, basic=passe-bande historique, advanced=basic+clics isolés")
    parser.add_argument("--attendu", help="texte attendu : borne la réception après ses octets UTF-8, puis vérifie le résultat")
    a = parser.parse_args()
    if a.liste_peripheriques:
        print(formater_peripheriques())
        return
    if a.micro and a.wav:
        parser.error("choisir WAV ou --micro, pas les deux")
    if not a.micro and not a.wav:
        parser.error("WAV ou --micro requis")
    if a.delai_depart < 0:
        parser.error("--delai-depart doit être positif ou nul")
    if a.attendu is not None and a.binaire:
        parser.error("--attendu est incompatible avec --binaire")
    longueur_attendue = len(a.attendu.encode("utf-8")) if a.attendu is not None else None
    try:
        if a.micro:
            print(
                f"La capture microphone de {a.duree:g} s commencera dans {a.delai_depart:g} s. "
                f"Lancez l'émission sur l'autre PC dans {a.delai_depart:g} s ; "
                "le décodage commencera à la fin de l'enregistrement.",
                flush=True,
            )
            time.sleep(a.delai_depart)
            signal, stats = enregistrer(a.duree, FE, a.device, a.enregistrement)
            print(f"acquisition : amplitude={stats['amplitude_max']:.3f}, écrêtage={stats['ecretage']}")
            if stats["ecretage"]:
                raise ValueError(
                    "Acquisition saturée : réduire --volume à l'émission, "
                    "le volume système ou le gain du microphone avant de décoder"
                )
            resultat = recevoir_signal(signal, a.profil, not a.binaire, FE, a.debug, a.protection, longueur_attendue)
        else:
            resultat = recevoir_wav(a.wav, a.profil, not a.binaire, a.debug, a.protection, longueur_attendue)
    except (OSError, RuntimeError, ValueError) as exc:
        parser.error(str(exc))
    if a.sortie_octets:
        Path(a.sortie_octets).write_bytes(resultat["octets"])
    if a.attendu is not None and resultat["texte"] != a.attendu:
        parser.error("Le texte reçu ne correspond pas à --attendu")
    if resultat["texte"] is not None:
        print(resultat["texte"])
    else:
        print(resultat["octets"].hex())
    print(f"caractères={len(resultat['octets'])}, départ={resultat['debut_echantillon']}, "
          f"fin={resultat['fin_echantillon']}, ambigus={resultat['ambigus']}")


if __name__ == "__main__":
    main()
