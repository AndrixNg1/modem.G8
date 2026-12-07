"""Entrées/sorties Sounddevice pour les essais physiques, sans DSP modem."""
from pathlib import Path
import queue
import threading
import time
import math
import numpy as np
from scipy.io import wavfile
from config import FE

def _sd():
    try:
        import sounddevice
        return sounddevice
    except (ImportError, OSError) as exc:
        raise RuntimeError(f"Sounddevice/PortAudio indisponible : {exc}") from exc

def normaliser_peripherique(device):
    """Convertit un index CLI numérique en entier, sans altérer un nom."""
    if device is None: return None
    if isinstance(device, bool): raise ValueError("Identifiant de périphérique invalide")
    if isinstance(device, int):
        if device < 0: raise ValueError("Indice de périphérique négatif")
        return device
    if isinstance(device, str):
        valeur=device.strip()
        if not valeur: raise ValueError("Nom de périphérique vide")
        return int(valeur) if valeur.isdigit() else valeur
    raise ValueError("Périphérique : indice entier, nom ou None attendu")

def lister_peripheriques():
    """Retourne les périphériques PortAudio; aucun périphérique par défaut imposé."""
    return _sd().query_devices()

def formater_peripheriques():
    """Liste lisible : index, nom, canaux et fréquence par défaut."""
    lignes=[]
    for index,info in enumerate(lister_peripheriques()):
        lignes.append(f"{index:>3} | {info['name']} | entrée={info['max_input_channels']} | "
                      f"sortie={info['max_output_channels']} | Fe défaut={info['default_samplerate']:.0f} Hz")
    return "\n".join(lignes) or "Aucun périphérique PortAudio détecté."

def verifier_peripherique(device=None, entree=False, fe=FE):
    sd=_sd(); device=normaliser_peripherique(device); role="entrée" if entree else "sortie"
    if device is None:
        # Certains serveurs PipeWire exposent un défaut PortAudio à -1. Dans
        # ce cas, choisir explicitement leur source/sortie par défaut.
        cible = "default source" if entree else "default sink"
        for index, info in enumerate(sd.query_devices()):
            canaux = info.get("max_input_channels" if entree else "max_output_channels", 0)
            if canaux and info.get("name", "").strip().lower() == cible:
                device = index
                break
    if device is not None:
        try: info=sd.query_devices(device)
        except Exception as exc:
            choix=f"indice {device}" if isinstance(device,int) else repr(device)
            raise RuntimeError(f"Périphérique {role} introuvable ({choix}) : {exc}") from exc
        canaux=info.get("max_input_channels" if entree else "max_output_channels",0)
        if canaux < 1:
            raise RuntimeError(f"Périphérique {device!r} incompatible : aucun canal {role} disponible")
    try:
        if entree: sd.check_input_settings(device=device, channels=1, samplerate=fe)
        else: sd.check_output_settings(device=device, channels=1, samplerate=fe)
    except Exception as exc:
        raise RuntimeError(f"Périphérique {device!r} incompatible {fe} Hz mono en {role} : {exc}") from exc
    return device

def statistiques(signal):
    # Ne jamais convertir silencieusement NaN/Inf en valeurs audio : ce sont
    # des buffers/acquisitions invalides, pas du silence ni une saturation.
    with np.errstate(invalid="ignore", over="ignore"):
        x=np.asarray(signal,dtype=np.float64)
    if x.ndim != 1: raise ValueError("Signal mono requis")
    invalides=int(np.count_nonzero(~np.isfinite(x)))
    if invalides:
        raise ValueError(f"Acquisition invalide : {invalides}/{len(x)} échantillons non finis")
    maximum=float(np.max(np.abs(x))) if x.size else 0.0
    # Un pic isolé à pleine échelle (clic de périphérique, transitoire) ne
    # dégrade pas nécessairement une trame.  On ne qualifie d'écrêtage que
    # celui qui persiste sur au moins 0,1 % de la capture.
    echantillons_ecretes=int(np.count_nonzero(np.abs(x) >= .999))
    ecretage = maximum >= .999 and (
        len(x) <= 10 or echantillons_ecretes >= max(3, int(np.ceil(.001 * len(x))))
    )
    return {"echantillons":len(x),"amplitude_max":maximum,"ecretage":ecretage,
            "echantillons_ecretes":echantillons_ecretes}


class FluxEntreeAudio:
    """Flux d'entrée continu avec comptage exact et attente bornée."""

    def __init__(self, fe=FE, device=None, taille_bloc=1024,
                 reserve_secondes=8.0):
        if fe <= 0 or taille_bloc <= 0:
            raise ValueError("Fréquence et taille de bloc positives requises")
        if not np.isfinite(reserve_secondes) or reserve_secondes <= 0:
            raise ValueError("Réserve d'acquisition positive et finie requise")
        self.fe = fe
        self.device = device
        self.taille_bloc = taille_bloc
        # La démodulation et les contrôles HDLC/CRC prennent ponctuellement
        # plus d'une seconde. À 48 kHz, les 64 blocs de 1024 échantillons
        # précédents ne couvraient que 1,36 s : le callback PortAudio pouvait
        # remplir la file pendant ce calcul, puis rendre la session ARQ
        # irrécupérable. Huit secondes restent une mémoire bornée (~1,5 Mio
        # en float32 mono) tout en laissant la réception rattraper ce retard.
        self.capacite_blocs = max(64, math.ceil(fe * reserve_secondes / taille_bloc))
        self._blocs = queue.Queue(maxsize=self.capacite_blocs)
        self._pending = np.empty((0, 1), dtype=np.float32)
        self._erreur = None
        self._stream = None
        self.echantillons_recus = 0
        self.overflows = 0
        self._verrou = threading.Lock()

    @staticmethod
    def _overflow(status):
        return bool(getattr(status, "input_overflow", False)) or "input overflow" in str(status).lower()

    def _callback(self, indata, frames, time_info, status):
        if self._overflow(status):
            with self._verrou:
                self.overflows += 1
                self._erreur = "overflow PortAudio en acquisition"
            return
        bloc = np.asarray(indata, dtype=np.float32)
        if bloc.ndim != 2 or bloc.shape[1] != 1 or len(bloc) != frames:
            with self._verrou:
                self._erreur = "bloc PortAudio de forme ou longueur invalide"
            return
        if not np.isfinite(bloc).all():
            with self._verrou:
                self._erreur = "bloc PortAudio contenant NaN/Inf"
            return
        try:
            self._blocs.put_nowait(bloc.copy())
            with self._verrou:
                self.echantillons_recus += frames
        except queue.Full:
            with self._verrou:
                self.overflows += 1
                self._erreur = "tampon d'acquisition saturé"

    def __enter__(self):
        self.device = verifier_peripherique(self.device, True, self.fe)
        self.reprendre()
        return self

    def reprendre(self):
        if self._stream is not None:
            return
        sd = _sd()
        try:
            self._stream = sd.InputStream(
                samplerate=self.fe, channels=1, dtype="float32",
                device=self.device, blocksize=self.taille_bloc,
                callback=self._callback)
            self._stream.start()
        except Exception as exc:
            if self._stream is not None:
                self._stream.close()
                self._stream = None
            raise RuntimeError(f"Erreur PortAudio en ouverture de l'entrée : {exc}") from exc

    def suspendre(self):
        if self._stream is None:
            return
        erreur_fermeture = None
        try:
            self._stream.stop()
        except Exception as exc:
            erreur_fermeture = exc
        try:
            self._stream.close()
        except Exception as exc:
            if erreur_fermeture is None:
                erreur_fermeture = exc
        self._stream = None
        if erreur_fermeture is not None:
            raise RuntimeError(f"Erreur PortAudio à la fermeture de l'entrée : {erreur_fermeture}") from erreur_fermeture

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            self.suspendre()
        except RuntimeError as erreur:
            if exc_type is not None:
                raise RuntimeError(f"{exc_type.__name__} pendant l'acquisition; {erreur}") from exc_value
            raise
        return False

    def lire(self, echantillons, timeout=None):
        if self._stream is None:
            raise RuntimeError("Flux d'entrée non ouvert")
        if not isinstance(echantillons, int) or echantillons < 1:
            raise ValueError("Nombre d'échantillons positif requis")
        borne = timeout if timeout is not None else max(1.0, echantillons / self.fe + 1.0)
        if not np.isfinite(borne) or borne <= 0:
            raise ValueError("Timeout d'acquisition positif et fini requis")
        fin = time.monotonic() + borne
        sortie = np.zeros((echantillons, 1), dtype=np.float32)
        copie = 0
        while copie < echantillons:
            with self._verrou:
                erreur = self._erreur
            if erreur:
                raise RuntimeError(
                    f"Acquisition audio incomplète : {copie}/{echantillons} échantillons; {erreur}")
            if len(self._pending):
                pris = min(echantillons - copie, len(self._pending))
                sortie[copie:copie + pris] = self._pending[:pris]
                self._pending = self._pending[pris:]
                copie += pris
                continue
            restant = fin - time.monotonic()
            if restant <= 0:
                break
            try:
                self._pending = self._blocs.get(timeout=restant)
            except queue.Empty:
                break
        if copie != echantillons:
            raise RuntimeError(
                f"Acquisition audio incomplète : {copie}/{echantillons} échantillons reçus "
                f"avant le timeout de {borne:g} s")
        resultat = sortie[:, 0]
        statistiques(resultat)
        return resultat


def jouer(signal, fe=FE, device=None, volume=1.0):
    x=np.asarray(signal,dtype=np.float64)
    if x.ndim != 1 or not np.isfinite(x).all() or not 0 < volume <= 1 or fe <= 0:
        raise ValueError("Signal mono fini et volume dans ]0,1] requis")
    sortie=x*volume
    if statistiques(sortie)["ecretage"]: raise ValueError("Gain refusé : écrêtage de l'émission")
    device=verifier_peripherique(device,False,fe); sd=_sd()
    stream = None
    ecrit = 0
    try:
        stream = sd.OutputStream(
            samplerate=fe, channels=1, dtype="float32", device=device,
            blocksize=0)
        stream.start()
        for debut in range(0, len(sortie), 4096):
            bloc = sortie[debut:debut + 4096].astype(np.float32).reshape(-1, 1)
            stream.write(bloc)
            ecrit += len(bloc)
        stream.stop()
        stream.close()
    except Exception as exc:
        erreurs_fermeture = []
        if stream is not None:
            for operation in (stream.stop, stream.close):
                try:
                    operation()
                except Exception as fermeture:
                    erreurs_fermeture.append(str(fermeture))
        detail_fermeture = ("; fermeture: " + "; ".join(erreurs_fermeture)
                            if erreurs_fermeture else "")
        raise RuntimeError(
            f"Erreur PortAudio en lecture : {ecrit}/{len(sortie)} échantillons écrits : "
            f"{exc}{detail_fermeture}") from exc
    resultats = statistiques(sortie)
    resultats["echantillons_emis"] = ecrit
    return resultats

def enregistrer(duree, fe=FE, device=None, chemin=None, flux=None, timeout=None,
                delai_initial=0.0):
    if not np.isfinite(duree) or duree <= 0 or fe <= 0:
        raise ValueError("Durée et fréquence positives et finies requises")
    if not np.isfinite(delai_initial) or delai_initial < 0:
        raise ValueError("Délai initial positif et fini requis")
    n=int(round(duree*fe))
    if flux is None:
        with FluxEntreeAudio(fe, device) as flux_entree:
            if delai_initial:
                time.sleep(delai_initial)
            signal = flux_entree.lire(n, timeout)
            recus = flux_entree.echantillons_recus
            overflows = flux_entree.overflows
    else:
        signal = flux.lire(n, timeout)
        recus = flux.echantillons_recus
        overflows = flux.overflows
    if chemin:
        chemin=Path(chemin); chemin.parent.mkdir(parents=True,exist_ok=True)
        wavfile.write(chemin,fe,np.asarray(signal,dtype=np.float32))
    resultats = statistiques(signal)
    resultats.update(echantillons_demandes=n, echantillons_recus=recus,
                     incomplet=recus < n, overflows=overflows)
    return np.asarray(signal,dtype=np.float32), resultats
