"""Génère le certificat TLS et la clé privée de l’annuaire avec OpenSSL."""
import argparse
import ipaddress
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def generer(ip, dossier):
    ip = ipaddress.IPv4Address(ip)
    openssl = shutil.which("openssl")
    if not openssl and os.name == "nt":
        git = shutil.which("git")
        if git:
            candidat = Path(git).resolve().parents[1] / "mingw64/bin/openssl.exe"
            if candidat.is_file():
                openssl = str(candidat)
    if not openssl:
        raise ValueError("OpenSSL introuvable. Sous Windows, installer Git pour Windows.")

    dossier = Path(dossier).resolve()
    dossier.mkdir(parents=True, exist_ok=True)
    cle, cert = dossier / "central.key", dossier / "central.crt"
    if cle.exists() or cert.exists():
        raise FileExistsError(f"Une clé ou un certificat existe déjà dans {dossier}")
    with tempfile.TemporaryDirectory(dir=dossier) as tmp:
        travail = Path(tmp)
        config = travail / "openssl.cnf"
        config.write_text(
            "[req]\ndistinguished_name=dn\nx509_extensions=ext\nprompt=no\n"
            "[dn]\nCN=central-p2p\n[ext]\nbasicConstraints=critical,CA:FALSE\n"
            "extendedKeyUsage=serverAuth\nsubjectKeyIdentifier=hash\n"
            f"subjectAltName=DNS:localhost,IP:127.0.0.1,IP:{ip}\n", encoding="ascii")
        commande = [openssl, "req", "-x509", "-newkey", "rsa:2048", "-sha256",
                    "-nodes", "-days", "365", "-config", str(config),
                    "-keyout", str(travail / cle.name), "-out", str(travail / cert.name)]
        resultat = subprocess.run(commande, capture_output=True, text=True, errors="replace")
        if resultat.returncode:
            detail = resultat.stderr.strip() or f"code {resultat.returncode}"
            raise OSError(f"Échec de la génération du certificat OpenSSL : {detail}")
        # Sous Windows, rename exige une destination inexistante.
        installer = os.rename if os.name == "nt" else os.link
        installer(travail / cle.name, cle)
        try:
            installer(travail / cert.name, cert)
        except OSError:
            cle.unlink()
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ip", nargs="?", default="127.0.0.1")
    parser.add_argument("dossier", nargs="?", default="certs")
    args = parser.parse_args()
    try:
        generer(args.ip, args.dossier)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Erreur : {exc}\n")
