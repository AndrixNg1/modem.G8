import hashlib
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from recevoir import recevoir_wav


ROOT = Path(__file__).resolve().parents[1]


class TestCapturesFinalesG8(unittest.TestCase):
    def test_captures_reelles_sont_synchronisees_sans_accepter_une_trame_invalide(self):
        for nom in ("test_final_g8.wav", "test_final_g8_fec.wav"):
            chemin = ROOT / nom
            with self.subTest(capture=nom):
                empreinte = hashlib.sha256(chemin.read_bytes()).digest()
                resultats = {}
                for mode in ("off", "basic", "advanced"):
                    try:
                        resultats[mode] = recevoir_wav(
                            chemin, decoder_utf8=False, protection=mode)
                    except ValueError as exc:
                        resultats[mode] = exc

                self.assertIsInstance(resultats["off"], ValueError)
                self.assertIsInstance(resultats["basic"], ValueError)
                self.assertIsInstance(resultats["advanced"], ValueError)
                for mode in ("basic", "advanced"):
                    self.assertNotIn(
                        "Porteuse f1 suivie d'un bit de start f0 introuvable",
                        str(resultats[mode]),
                    )
                    self.assertTrue(
                        "Erreur de tramage 8N1" in str(resultats[mode])
                        or "Trame Hamming tronquée" in str(resultats[mode])
                        or "Transmission tronquée" in str(resultats[mode]),
                        str(resultats[mode]),
                    )
                self.assertEqual(hashlib.sha256(chemin.read_bytes()).digest(), empreinte)


if __name__ == "__main__":
    unittest.main()
