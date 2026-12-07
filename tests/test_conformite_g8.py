import inspect
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import arq
import config
from crc import crc16_ccitt
from emmettre import encoder_message, signal_message
from modem_fsk import energie, moduler
from protection_trame import SYNC_BITS, decoder_trame_protegee
from recevoir import recevoir_signal
from transfert_fichier import simuler_fichier
from trame import (
    FANION,
    FANION_BITS,
    CTRL_DERNIERE,
    CTRL_SUPERVISION,
    analyser_corps,
    bit_destuffing,
    bit_stuffing,
    bits_8E2_vers_octets,
    bits_8N1_vers_octets,
    construire_trame,
    octet_vers_bits_8E2,
    octet_vers_bits_8N1,
    trame_vers_bits,
)


class TestConformiteG8(unittest.TestCase):
    def test_parametres_officiels_et_profil_par_defaut(self):
        profil = config.profil()
        self.assertEqual(config.GROUPE, "G8")
        self.assertEqual(config.ADRESSE, 0x18)
        self.assertEqual((profil["f0"], profil["f1"]), (7400, 7600))
        self.assertEqual(profil["R"], 300)
        self.assertEqual(profil["fe"], 48000)
        self.assertEqual(profil["format"], "8N1")
        self.assertEqual(config.AMPLITUDE, 0.5)
        self.assertEqual(config.N, 48)
        self.assertEqual(signal_message("G8")[2]["nom"], "G8")

    def test_debit_duree_et_echantillons_par_bit(self):
        self.assertEqual(config.SAMPLES_PER_BIT, 160)
        self.assertEqual(config.FE // config.R, 160)
        self.assertAlmostEqual(config.BIT_DURATION * 1000, 3.333, places=3)
        self.assertAlmostEqual(1 / config.BIT_DURATION, 300.0)
        self.assertAlmostEqual(config.R, 300.0)  # un bit CPFSK par symbole

    def test_bande_occupee_theorique_officielle_800_hz(self):
        self.assertEqual(config.BANDWIDTH_THEORIQUE, 800)

    def test_frequences_reellement_emises_et_amplitude(self):
        for bit, freq_utile, freq_autre in (
            (0, config.F0, config.F1),
            (1, config.F1, config.F0),
        ):
            signal = moduler([bit], config.F0, config.F1, config.R, config.FE)
            self.assertEqual(len(signal), 160)
            self.assertAlmostEqual(len(signal) / config.FE, 1 / 300)
            self.assertLessEqual(float(np.max(np.abs(signal))), 0.5)
            self.assertGreater(energie(signal, freq_utile, config.FE),
                               energie(signal, freq_autre, config.FE))

    def test_porteuse_annonce_et_motif_de_synchronisation(self):
        signal, bits, profil = signal_message("G8")
        nb_bits_annonce = round(profil["annonce_secondes"] * profil["R"])
        self.assertEqual(nb_bits_annonce, 90)
        self.assertAlmostEqual(nb_bits_annonce / profil["R"], 0.3)
        self.assertEqual(bits[:nb_bits_annonce], [1] * 90)
        self.assertEqual(bits[nb_bits_annonce:nb_bits_annonce + len(SYNC_BITS)],
                         SYNC_BITS)
        self.assertEqual(len(SYNC_BITS), 32)
        self.assertEqual(len(signal), len(bits) * 160)

    def test_profils_experimentaux_et_bell103_ne_remplacent_pas_g8(self):
        acoustique = config.profil("G8_acoustique")
        bell = config.profil("bell103")
        self.assertEqual((acoustique["f0"], acoustique["f1"], acoustique["R"]),
                         (1800, 3600, 100))
        self.assertEqual((bell["f0"], bell["f1"], bell["R"]),
                         (1070, 1270, 300))
        self.assertEqual(config.profil()["nom"], "G8")
        self.assertEqual(signal_message("G8")[2]["nom"], "G8")

    def test_crc_ccitt_false_et_vecteur_de_reference(self):
        self.assertEqual(config.CRC_POLYNOME, 0x1021)
        self.assertEqual(config.CRC_INIT, 0xFFFF)
        self.assertEqual(crc16_ccitt(b"123456789"), 0x29B1)

    def test_tramage_8n1_8e2_et_hdlc_fanions_stuffing(self):
        octet = 0x55
        self.assertEqual(bits_8N1_vers_octets(octet_vers_bits_8N1(octet)),
                         bytes([octet]))
        self.assertEqual(bits_8E2_vers_octets(octet_vers_bits_8E2(octet)),
                         bytes([octet]))
        self.assertEqual(FANION, 0x7E)
        self.assertEqual(FANION_BITS, [0, 1, 1, 1, 1, 1, 1, 0])
        suite = [1] * 5 + [0, 1, 1, 1, 1, 1]
        self.assertEqual(bit_destuffing(bit_stuffing(suite)), suite)

        trame_i = construire_trame(config.ADRESSE, CTRL_DERNIERE, b"G8")
        self.assertEqual((trame_i[0], trame_i[-1]), (0x7E, 0x7E))
        analyse = analyser_corps(trame_i[1:-1])
        self.assertEqual((analyse["adr"], analyse["donnees"]), (0x18, b"G8"))
        self.assertEqual(len(trame_vers_bits(trame_i)), 8 + len(trame_i[1:-1]) * 8 + 8)
        construire_trame(config.ADRESSE, 0, bytes(48))
        with self.assertRaises(ValueError):
            construire_trame(config.ADRESSE, 0, bytes(49))
        self.assertIsNone(decoder_trame_protegee(trame_i))

    def test_arq_timeout_et_limite_par_defaut(self):
        self.assertEqual(arq.ARQ_TIMEOUT, 3.0)
        self.assertEqual(arq.ARQ_MAX_ATTEMPTS, 5)
        emetteur = arq.EmetteurARQ(arq.CanalSimule(), arq.RecepteurARQ())
        self.assertEqual(emetteur.timeout, 3.0)
        self.assertEqual(emetteur.max_attempts, 5)
        experimental = arq.EmetteurARQ(
            arq.CanalSimule(), arq.RecepteurARQ(), experimental_timeout=1.5)
        self.assertEqual(experimental.timeout, 1.5)
        one_attempt = arq.EmetteurARQ(
            arq.CanalSimule(), arq.RecepteurARQ(), max_attempts=1)
        self.assertEqual(one_attempt.max_attempts, 1)

    def test_arq_refuse_un_plafond_superieur_a_cinq(self):
        with self.assertRaises(ValueError):
            arq.EmetteurARQ(arq.CanalSimule(), arq.RecepteurARQ(),
                            max_attempts=6)

    def test_trames_i_ack_nak_adresse_sequence_et_crc(self):
        trame_i = construire_trame(config.ADRESSE, 0x40, b"donnees")
        i = arq._analyse(trame_i)
        self.assertEqual((i["adr"], i["longueur"], i["donnees"]),
                         (0x18, 7, b"donnees"))
        ack = arq._analyse(arq.trame_supervision(1))
        nak = arq._analyse(arq.trame_supervision(1, nak=True))
        self.assertEqual(ack["adr"], 0x18)
        self.assertEqual(ack["longueur"], 0)
        self.assertTrue(ack["ctrl"] & CTRL_SUPERVISION)
        self.assertFalse(ack["ctrl"] & arq.CTRL_NAK)
        self.assertEqual(ack["ctrl"] & 1, 1)
        self.assertTrue(nak["ctrl"] & CTRL_SUPERVISION)
        self.assertTrue(nak["ctrl"] & arq.CTRL_NAK)
        self.assertEqual(nak["ctrl"] & 1, 1)

    def test_sha256_est_verifie_dans_les_transferts_simules(self):
        with tempfile.TemporaryDirectory() as dossier:
            source = Path(dossier) / "g8.txt"
            source.write_bytes(b"fichier G8")
            resultat = simuler_fichier(source, Path(dossier) / "recu")
        self.assertTrue(resultat["identiques"])
        self.assertEqual(resultat["sha256_original"], resultat["sha256_recu"])

    def test_fec_peut_etre_desactive_pour_le_message_8n1(self):
        self.assertIn("fec", inspect.signature(signal_message).parameters)
        self.assertEqual(inspect.signature(signal_message).parameters["fec"].default, "off")
        _, bits, profil = signal_message("G8", fec="off")
        donnees = bits[round(profil["annonce_secondes"] * profil["R"])
                       + len(SYNC_BITS):]
        self.assertEqual(donnees, encoder_message("G8"))

    def test_fec_optionnelle_et_compatibilite_bell103_dans_les_deux_sens(self):
        for fec in ("off", "hamming"):
            with self.subTest(fec=fec):
                signal, _, _ = signal_message("Bell 103", "bell103", fec=fec)
                resultat = recevoir_signal(signal, "bell103")
                self.assertEqual(resultat["texte"], "Bell 103")
                self.assertEqual(resultat["profil"], "bell103")


if __name__ == "__main__":
    unittest.main()
