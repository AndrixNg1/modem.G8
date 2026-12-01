# Suivi des jalons

- J1 : validation logicielle CRC effectuée; validation officielle enseignant à compléter.
- J2 : boucle locale et SHA-256 validés numériquement; validation officielle et matérielle à compléter.
- J3 : paramètres G8 et modulateur vérifiés par tests logiciels; transmission physique/validation enseignant à compléter.
- J4–J5 : synchronisation, FEC optionnelle, ARQ audio et I/O contrôlés ont des tests logiciels/simulés; captures historiques régressées; canal réel et S/B/TEB physique non validés.
- J6–J7 : transfert audio simulé de bout en bout avec SHA-256; essais entre deux ordinateurs et validation officielle restent à faire.
- Annexes Word externes : emplacement prévu, fichiers non récupérés.

Les résultats de simulation restent distincts des mesures acoustiques. À
−6 dB, le CSV de `mesures/module3/simulation_corrigee/` rapporte 20/20 avec
ARQ, 11/20 sans retransmission, un gain de 45 points et 13 retransmissions.
Le S/B est un AWGN simulé; aucun S/B physique ou TEB à distance n'est disponible.
