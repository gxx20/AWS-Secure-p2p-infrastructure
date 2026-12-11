"""Contrôle la connexion TLS et le refus des requêtes non authentifiées."""
import socket
import ssl
from protocole import envoyer, recevoir

def main():
    ctx = ssl.create_default_context(cafile="/var/lib/p2p/certs/central.crt")
    with socket.create_connection(("127.0.0.1", 5000), 5) as raw:
        with ctx.wrap_socket(raw, server_hostname="127.0.0.1") as tls:
            with tls.makefile("rwb") as flux:
                envoyer(flux, action="chercher", mot="health")
                result = recevoir(flux)
                return 0 if result.get("ok") is False and result.get("erreur") == "Authentification nécessaire" else 1

if __name__ == "__main__":
    raise SystemExit(main())
