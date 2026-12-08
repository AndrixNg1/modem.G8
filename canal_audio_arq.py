"""Transport ARQ semi-duplex par audio, distinct du canal FSK simulé.

Chaque trame HDLC est modulée sur haut-parleur, puis le pair répond par une
trame de supervision dans sa propre fenêtre d'émission. Aucun réseau ni fichier
partagé ne participe à l'échange.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
import time
import numpy as np
from arq import RecepteurARQ
from audio_io import FluxEntreeAudio, enregistrer, jouer, statistiques
from emettre import profils
from modem_fsk import demoduler, moduler, pretraiter_signal, synchroniser_porteuse
from trame import FANION_BITS, analyser_flux, trame_vers_bits
from config import N
from scipy.io import wavfile
from canal_fsk import SYNC

ETATS = ("IDLE", "TRANSMISSION_I", "ATTENTE_ACK", "RECEPTION_I", "VALIDATION_CRC",
         "EMISSION_ACK", "EMISSION_NAK", "RETRANSMISSION", "TERMINE", "ABANDON")

@dataclass
class JournalAudio:
    etat: str = "IDLE"
    evenements: list = field(default_factory=list)
    bits_ambigus: int = 0
    saturation: bool = False
    temps_audio: float = 0.0
    duree_emission: float = 0.0
    temps_bascule: float = 0.0
    temps_ecoute: float = 0.0
    temps_traitement: float = 0.0
    duree_reelle: float = 0.0
    def changer(self, etat, detail=""):
        if etat not in ETATS: raise ValueError("État audio ARQ inconnu")
        self.etat=etat; self.evenements.append((time.monotonic(), etat, detail))


def signal_trame(brute, profil="G8"):
    """Annonce f1 + synchronisation connue + flux HDLC brut + garde f1."""
    p=profils(profil)
    bits=[1]*round(p['annonce_secondes']*p['R']) + SYNC + trame_vers_bits(brute)
    bits += [1]*max(1,round(p['garde_fin_secondes']*p['R']))
    return moduler(bits,p['f0'],p['f1'],p['R'],p['fe'])


def decoder_capture(signal, profil="G8", protection="basic"):
    """Extrait une unique trame HDLC; retourne ``None`` sans candidat valide."""
    p=profils(profil); x=np.asarray(signal,dtype=float)
    if x.ndim != 1 or not np.isfinite(x).all(): raise ValueError("Capture mono finie requise")
    if not np.any(np.abs(x)>1e-12): return None, {"ambigus":0,"raison":"silence"}
    periode=p['fe']//p['R']
    y=pretraiter_signal(x,p['f0'],p['f1'],p['fe'],protection=protection,nom_profil=p['nom'])
    try:
        # Le premier 0 de SYNC est précédé du premier 1 de SYNC : remonter
        # d'une période pour démoduler la séquence complète sans alignement connu.
        start=synchroniser_porteuse(y,p['f0'],p['f1'],p['R'],p['fe'],
                                    min_porteuse_bits=max(1,round(.75*p['annonce_secondes']*p['R'])))
    except ValueError as exc:
        raison = "incomplet" if len(x) < (round(.75*p['annonce_secondes']*p['R'])+1)*periode else str(exc)
        return None, {"ambigus":0,"raison":raison}
    debut=max(0,start-periode)
    bits,ambigus,_,_=demoduler(y[debut:],p['f0'],p['f1'],p['R'],p['fe'],True)
    indices=[i for i in range(len(bits)-len(SYNC)+1) if bits[i:i+len(SYNC)]==SYNC]
    if not indices:
        rayon=max(1,round(.75*periode))
        bas=max(0,start-rayon)
        haut=min(len(y)-len(SYNC)*periode,start+rayon)
        if haut < bas:
            return None, {"ambigus":sum(ambigus),"raison":"incomplet"}
        scores=[]
        for candidat in range(bas,haut+1,4):
            bits_sync=demoduler(y[candidat:candidat+len(SYNC)*periode],
                                p['f0'],p['f1'],p['R'],p['fe'])
            erreurs=sum(a!=b for a,b in zip(bits_sync,SYNC))
            scores.append((erreurs,abs(candidat-start),candidat))
        if not scores:
            return None, {"ambigus":sum(ambigus),"raison":"incomplet"}
        _,_,coarse=min(scores)
        raffinage=range(max(bas,coarse-4),min(haut,coarse+4)+1)
        meilleur=min(
            (sum(a!=b for a,b in zip(demoduler(
                y[c:c+len(SYNC)*periode],p['f0'],p['f1'],p['R'],p['fe']),SYNC)),
              abs(c-start),c)
            for c in raffinage)
        if meilleur[0] != 0:
            return None, {"ambigus":sum(ambigus),"raison":"sync/HDLC/CRC invalide"}
        start=meilleur[2]
        debut=max(0,start-periode)
        bits,ambigus,_,_=demoduler(y[debut:],p['f0'],p['f1'],p['R'],p['fe'],True)
        indices=[i for i in range(len(bits)-len(SYNC)+1)
                 if bits[i:i+len(SYNC)]==SYNC]
    trame_incomplete = False
    for i in indices:
        bits_trame=bits[i+len(SYNC):]
        fanions=[j for j in range(len(bits_trame)-len(FANION_BITS)+1)
                 if bits_trame[j:j+len(FANION_BITS)]==FANION_BITS]
        if len(fanions)<2:
            trame_incomplete = True
            continue
        fin_bits=fanions[1]+len(FANION_BITS)
        consomme=min(len(x), debut+(i+len(SYNC)+fin_bits)*periode)
        trames, erreurs=analyser_flux(bits_trame[:fin_bits])
        if len(trames)==1 and not erreurs:
            from trame import construire_trame
            t=trames[0]
            return construire_trame(t['adr'],t['ctrl'],t['donnees']), {
                "ambigus":sum(ambigus),"raison":"ok","echantillons_consommes":consomme}
        return None, {"ambigus":sum(ambigus),"raison":"trame invalide",
                      "echantillons_consommes":consomme}
    raison = "incomplet" if trame_incomplete or not indices else "sync/HDLC/CRC invalide"
    return None, {"ambigus":sum(ambigus),"raison":raison}


class TamponAudioARQ:
    """Tampon à mémoire bornée qui conserve les fragments jusqu'à une trame complète."""

    def __init__(self, profil="G8", protection="basic", max_samples=None):
        self.profil=profils(profil); self.protection=protection
        p=self.profil
        taille=p["fe"]//p["R"]
        bits_corps=(N+5)*8
        bits_max=(round(p["annonce_secondes"]*p["R"])+len(SYNC)
                  +16+bits_corps+(bits_corps+4)//5
                  +round(p["garde_fin_secondes"]*p["R"]))
        self.max_samples=(bits_max*taille+2*p["fe"]) if max_samples is None else max_samples
        if not isinstance(self.max_samples,int) or isinstance(self.max_samples,bool) or self.max_samples < taille:
            raise ValueError("Capacité du tampon trop petite")
        self.signal=np.empty(0,dtype=np.float64)
        self.echantillons_rejetes=0

    def ajouter(self, bloc):
        x=np.asarray(bloc,dtype=np.float64)
        if x.ndim!=1 or not np.isfinite(x).all():
            raise ValueError("Bloc audio mono et fini requis")
        if x.size >= self.max_samples:
            self.echantillons_rejetes+=len(self.signal)+len(x)-self.max_samples
            self.signal=x[-self.max_samples:].copy()
        elif x.size:
            excedent=max(0,len(self.signal)+len(x)-self.max_samples)
            if excedent:
                self.signal=self.signal[excedent:]
                self.echantillons_rejetes+=excedent
            self.signal=np.concatenate((self.signal,x))
        if not len(self.signal):
            return None, {"ambigus":0,"raison":"silence"}
        bits_min=(round(.75*self.profil["annonce_secondes"]*self.profil["R"])
                  +1+len(SYNC))
        seuil_min=bits_min*(self.profil["fe"]//self.profil["R"])
        if len(self.signal)<seuil_min:
            return None, {"ambigus":0,"raison":"incomplet"}
        trame,info=decoder_capture(self.signal,self.profil["nom"],self.protection)
        consomme=info.get("echantillons_consommes",0)
        capture=self.signal.copy() if trame is not None or consomme else None
        if consomme:
            self.signal=self.signal[min(consomme,len(self.signal)):]
        elif trame is None and info.get("raison")=="Porteuse f1 suivie d'un bit de start f0 introuvable":
            if len(self.signal)>seuil_min:
                self.signal=self.signal[-seuil_min:]
        return capture,info


class CanalAudioARQ:
    """Côté émetteur : joue I puis écoute exclusivement la réponse ACK/NAK."""
    def __init__(self, profil="G8", protection="basic", entree_audio=None, sortie_audio=None,
                 ecoute_ack=3.0, bascule_s=.05, sauvegarde_wav=None):
        if protection not in {"off","basic","advanced"}: raise ValueError("Protection invalide")
        if ecoute_ack <= 0 or bascule_s < 0: raise ValueError("Délais audio invalides")
        self.profil=profil; self.protection=protection; self.entree_audio=entree_audio; self.sortie_audio=sortie_audio
        self.ecoute_ack=ecoute_ack; self.bascule_s=bascule_s; self.sauvegarde_wav=sauvegarde_wav
        self.temps=0.; self.ack_perdus=0; self.journal=JournalAudio(); self._contexte=None
        self.publie_stats_recepteur=False
        self.temps_attente_reel=0.0
        self._credit_ecoute=0.0
        self._credit_ecoute_simulee=0.0
        self._debut_monotonic=None
    def definir_tentative(self, bloc, tentative): self._contexte=(bloc,tentative)
    def attendre(self, secondes):
        deja_attendu=min(secondes,self._credit_ecoute)
        deja_simule=min(secondes,self._credit_ecoute_simulee)
        self._credit_ecoute=0.0
        self._credit_ecoute_simulee=0.0
        restant=max(0.0,secondes-deja_attendu)
        if restant:
            debut=time.monotonic()
            time.sleep(restant)
            self.temps_attente_reel+=time.monotonic()-debut
        self.temps+=max(0.0,secondes-deja_simule)
        if self._debut_monotonic is not None:
            self.journal.duree_reelle=time.monotonic()-self._debut_monotonic

    def _acquerir_ack(self):
        fe=profils(self.profil)["fe"]
        total_max=round(self.ecoute_ack*fe)
        taille_bloc=max(1,round(.1*fe))
        tampon=TamponAudioARQ(self.profil,self.protection)
        morceaux=[]
        lus=0
        ack=None
        infos_decode={"ambigus":0}
        temps_traitement=0.0
        debut=time.monotonic()
        limite=debut+self.ecoute_ack+1.0
        with FluxEntreeAudio(fe,self.entree_audio) as flux:
            if self.bascule_s:
                time.sleep(self.bascule_s)
            while lus<total_max:
                n=min(taille_bloc,total_max-lus)
                restant=limite-time.monotonic()
                if restant<=0:
                    raise RuntimeError(
                        f"Timeout d'acquisition ACK après {lus}/{total_max} échantillons")
                bloc=flux.lire(n,timeout=min(restant,max(.5,n/fe+.5)))
                morceaux.append(bloc)
                lus+=len(bloc)
                debut_calcul=time.monotonic()
                capture,info=tampon.ajouter(bloc)
                temps_traitement+=time.monotonic()-debut_calcul
                infos_decode=info
                if capture is not None:
                    debut_calcul=time.monotonic()
                    ack,info_decode=decoder_capture(capture,self.profil,self.protection)
                    temps_traitement+=time.monotonic()-debut_calcul
                    infos_decode=info_decode
                    if ack is not None or info_decode["raison"]=="trame invalide":
                        break
        signal=np.concatenate(morceaux) if morceaux else np.empty(0,dtype=np.float32)
        stats=statistiques(signal)
        if self.sauvegarde_wav:
            chemin=Path(self.sauvegarde_wav)
            chemin.parent.mkdir(parents=True,exist_ok=True)
            wavfile.write(chemin,fe,np.asarray(signal,dtype=np.float32))
        return ack,signal,stats,infos_decode.get("ambigus",0),temps_traitement

    def echanger(self, trame, recepteur_inutilise=None):
        debut_echange=time.monotonic()
        if self._debut_monotonic is None:
            self._debut_monotonic=debut_echange
        self.journal.changer("TRANSMISSION_I", f"trame={self._contexte}")
        emission=signal_trame(trame,self.profil)
        fe=profils(self.profil)['fe']
        jouer(emission,fe,self.sortie_audio)
        duree_emission=len(emission)/fe
        self.journal.duree_emission+=duree_emission
        self.journal.temps_audio+=duree_emission
        self.temps+=duree_emission
        self.journal.changer("ATTENTE_ACK")
        debut_acquisition=time.monotonic()
        try:
            ack,capture,stats,ambigus,temps_traitement=self._acquerir_ack()
        except (RuntimeError, ValueError) as exc:
            self.temps += self.bascule_s+self.ecoute_ack
            ecoule=time.monotonic()-debut_acquisition
            bascule=min(self.bascule_s,ecoule)
            ecoute=max(0.0,ecoule-bascule)
            self.journal.temps_bascule+=bascule
            self.journal.temps_ecoute+=ecoute
            self.journal.temps_audio+=self.bascule_s+self.ecoute_ack
            self._credit_ecoute=ecoute
            self._credit_ecoute_simulee=self.ecoute_ack
            self.journal.duree_reelle=time.monotonic()-self._debut_monotonic
            self.journal.changer("IDLE", f"acquisition ACK invalide: {exc}")
            self.ack_perdus += 1
            return None
        bascule=min(self.bascule_s,time.monotonic()-debut_acquisition)
        ecoute=len(capture)/fe
        self.temps+=bascule+ecoute
        self.journal.temps_bascule+=bascule
        self.journal.temps_ecoute+=ecoute
        self.journal.temps_audio+=bascule+ecoute
        self._credit_ecoute=ecoute
        self._credit_ecoute_simulee=ecoute
        self.journal.saturation |= stats['ecretage']
        self.journal.bits_ambigus+=ambigus
        self.journal.temps_traitement+=temps_traitement
        self.journal.duree_reelle=time.monotonic()-self._debut_monotonic
        if ack is None: self.ack_perdus += 1; return None
        return ack


class ServeurAudioARQ:
    """Côté récepteur : écoute une capture, valide, puis émet ACK ou NAK."""
    def __init__(self, profil="G8", protection="basic", entree_audio=None, sortie_audio=None, bascule_s=.05):
        self.profil=profil; self.protection=protection; self.entree_audio=entree_audio; self.sortie_audio=sortie_audio
        self.bascule_s=bascule_s; self.recepteur=RecepteurARQ(); self.journal=JournalAudio(); self.termine=False; self.acquisitions_invalides=0
        # Ce compteur protège contre un périphérique/routage réellement en
        # panne. Il doit représenter des échecs *consécutifs*, et non le
        # cumul de fenêtres intermittentes sur une longue session.
        self.derniere_erreur_acquisition=None
        self.tampon=TamponAudioARQ(profil,protection)
    def traiter_capture(self, capture):
        self.journal.changer("RECEPTION_I")
        brute,info=decoder_capture(capture,self.profil,self.protection); self.journal.bits_ambigus += info['ambigus']
        if brute is None:
            # Un candidat synchronisé mais HDLC/CRC invalide mérite un NAK;
            # silence et absence de porteuse restent simplement IDLE.
            if info['raison'] == "trame invalide":
                reponse=self.recepteur.recevoir(b"")
                self.journal.changer("EMISSION_NAK",info['raison'])
                time.sleep(self.bascule_s); jouer(signal_trame(reponse,self.profil),profils(self.profil)['fe'],self.sortie_audio)
                return reponse
            self.journal.changer("IDLE",info['raison']); return None
        self.journal.changer("VALIDATION_CRC")
        reponse=self.recepteur.recevoir(brute)
        self.journal.changer("EMISSION_ACK" if not (reponse[2]&0x20) else "EMISSION_NAK")
        time.sleep(self.bascule_s); jouer(signal_trame(reponse,self.profil),profils(self.profil)['fe'],self.sortie_audio)
        from arq import _analyse
        try:
            trame_validee=_analyse(brute)
            self.termine=(not (reponse[2]&0x20)
                          and trame_validee["adr"]==self.recepteur.adresse
                          and bool(trame_validee["ctrl"]&0x40))
        except ValueError: pass
        return reponse
    def traiter_bloc(self, bloc):
        capture,info=self.tampon.ajouter(bloc)
        if capture is None:
            self.journal.changer("IDLE",info["raison"])
            return None
        return self.traiter_capture(capture)

    def ecouter_une_fois(self, duree, chemin=None, flux=None):
        try:
            capture,stats=enregistrer(duree,profils(self.profil)['fe'],self.entree_audio,
                                      chemin,flux=flux,delai_initial=self.bascule_s if flux is None else 0)
        except (RuntimeError, ValueError) as exc:
            self.acquisitions_invalides += 1
            self.derniere_erreur_acquisition = str(exc)
            self.journal.changer("IDLE", f"acquisition invalide: {exc}")
            return None
        self.acquisitions_invalides = 0
        self.derniere_erreur_acquisition = None
        self.journal.saturation |= stats['ecretage']
        candidate,info=self.tampon.ajouter(capture)
        if candidate is None:
            self.journal.changer("IDLE",info["raison"])
            return None
        if flux is None:
            return self.traiter_capture(candidate)
        flux.suspendre()
        try:
            return self.traiter_capture(candidate)
        finally:
            flux.reprendre()
