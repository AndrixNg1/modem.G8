import hashlib
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from recevoir import recevoir_wav


ROOT = Path(__file__).resolve().parents[1]


class TestCapturesHistoriques(unittest.TestCase):
    def test_capture_g8_protegee_restaure_texte_et_integrite_du_fichier(self):
        chemin = ROOT / "test_g8_protection.wav"
        empreinte = hashlib.sha256(chemin.read_bytes()).digest()
        resultat = recevoir_wav(chemin, profil="G8", protection="basic")
        self.assertEqual(resultat["profil"], "G8")
        self.assertEqual(resultat["texte"], "BONJOUR G8")
        self.assertEqual(len(resultat["texte"]), 10)
        self.assertLessEqual(resultat["ambigus"], 1)
        self.assertEqual(hashlib.sha256(chemin.read_bytes()).digest(), empreinte)

    def test_capture_g8_officielle_hamming_est_complete_et_crc_valide(self):
        chemin = ROOT / "test_g8_officiel.wav"
        empreinte = hashlib.sha256(chemin.read_bytes()).digest()
        resultat = recevoir_wav(chemin, profil="G8", protection="basic")
        self.assertEqual(resultat["texte"], "BONJOUR G8")
        self.assertEqual(resultat["corrections_fec"], 0)
        self.assertEqual(hashlib.sha256(chemin.read_bytes()).digest(), empreinte)

    def test_capture_bruitee_g8_acoustique_signale_le_tramage_reel(self):
        with self.assertRaisesRegex(ValueError, "Erreur de tramage 8N1.*Caractère"):
            recevoir_wav(ROOT / "test_bruit.wav", profil="G8_acoustique", protection="basic")


if __name__ == "__main__":
    unittest.main()
