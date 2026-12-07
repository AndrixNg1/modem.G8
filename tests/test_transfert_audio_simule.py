import io
import random
import sys
import tempfile
import unittest
import zipfile
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arq import EmetteurARQ, RecepteurARQ, trame_supervision
from canal_audio_arq import TamponAudioARQ, decoder_capture, signal_trame
from transfert_audio import finaliser_reception_audio
from transfert_fichier import decoder_paquet, preparer_paquet
from trame import CTRL_DERNIERE, analyser_corps, construire_trame


class CanalAudioParBlocs:
    """Deux pairs indépendants reliés par le vrai modulateur et démodulateur."""

    publie_stats_recepteur = False

    def __init__(self, actions=(), seed=71, ack_final_perdu=False):
        self.actions = list(actions)
        self.random = random.Random(seed)
        self.remote = RecepteurARQ()
        self.temps = 0.0
        self.ack_perdus = 0
        self.ack_final_perdu = ack_final_perdu
        self.final_deja_perdu = False
        self.termine = False

    def attendre(self, secondes):
        self.temps += secondes

    def _transport(self, brute):
        signal = signal_trame(brute, "G8")
        self.temps += len(signal) / 48000
        tampon = TamponAudioARQ("G8", "off")
        position = 0
        while position < len(signal):
            taille = self.random.randint(45000, 65000)
            capture, info = tampon.ajouter(signal[position:position + taille])
            position += taille
            if capture is not None:
                return decoder_capture(capture, "G8", "off")
        return None, {"raison": "incomplet"}

    def echanger(self, trame, recepteur_inutilise=None):
        action = self.actions.pop(0) if self.actions else "ok"
        entree = trame
        derniere = bool(analyser_corps(trame[1:-1])["ctrl"] & CTRL_DERNIERE)
        if action == "crc_invalide":
            corrompue = bytearray(trame)
            corrompue[-3] ^= 1
            entree = bytes(corrompue)
        elif action == "mauvaise_adresse":
            champs = analyser_corps(trame[1:-1])
            entree = construire_trame(
                (champs["adr"] + 1) & 0xFF, champs["ctrl"], champs["donnees"])
        if action == "perte_i":
            return None
        if action == "partielle":
            signal = signal_trame(entree, "G8")
            return self._transport_signal(signal[:len(signal) // 2])[0]
        recu, info = self._transport(entree)
        if recu is None and info.get("raison") == "trame invalide":
            supervision = self.remote.recevoir(b"")
        elif recu is None:
            return None
        else:
            supervision = self.remote.recevoir(recu)
            self.termine=(not (supervision[2]&0x20)
                          and bool(analyser_corps(recu[1:-1])["ctrl"]&CTRL_DERNIERE))
        if action == "nak":
            supervision = trame_supervision(self.remote.attendu, nak=True)
        champs = analyser_corps(supervision[1:-1])
        if (self.ack_final_perdu and derniere
                and not self.final_deja_perdu):
            self.final_deja_perdu = True
            self.ack_perdus += 1
            return None
        if action == "perte_ack":
            self.ack_perdus += 1
            return None
        return self._transport(supervision)[0]

    def _transport_signal(self, signal):
        tampon = TamponAudioARQ("G8", "off")
        position = 0
        while position < len(signal):
            taille = self.random.randint(45000, 65000)
            capture, info = tampon.ajouter(signal[position:position + taille])
            position += taille
            if capture is not None:
                return decoder_capture(capture, "G8", "off")
        return None, {"raison": "incomplet"}


def _transferer(nom, contenu, actions=(), max_attempts=5, ack_final_perdu=False):
    paquet, _ = preparer_paquet(nom, contenu)
    charge = paquet + sha256(contenu).digest()
    canal = CanalAudioParBlocs(actions, ack_final_perdu=ack_final_perdu)
    emetteur = EmetteurARQ(
        canal, RecepteurARQ(), max_attempts=max_attempts)
    emetteur.transferer(charge)
    return canal, emetteur, bytes(canal.remote.donnees)


class TestTransfertAudioSimule(unittest.TestCase):
    def test_txt_png_zip_bin_et_taille_maximale_par_audio_fragmentee(self):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("payload.txt", "G8" * 40)
        png = bytes.fromhex(
            "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
            "0000000b49444154789c636000020000050001a5f645400000000049454e44ae426082")
        fichiers = {
            "court.txt": b"G8 test de transfert" * 3,
            "image.png": png,
            "archive.zip": archive.getvalue(),
            "donnees.bin": bytes(range(48)),
            "maximum.bin": random.Random(2026).randbytes(2048),
        }
        with tempfile.TemporaryDirectory() as temporaire:
            for nom, contenu in fichiers.items():
                with self.subTest(nom=nom):
                    canal, emetteur, charge_recue = _transferer(nom, contenu)
                    recu = finaliser_reception_audio(charge_recue, temporaire)
                    chemin = Path(recu["destination"])
                    self.assertEqual(chemin.read_bytes(), contenu)
                    self.assertEqual(recu["sha256"], sha256(contenu).hexdigest())
                    self.assertEqual(canal.remote.stats.octets_acceptes, len(charge_recue))
                    self.assertEqual(canal.remote.stats.statut, "EN_COURS")
                    self.assertEqual(emetteur.stats.statut, "OK")
                    self.assertTrue(canal.termine)
                    chemin.unlink()

    def test_nak_crc_partiel_mauvaise_adresse_et_ack_perdu(self):
        contenu = bytes(range(240))
        for action in ("nak", "perte_ack", "crc_invalide", "partielle",
                       "mauvaise_adresse"):
            with self.subTest(action=action):
                canal, emetteur, charge_recue = _transferer(
                    "regression.bin", contenu, [action])
                nom, reconstitue = decoder_paquet(charge_recue[:-32])
                self.assertEqual((nom, reconstitue), ("regression.bin", contenu))
                self.assertEqual(charge_recue[-32:], sha256(contenu).digest())
                self.assertEqual(emetteur.stats.statut, "OK")
                if action in ("nak", "perte_ack"):
                    self.assertGreaterEqual(canal.remote.stats.doublons_ignores, 1)
                if action == "crc_invalide":
                    self.assertGreaterEqual(canal.remote.stats.corrompues, 1)

    def test_perte_du_dernier_ack_reacquitte_le_doublon(self):
        contenu = b"dernier ack " * 8
        canal, _, charge_recue = _transferer(
            "dernier.bin", contenu, ack_final_perdu=True)
        self.assertEqual(canal.ack_perdus, 1)
        self.assertGreaterEqual(canal.remote.stats.doublons_ignores, 1)
        self.assertEqual(decoder_paquet(charge_recue[:-32]), ("dernier.bin", contenu))

    def test_abandon_cinq_tentatives_et_sha_invalide_avant_ecriture(self):
        canal = CanalAudioParBlocs(["perte_i"] * 5)
        emetteur = EmetteurARQ(canal, RecepteurARQ(), max_attempts=5)
        with self.assertRaisesRegex(RuntimeError, "5 tentatives"):
            emetteur.transferer(b"x" * 60)
        self.assertEqual(emetteur.stats.tentatives, 5)
        self.assertEqual(canal.remote.donnees, bytearray())

        contenu = b"empreinte incorrecte"
        _, _, recue = _transferer("invalide.bin", contenu)
        charge = bytearray(recue)
        charge[-1] ^= 1
        with tempfile.TemporaryDirectory() as temporaire:
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                finaliser_reception_audio(charge, temporaire)
            self.assertEqual(list(Path(temporaire).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
