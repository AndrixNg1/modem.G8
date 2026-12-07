import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from arq import EmetteurARQ, RecepteurARQ, trame_supervision
from canal_audio_arq import (
    CanalAudioARQ, ServeurAudioARQ, TamponAudioARQ, decoder_capture, signal_trame,
)
from trame import construire_trame

class TestCanalAudioARQ(unittest.TestCase):
    def test_trame_audio_decodee_et_protection(self):
        brute=construire_trame(0x18,0,b'G8')
        for mode in ('off','basic','advanced'):
            recu,info=decoder_capture(signal_trame(brute), 'G8', mode)
            self.assertEqual(recu,brute); self.assertEqual(info['ambigus'],0)

    def test_emetteur_recoit_ack_sonore_simule(self):
        joue=[]
        def faux_jouer(signal,*args): joue.append(signal)
        def faux_acquerir(canal):
            import time
            time.sleep(canal.bascule_s)
            return trame_supervision(1),np.zeros(480),{"ecretage":False},0,0
        with patch('canal_audio_arq.jouer',faux_jouer), \
                patch.object(CanalAudioARQ,"_acquerir_ack",faux_acquerir):
            c=CanalAudioARQ('G8','basic',ecoute_ack=.01)
            e=EmetteurARQ(c,RecepteurARQ(),timeout=.01)
            e.transferer(b'G8')
        self.assertEqual(e.stats.ack,1); self.assertEqual(c.journal.etat,'ATTENTE_ACK'); self.assertTrue(joue)
        self.assertGreaterEqual(e.stats.temps_ecoute,0)
        self.assertGreaterEqual(e.stats.temps_bascule,0)
        self.assertLessEqual(e.stats.temps_bascule,.05)
        self.assertGreater(e.stats.duree_emission,0)
        self.assertLess(e.stats.temps_attente_reel,.01)
        self.assertAlmostEqual(e.stats.duree_simulee,
                               e.stats.duree_emission+.05+.01)
        self.assertEqual(e.stats.octets_acceptes,0)
        self.assertGreaterEqual(e.stats.duree_reelle,0)

    def test_timeout_audio_nest_pas_compte_deux_fois(self):
        def faux_jouer(signal,*args): return None
        def faux_acquerir(canal):
            import time
            time.sleep(.02)
            raise RuntimeError("acquisition simulée")
        with patch("canal_audio_arq.jouer",faux_jouer), \
                patch.object(CanalAudioARQ,"_acquerir_ack",faux_acquerir):
            c=CanalAudioARQ("G8","off",ecoute_ack=.01,bascule_s=.02)
            e=EmetteurARQ(c,RecepteurARQ(),timeout=.01,max_attempts=1)
            with self.assertRaises(RuntimeError):
                e.transferer(b"x")
        self.assertAlmostEqual(e.stats.duree_simulee,
                               e.stats.duree_emission+.02+.01)
        self.assertLess(e.stats.temps_attente_reel,.02)

    def test_emetteur_interrompt_ecoute_des_que_lack_est_complet(self):
        signal_ack=signal_trame(trame_supervision(1))
        class FauxFlux:
            def __init__(self,*args): self.position=0
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def lire(self,n,timeout=None):
                morceau=signal_ack[self.position:self.position+n]
                self.position+=n
                return np.pad(morceau,(0,n-len(morceau)))
        with patch("canal_audio_arq.FluxEntreeAudio",FauxFlux):
            canal=CanalAudioARQ("G8","off",ecoute_ack=3.0,bascule_s=0)
            ack,capture,_,_,_=canal._acquerir_ack()
        self.assertEqual(ack,trame_supervision(1))
        self.assertLess(len(capture)/48000,3.0)

    def test_recepteur_emet_ack_et_nak(self):
        emis=[]
        with patch('canal_audio_arq.jouer',lambda signal,*args: emis.append(signal)), patch('canal_audio_arq.time.sleep'):
            s=ServeurAudioARQ('G8','basic')
            ack=s.traiter_capture(signal_trame(construire_trame(0x18,0,b'X')))
            corrompue=bytearray(construire_trame(0x18,0,b'X')); corrompue[-3] ^= 1
            nak=s.traiter_capture(signal_trame(bytes(corrompue)))
            silence=s.traiter_capture(np.zeros(100))
        self.assertIsNotNone(ack); self.assertTrue(nak[2] & 0x20); self.assertIsNone(silence); self.assertEqual(len(emis),2)

    def test_fin_de_session_uniquement_apres_trame_finale_adressee_et_valide(self):
        with patch("canal_audio_arq.jouer",lambda *args,**kwargs:None), \
                patch("canal_audio_arq.time.sleep"):
            serveur=ServeurAudioARQ("G8","off")
            serveur.traiter_capture(signal_trame(construire_trame(0x19,0x40,b"X")))
            self.assertFalse(serveur.termine)
            serveur.traiter_capture(signal_trame(construire_trame(0x18,0x40,b"X")))
            self.assertTrue(serveur.termine)

    def test_saturation_non_normalisee(self):
        from audio_io import statistiques
        stats=statistiques(np.array([2.168,-.2],dtype=np.float32))
        self.assertAlmostEqual(stats['amplitude_max'],2.168,places=5)
        self.assertTrue(stats['ecretage'])
    def test_nan_ne_devient_pas_silence(self):
        from audio_io import statistiques
        with self.assertRaisesRegex(ValueError,'non finis'):
            statistiques(np.array([0.,np.nan]))

    def test_trames_maximales_reassemblees_depuis_blocs_et_decalages_aleatoires(self):
        rng=np.random.default_rng(20261130)
        charge=bytes(range(48))
        brute=construire_trame(0x18,0x40,charge)
        for profil in ("G8","bell103","G8_acoustique"):
            for essai in range(2):
                with self.subTest(profil=profil,essai=essai):
                    signal=signal_trame(brute,profil)
                    decalage=int(rng.integers(1,160))
                    flux=np.r_[np.zeros(decalage),signal]
                    tampon=TamponAudioARQ(profil)
                    resultat=None
                    position=0
                    while position<len(flux) and resultat is None:
                        taille=int(rng.integers(12000,30001))
                        resultat,info=tampon.ajouter(flux[position:position+taille])
                        position+=taille
                    self.assertIsNotNone(resultat,info)
                    trame,info=decoder_capture(resultat,profil)
                    self.assertEqual(trame,brute)
                    self.assertLessEqual(len(tampon.signal),tampon.max_samples)

    def test_trame_partielle_ne_declenche_pas_de_nak(self):
        emissions=[]
        brute=construire_trame(0x18,0,b"fragment")
        signal=signal_trame(brute)
        with patch("canal_audio_arq.jouer",lambda audio,*args:emissions.append(audio)), \
                patch("canal_audio_arq.time.sleep"):
            serveur=ServeurAudioARQ("G8","basic")
            self.assertIsNone(serveur.traiter_bloc(signal[:len(signal)//2]))
            self.assertEqual(emissions,[])
            self.assertEqual(serveur.recepteur.stats.nak_emis,0)

    def test_porteuse_encore_en_cours_reste_incomplete_jusquau_sync_et_crc(self):
        """Une annonce prolongée ne doit ni être décodée ni provoquer un NAK."""
        brute=construire_trame(0x18,0,b"porteuse")
        signal=signal_trame(brute)
        periode=48000 // 300
        tampon=TamponAudioARQ("G8", "basic")

        # Les 90 symboles f1 d'annonce sont présents, mais ni SYNC ni fanion
        # ne le sont encore. Le serveur doit simplement poursuivre l'écoute.
        capture,info=tampon.ajouter(signal[:90 * periode])
        self.assertIsNone(capture)
        self.assertEqual(info["raison"], "incomplet")

        position=90 * periode
        while position < len(signal) and capture is None:
            capture,info=tampon.ajouter(signal[position:position + 4000])
            position += 4000
        self.assertIsNotNone(capture, info)
        recu,info=decoder_capture(capture,"G8","basic")
        self.assertEqual(recu,brute)
        self.assertEqual(info["raison"], "ok")

    def test_tampon_audio_borne_la_memoire_et_compte_les_echantillons_evictions(self):
        tampon=TamponAudioARQ("G8","off",max_samples=1600)
        tampon.ajouter(np.zeros(2400))
        self.assertEqual(len(tampon.signal),1600)
        self.assertEqual(tampon.echantillons_rejetes,800)

    def test_serveur_accumule_les_blocs_dune_entree_audio_continue(self):
        class FauxFlux:
            def __init__(self,signal):
                self.signal=signal; self.position=0; self.echantillons_recus=0
                self.overflows=0; self.suspensions=0; self.reprises=0
            def lire(self,n,timeout=None):
                bloc=self.signal[self.position:self.position+n]
                if len(bloc)!=n: raise RuntimeError("fin de test")
                self.position+=n; self.echantillons_recus+=n
                return bloc
            def suspendre(self): self.suspensions+=1
            def reprendre(self): self.reprises+=1
        brute=construire_trame(0x18,0,b"continu")
        flux=FauxFlux(signal_trame(brute))
        serveur=ServeurAudioARQ("G8","off")
        reponses=[]
        with patch("canal_audio_arq.jouer",lambda audio,*args:reponses.append(audio)), \
                patch("canal_audio_arq.time.sleep"):
            while flux.position<len(flux.signal) and not serveur.recepteur.donnees:
                serveur.ecouter_une_fois(.1,flux=flux)
        self.assertEqual(bytes(serveur.recepteur.donnees),b"continu")
        self.assertEqual(len(reponses),1)
        self.assertEqual((flux.suspensions,flux.reprises),(1,1))

    def test_compteur_acquisitions_invalides_est_consecutif_et_conserve_detail(self):
        serveur=ServeurAudioARQ("G8", "off")
        class FluxEnErreur:
            echantillons_recus=0
            overflows=0
            def lire(self, *_args, **_kwargs):
                raise RuntimeError("source PipeWire indisponible")
        serveur.ecouter_une_fois(.01, flux=FluxEnErreur())
        self.assertEqual(serveur.acquisitions_invalides, 1)
        self.assertEqual(serveur.derniere_erreur_acquisition,
                         "source PipeWire indisponible")

        # Une fenêtre réellement acquise réinitialise le compteur : trois
        # échecs séparés par une lecture valide ne doivent pas terminer la
        # session.
        with patch("canal_audio_arq.enregistrer", return_value=(np.zeros(480), {"ecretage": False})):
            serveur.ecouter_une_fois(.01, flux=object())
        self.assertEqual(serveur.acquisitions_invalides, 0)
        self.assertIsNone(serveur.derniere_erreur_acquisition)

if __name__=='__main__': unittest.main()
