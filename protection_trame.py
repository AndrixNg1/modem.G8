"""Protection légère de la charge utile du modem acoustique.

Le code de Hamming (12,8) corrige une erreur de bit par octet.  Le CRC-16
final conserve la détection des erreurs multiples, que Hamming seul ne peut
pas garantir.  Ce format est local au modem audio : il ne remplace pas les
trames HDLC du module ARQ.
"""
from crc import crc16_ccitt

MAGIC = b"\xd3\x91"
VERSION = 1
# Alternance puis mot de synchronisation à faible auto-corrélation.  Le
# premier symbole est 0 : il constitue une transition non ambiguë après f1.
SYNC_BITS = [0, 1] * 8 + [1, 1, 0, 1, 0, 0, 1, 1, 0, 0, 1, 0, 1, 1, 0, 0]


def _code_hamming(octet):
    if not 0 <= octet <= 255:
        raise ValueError("Octet hors limites")
    bits = [0] * 13  # positions 1..12
    for position, bit in zip((3, 5, 6, 7, 9, 10, 11, 12),
                             ((octet >> i) & 1 for i in range(8))):
        bits[position] = bit
    for parite in (1, 2, 4, 8):
        bits[parite] = sum(bits[p] for p in range(1, 13) if p & parite) & 1
    return sum(bits[p] << (p - 1) for p in range(1, 13))


def _decoder_hamming(mot):
    if not 0 <= mot < 1 << 12:
        raise ValueError("Mot Hamming invalide")
    bits = [0] + [(mot >> i) & 1 for i in range(12)]
    syndrome = sum(parite for parite in (1, 2, 4, 8)
                   if sum(bits[p] for p in range(1, 13) if p & parite) & 1)
    if syndrome > 12:
        raise ValueError("Mot Hamming non corrigeable")
    if syndrome:
        bits[syndrome] ^= 1
    octet = sum(bits[p] << i for i, p in enumerate((3, 5, 6, 7, 9, 10, 11, 12)))
    return octet, bool(syndrome)


def encoder_trame_protegee(donnees):
    """Encapsule ``donnees`` avec longueur, CRC puis Hamming(12,8)."""
    charge = bytes(donnees)
    if len(charge) > 65535:
        raise ValueError("Charge utile limitée à 65535 octets")
    corps = MAGIC + bytes([VERSION]) + len(charge).to_bytes(2, "big") + charge
    corps += crc16_ccitt(corps).to_bytes(2, "big")
    sortie = bytearray()
    for octet in corps:
        mot = _code_hamming(octet)
        sortie.extend((mot & 0xff, mot >> 8))
    return bytes(sortie)


def decoder_trame_protegee(octets):
    """Retourne charge et nombre de corrections, ou ``None`` si format ancien."""
    x = bytes(octets)
    if len(x) < 4 or len(x) % 2:
        return None

    def decoder_mot(index):
        bas, haut = x[index * 2:index * 2 + 2]
        # Seuls 12 bits portent le mot Hamming; les quatre bits hauts du
        # second octet sont du remplissage. Ils peuvent être altérés par le
        # canal sans changer le mot et ne doivent pas faire perdre l'en-tête.
        return _decoder_hamming(bas | (haut & 0x0f) << 8)

    # Les anciens flux 8N1 ne sont pas des mots Hamming. Ne traiter comme FEC
    # qu'un préfixe décodable correspondant effectivement au marqueur.
    try:
        premier, corrige_premier = decoder_mot(0)
        second, corrige_second = decoder_mot(1)
    except ValueError:
        return None
    if bytes((premier, second)) != MAGIC:
        return None
    corrige = bytearray((premier, second))
    corrections = int(corrige_premier) + int(corrige_second)
    for index in range(2, len(x) // 2):
        octet, modifie = decoder_mot(index)
        corrige.append(octet)
        corrections += int(modifie)
    if len(corrige) < 7 or corrige[2] != VERSION:
        raise ValueError("Version de trame protégée non prise en charge")
    longueur = int.from_bytes(corrige[3:5], "big")
    if len(corrige) != 7 + longueur:
        raise ValueError("Longueur de trame protégée incohérente")
    corps, crc_recu = bytes(corrige[:-2]), int.from_bytes(corrige[-2:], "big")
    if crc16_ccitt(corps) != crc_recu:
        raise ValueError("CRC de trame protégée invalide")
    return bytes(corrige[5:-2]), corrections


def reconnaitre_trame_protegee(octets):
    """Reconnaît le MAGIC Hamming dès ses deux mots, sans inférer sa longueur."""
    x = bytes(octets)
    if len(x) < 4:
        return None
    try:
        prefixe = bytes(
            _decoder_hamming(x[i * 2] | ((x[i * 2 + 1] & 0x0f) << 8))[0]
            for i in range(2)
        )
    except ValueError:
        return False
    return prefixe == MAGIC


def longueur_fil_protege(octets):
    """Longueur totale sur le fil, dès que l'en-tête FEC est disponible."""
    x = bytes(octets)
    if len(x) < 10:
        return None
    if reconnaitre_trame_protegee(x) is not True:
        return None
    corrige = bytearray()
    try:
        for bas, haut in zip(x[:4:2], x[1:4:2]):
            octet, _ = _decoder_hamming(bas | (haut & 0x0f) << 8)
            corrige.append(octet)
    except ValueError:
        return None
    try:
        for bas, haut in zip(x[4:10:2], x[5:10:2]):
            octet, _ = _decoder_hamming(bas | (haut & 0x0f) << 8)
            corrige.append(octet)
    except ValueError:
        return None
    if corrige[2] != VERSION:
        return None
    return 2 * (7 + int.from_bytes(corrige[3:5], "big"))
