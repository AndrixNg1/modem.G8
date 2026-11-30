import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from protection_trame import SYNC_BITS, decoder_trame_protegee, encoder_trame_protegee
from emettre import signal_message
from modem_fsk import ajouter_bruit
from recevoir import recevoir_signal


class TestProtectionTrame(unittest.TestCase):
    def test_hamming_corrige_une_erreur_par_mot(self):
        wire = bytearray(encoder_trame_protegee(b"BONJOUR G8"))
        wire[6] ^= 0b00100000
        charge, corrections = decoder_trame_protegee(wire)
        self.assertEqual(charge, b"BONJOUR G8")
        self.assertEqual(corrections, 1)

    def test_crc_rejette_erreurs_multiples(self):
        wire = bytearray(encoder_trame_protegee(b"G8"))
        wire[10] ^= 0b00000011
        with self.assertRaisesRegex(ValueError, "CRC"):
            decoder_trame_protegee(wire)

    def test_sync_commence_par_transition_et_est_non_vide(self):
        self.assertEqual(SYNC_BITS[0], 0)
        self.assertGreaterEqual(len(SYNC_BITS), 32)

    def test_remplissage_hamming_bruite_n_empeche_pas_la_longueur(self):
        wire = bytearray(encoder_trame_protegee(b"BONJOUR G8"))
        wire[1] |= 0x80  # bit de remplissage, hors des 12 bits de Hamming
        charge, _ = decoder_trame_protegee(wire)
        self.assertEqual(charge, b"BONJOUR G8")

    def test_trame_protegee_recue_avec_bruit_modere(self):
        signal, _, _ = signal_message("BONJOUR G8", "G8_acoustique")
        bruit = ajouter_bruit(signal, -3, seed=2027)
        resultat = recevoir_signal(bruit, "G8_acoustique")
        self.assertEqual(resultat["texte"], "BONJOUR G8")


if __name__ == "__main__":
    unittest.main()
