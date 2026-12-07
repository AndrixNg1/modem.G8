import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
import sys
from unittest.mock import patch
import numpy as np
from scipy.io import wavfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import audio_io
from emettre import signal_message, ecrire_wav
from recevoir import recevoir_wav
from mesures_physiques import initialiser, comparer_bits_physiques

class FauxSD:
    def __init__(self): self.joue=None
    def query_devices(self,device=None):
        infos=[{"name":"mock","max_input_channels":1,"max_output_channels":1,"default_samplerate":48000},
               {"name":"sortie seule","max_input_channels":0,"max_output_channels":2,"default_samplerate":44100}]
        if device == "inexistant": raise ValueError("absent")
        if isinstance(device,int): return infos[device]
        if isinstance(device,str): return infos[0]
        return infos
    def check_input_settings(self,**kw): return None
    def check_output_settings(self,**kw): return None
    class _OutputStream:
        def __init__(self,outer,**kw): self.outer=outer; self.frames=[]; self.device=kw["device"]
        def start(self): pass
        def write(self,x): self.frames.append(x.copy())
        def stop(self): pass
        def close(self): self.outer.joue=np.concatenate(self.frames).reshape(-1),None,self.device
    class _InputStream:
        def __init__(self,outer,callback,**kw): self.outer=outer; self.callback=callback; self.blocksize=kw["blocksize"]; self.device=kw["device"]
        def start(self):
            self.outer.enregistre=self.device
            self.callback(np.zeros((self.blocksize,1),np.float32),self.blocksize,None,None)
        def stop(self): pass
        def close(self): pass
    def OutputStream(self,**kw): return self._OutputStream(self,**kw)
    def InputStream(self,**kw): return self._InputStream(self,**kw)

class TestAudioPhysique(unittest.TestCase):
    def test_stats_et_ecretage(self):
        self.assertTrue(audio_io.statistiques(np.array([1.]))["ecretage"])
        self.assertFalse(audio_io.statistiques(np.array([.5]))["ecretage"])
    def test_mock_peripheriques_jeu_acquisition(self):
        faux=FauxSD()
        with patch("audio_io._sd",return_value=faux):
            self.assertEqual(audio_io.lister_peripheriques()[0]["name"],"mock")
            self.assertIn("entrée=1",audio_io.formater_peripheriques())
            stats_lecture=audio_io.jouer(np.array([.5,-.5]),device="mock")
            self.assertEqual(stats_lecture["amplitude_max"],.5)
            self.assertEqual(stats_lecture["echantillons_emis"],2)
            x,stats=audio_io.enregistrer(.001,device="mock"); self.assertEqual(len(x),48); self.assertEqual(stats["amplitude_max"],0)
            self.assertEqual(stats["echantillons_demandes"],48)
            self.assertGreaterEqual(stats["echantillons_recus"],48)

    def test_acquisition_bornee_signale_timeout_et_overflow(self):
        class SansDonnees(FauxSD):
            class _InputStream(FauxSD._InputStream):
                def start(self):
                    self.outer.enregistre=self.device
        with patch("audio_io._sd",return_value=SansDonnees()):
            with audio_io.FluxEntreeAudio(device="mock") as flux:
                with self.assertRaisesRegex(RuntimeError,"0/48"):
                    flux.lire(48,timeout=.01)

        class Debordement(FauxSD):
            class _InputStream(FauxSD._InputStream):
                def start(self):
                    self.callback(np.zeros((self.blocksize,1),np.float32),self.blocksize,
                                  None,SimpleNamespace(input_overflow=True))
        with patch("audio_io._sd",return_value=Debordement()):
            with audio_io.FluxEntreeAudio(device="mock") as flux:
                with self.assertRaisesRegex(RuntimeError,"overflow"):
                    flux.lire(48,timeout=.01)
                self.assertEqual(flux.overflows,1)

    def test_flux_reserve_huit_secondes_pour_le_traitement_dsp(self):
        flux=audio_io.FluxEntreeAudio(fe=48000, taille_bloc=1024)
        self.assertEqual(flux.capacite_blocs, 375)
        self.assertEqual(flux._blocs.maxsize, 375)
    def test_normalisation_indices_noms_et_defaut(self):
        self.assertEqual(audio_io.normaliser_peripherique("15"),15)
        self.assertEqual(audio_io.normaliser_peripherique(" USB Audio "),"USB Audio")
        self.assertIsNone(audio_io.normaliser_peripherique(None))
        faux=FauxSD()
        with patch("audio_io._sd",return_value=faux):
            audio_io.jouer(np.array([.5]),device="0")
            self.assertEqual(faux.joue[2],0)
            audio_io.enregistrer(.001,device=None)
            with self.assertRaisesRegex(RuntimeError,"aucun canal entrée"): audio_io.enregistrer(.001,device="1")
            with self.assertRaisesRegex(RuntimeError,"introuvable"): audio_io.enregistrer(.001,device="inexistant")

    def test_selection_automatique_et_erreur_device_12(self):
        class FauxDefaults(FauxSD):
            def query_devices(self,device=None):
                infos=[
                    {"name":"default source","max_input_channels":1,"max_output_channels":0,"default_samplerate":48000},
                    {"name":"default sink","max_input_channels":0,"max_output_channels":1,"default_samplerate":48000},
                ]
                if device == 12: raise RuntimeError("Error querying device 12")
                return infos if device is None else infos[device]
        with patch("audio_io._sd",return_value=FauxDefaults()):
            self.assertEqual(audio_io.verifier_peripherique(None,entree=True),0)
            self.assertEqual(audio_io.verifier_peripherique(None,entree=False),1)
            with self.assertRaisesRegex(RuntimeError,"Error querying device 12"):
                audio_io.verifier_peripherique(12,entree=True)

    def test_erreurs_audio_et_wav_compatible(self):
        with self.assertRaises(ValueError): audio_io.jouer(np.array([1.]),volume=1)
        signal,_,p=signal_message("BONJOUR G8")
        with tempfile.TemporaryDirectory() as d:
            f=ecrire_wav(Path(d)/"x.wav",signal,p["fe"]); self.assertEqual(recevoir_wav(f)["texte"],"BONJOUR G8")
    def test_comparaison_et_csv_vides(self):
        self.assertEqual(comparer_bits_physiques([0,1,1],[0,0]),{"bits_transmis":3,"bits_recus":2,"bits_errones":2,"bits_perdus":1,"bits_inseres":0,"TEB":2/3})
        with tempfile.TemporaryDirectory() as d:
            base=initialiser(d); self.assertTrue((base/"cable").is_dir()); self.assertTrue((base/"resultats_physiques.csv").is_file())

    def test_attenuation_continue_et_echo_simple(self):
        signal,_,p=signal_message("BONJOUR G8")
        variantes=(signal*.15, signal+.03, signal+np.r_[np.zeros(80),signal[:-80]]*.15)
        with tempfile.TemporaryDirectory() as d:
            for i,signal_test in enumerate(variantes):
                f=ecrire_wav(Path(d)/f"v{i}.wav",signal_test,p["fe"])
                self.assertEqual(recevoir_wav(f)["texte"],"BONJOUR G8")
