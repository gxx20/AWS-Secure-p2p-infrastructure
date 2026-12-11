"""Interface de démonstration locale avec Alice, Bob et Chloé. Lancer avec python main.py."""
import json
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter.scrolledtext import ScrolledText
from tkinter import filedialog, messagebox, simpledialog, ttk
from contextlib import ExitStack
from pathlib import Path

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from central import Annuaire
from certificat import generer
from pair import publier
from protocole import requete
from transfert import Partage, ServiceFichiers, telecharger


DOCUMENTS = {
    "adressage.txt": ("Adressage IPv4", "Un préfixe /24 réserve 24 bits pour le réseau."),
    "dns.txt": ("Résolution DNS", "Un enregistrement A associe un nom à une adresse IPv4."),
    "ethernet.txt": ("Trames Ethernet", "Une trame Ethernet contient les adresses MAC source et destination."),
    "routage.txt": ("Routage IP", "Un routeur choisit la route dont le préfixe correspondant est le plus long."),
    "tcp.txt": ("Transport TCP", "TCP fournit un flux d’octets fiable et ordonné."),
}


def preparer_alice(dossier):
    dossier.mkdir()
    catalogue = {}
    for nom, (titre, contenu) in DOCUMENTS.items():
        (dossier / nom).write_text(f"{titre}\n\n{contenu}\n", encoding="utf8")
        catalogue[nom] = f"Fiche de cours : {titre}"
    (dossier / "catalogue.json").write_text(json.dumps(catalogue, ensure_ascii=False), encoding="utf8")


def servir(pile, serveur):
    pile.enter_context(serveur)
    thread = threading.Thread(target=serveur.serve_forever, kwargs={"poll_interval": 0.05})
    thread.start()
    pile.callback(thread.join)
    pile.callback(serveur.shutdown)
    return serveur


def connecter_pair(pile, central, contexte, nom, dossier, mot, inscrire=False):
    sock = pile.enter_context(socket.create_connection(central.server_address, timeout=10))
    tls = pile.enter_context(contexte.wrap_socket(sock, server_hostname="localhost"))
    flux = pile.enter_context(tls.makefile("rwb"))
    requete(flux, "inscrire" if inscrire else "connexion", nom=nom, mot=mot)
    service = servir(pile, ServiceFichiers(("127.0.0.1", 0), Partage(dossier)))
    publier(flux, service)
    return flux, service


class Publication(simpledialog.Dialog):
    def __init__(self, parent, fichier):
        self.fichier = fichier
        super().__init__(parent, title="Publier un fichier")

    def body(self, cadre):
        ttk.Label(cadre, text=self.fichier, wraplength=400).pack(anchor="w")
        ttk.Label(cadre, text="Description du fichier").pack(anchor="w", pady=(10, 2))
        self.champ = tk.Text(cadre, width=48, height=4, wrap="word", font="TkDefaultFont")
        self.champ.pack(fill="x")
        return self.champ

    def buttonbox(self):
        boutons = ttk.Frame(self)
        boutons.pack(fill="x", padx=6, pady=6)
        ttk.Button(boutons, text="Publier", command=self.ok).pack(side="right")
        ttk.Button(boutons, text="Annuler", command=self.cancel).pack(side="right", padx=6)
        self.bind("<Escape>", self.cancel)

    def validate(self):
        if self.champ.get("1.0", "end-1c").strip():
            return True
        messagebox.showinfo("Description du fichier", "Saisissez une description avant de publier.",
                            parent=self)
        return False

    def apply(self):
        self.result = self.champ.get("1.0", "end-1c").strip()


class Interface:
    def __init__(self, fenetre, pairs, ouvrir_session, utilisateurs):
        self.fenetre = fenetre
        self.pairs = pairs
        self.ouvrir_session = ouvrir_session
        self.panneaux = {}
        self.recherches = {}
        self.filtres = {}
        self.annonces = {}
        self.inscrits = set()
        fenetre.title("Partage de fichiers P2P")
        cadre = ttk.Frame(fenetre, padding=16)
        cadre.pack(fill="both", expand=True)
        cadre.rowconfigure(1, weight=1)
        ttk.Label(cadre, text="Documents du réseau", font=("Segoe UI", 16, "bold")).grid(
            row=0, column=0, sticky="w", pady=(0, 12))
        ttk.Button(cadre, text="Historique", command=self.ouvrir_historique).grid(
            row=0, column=2, sticky="e", pady=(0, 12))
        ttk.Button(cadre, text="Nouveau compte", command=self.nouveau_compte).grid(
            row=0, column=1, sticky="e", padx=8, pady=(0, 12))
        cadre.columnconfigure(0, weight=1)
        self.vue = tk.Canvas(cadre, highlightthickness=0, width=780)
        self.vue.grid(row=1, column=0, columnspan=3, sticky="nsew")
        defilement = ttk.Scrollbar(cadre, orient="horizontal", command=self.vue.xview)
        defilement.grid(row=2, column=0, columnspan=3, sticky="ew")
        self.vue.configure(xscrollcommand=defilement.set)
        self.cartes = ttk.Frame(self.vue)
        self.cartes.rowconfigure(0, weight=1)
        fenetre_cartes = self.vue.create_window(0, 0, window=self.cartes, anchor="nw")
        self.cartes.bind("<Configure>", lambda _: self.vue.configure(scrollregion=self.vue.bbox("all")))
        self.vue.bind("<Configure>", lambda event: self.vue.itemconfigure(fenetre_cartes, height=event.height))
        for nom in utilisateurs:
            self.ajouter_panneau(nom)
        self.cartes.update_idletasks()
        self.vue.configure(height=self.cartes.winfo_reqheight())
        self.journal = tk.Toplevel(fenetre)
        self.journal.withdraw()
        self.journal.title("Historique des actions")
        self.journal.geometry("680x420")
        self.journal.protocol("WM_DELETE_WINDOW", self.journal.withdraw)
        self.historique = ScrolledText(self.journal, wrap="word", state="disabled", font="TkDefaultFont")
        self.historique.pack(fill="both", expand=True, padx=12, pady=12)
        ttk.Button(cadre, text="Fin", command=fenetre.destroy).grid(
            row=3, column=2, sticky="e", pady=(8, 0))
        fenetre.update_idletasks()
        fenetre.minsize(830, cadre.winfo_reqheight())
        self.ajouter_action("Démo démarrée. Choisissez un panneau pour créer votre compte.")
        self.actualiser()

    def ajouter_panneau(self, nom):
        carte = ttk.LabelFrame(self.cartes, text=nom, padding=8)
        carte.grid(row=0, column=len(self.panneaux), sticky="nsew", padx=4)
        etat = ttk.Label(carte, text="En ligne")
        etat.pack(anchor="w")
        recherche = ttk.Frame(carte)
        recherche.pack(fill="x", pady=(4, 0))
        filtre = tk.StringVar(master=self.fenetre)
        self.filtres[nom] = filtre
        mot = ttk.Entry(recherche, width=12, textvariable=filtre)
        mot.pack(side="left", fill="x", expand=True)
        chercher = ttk.Button(recherche, text="Rechercher", command=lambda n=nom: self.rechercher(n))
        chercher.pack(side="left")
        mot.bind("<Return>", lambda event, n=nom: self.rechercher(n))
        tout = ttk.Button(carte, text="Tout afficher", command=lambda n=nom: self.rechercher(n, True))
        tout.pack(anchor="e", pady=(4, 0))
        table = ttk.Treeview(carte, columns=("nom", "source"), show="headings",
                             selectmode="browse", height=10)
        for champ, titre, largeur in [("nom", "Document", 145), ("source", "Source", 72)]:
            table.heading(champ, text=titre)
            table.column(champ, width=largeur, minwidth=55)
        table.pack(fill="both", expand=True, pady=6)
        detail = ttk.Label(carte, text="", wraplength=235, anchor="w")
        detail.pack(fill="x")
        self.recherches[nom] = (mot, chercher, tout, detail)
        filtre.trace_add("write", lambda *_, n=nom: self.remplir_table(n))
        self.annonces[nom] = {}
        poster = ttk.Button(carte, text="Postuler", command=lambda n=nom: self.postuler(n))
        recup = ttk.Button(carte, text="Récupérer", command=lambda n=nom: self.recuperer(n))
        quitter = ttk.Button(carte, text="Quitter", command=lambda n=nom: self.changer_connexion(n))
        for bouton in (poster, recup, quitter):
            bouton.pack(fill="x", pady=2)
        self.panneaux[nom] = (table, etat, poster, recup, quitter)
        table.bind("<<TreeviewSelect>>", lambda event, n=nom: self.selection(n))

    def nouveau_compte(self):
        nom = simpledialog.askstring("Nouveau compte", "Choisissez un identifiant", parent=self.fenetre)
        if nom is None:
            return
        nom = nom.strip()
        if not nom.isprintable() or not 1 <= len(nom) <= 80:
            messagebox.showerror("Identifiant invalide", "Saisissez un nom de 1 à 80 caractères imprimables.",
                                 parent=self.fenetre)
            return
        if nom in self.inscrits:
            messagebox.showinfo("Compte existant", "Cet identifiant est déjà utilisé.", parent=self.fenetre)
            return
        self.changer_connexion(nom)
        if nom in self.pairs:
            self.fenetre.update_idletasks()
            carte = self.panneaux[nom][0].master
            self.vue.xview_moveto(carte.winfo_x() / self.cartes.winfo_width())

    def ouvrir_historique(self):
        self.journal.deiconify()
        self.journal.lift()

    def ajouter_action(self, message):
        self.historique.configure(state="normal")
        self.historique.insert("end-1c", message + "\n")
        self.historique.see("end-2c")
        self.historique.configure(state="disabled")

    def actualiser(self):
        for nom, (_, etat, poster, _, quitter) in self.panneaux.items():
            actif = nom in self.pairs
            mot, chercher, tout, _ = self.recherches[nom]
            for controle in (poster, mot, chercher, tout):
                controle.state(["!disabled" if actif else "disabled"])
            etat.configure(text="En ligne" if actif else "Déconnecté")
            connexion = "Se connecter" if nom in self.inscrits else "Créer le compte"
            quitter.configure(text="Quitter" if actif else connexion)
            self.remplir_table(nom)

    def rechercher(self, nom, tout=False):
        if nom not in self.pairs:
            return
        if tout:
            self.filtres[nom].set("")
        else:
            self.remplir_table(nom)
        mot = self.filtres[nom].get().strip()
        action = f'recherche « {mot} »' if mot else "affiche tous les documents"
        self.ajouter_action(f"{nom} {action} ({len(self.annonces[nom])} résultat(s)).")

    def remplir_table(self, nom):
        table, _, _, recup, _ = self.panneaux[nom]
        _, _, _, detail = self.recherches[nom]
        table.delete(*table.get_children())
        self.annonces[nom] = {}
        recup.state(["disabled"])
        detail.configure(text="")
        if nom not in self.pairs:
            return
        mot = self.filtres[nom].get().strip()
        flux = self.pairs[nom][0]
        reponse = requete(flux, "chercher" if mot else "lister", mot=mot,
                         prefixe_nom=True, nom_seul=True)
        sources = {service.server_address[1]: pair for pair, (_, service, _) in self.pairs.items()}
        for annonce in reponse["resultats"]:
            source = sources[annonce["port"]]
            ident = table.insert("", "end", values=(annonce["nom"], source))
            self.annonces[nom][ident] = (annonce, source)
        if not self.annonces[nom]:
            detail.configure(text="Aucun document trouvé.")

    def selection(self, nom):
        table, _, _, bouton, _ = self.panneaux[nom]
        choix = table.selection()
        possible = False
        if nom in self.pairs and choix and choix[0] in self.annonces[nom]:
            annonce, source = self.annonces[nom][choix[0]]
            self.recherches[nom][3].configure(
                text=f"{annonce['description']}\n{annonce['hostname']} ({annonce['hote']}:{annonce['port']})")
            possible = source != nom and annonce["nom"] not in self.pairs[nom][1].partage.catalogue
        bouton.state(["!disabled" if possible else "disabled"])

    def postuler(self, nom):
        chemin = filedialog.askopenfilename(parent=self.fenetre, title=f"Document à publier par {nom}")
        if not chemin:
            return
        source = Path(chemin)
        description = Publication(self.fenetre, source.name).result
        if description is None:
            return
        flux, service, _ = self.pairs[nom]
        try:
            with tempfile.TemporaryDirectory(dir=service.partage.dossier) as tmp:
                copie = Path(tmp) / "contenu"
                shutil.copyfile(source, copie)
                service.partage.integrer(copie, source.name, description)
            publier(flux, service)
            self.actualiser()
            self.ajouter_action(f"{nom} a publié {source.name}.")
        except FileExistsError:
            messagebox.showinfo("Publication", f"{nom} possède déjà un fichier appelé {source.name}.")
        except (OSError, ValueError, EOFError) as exc:
            messagebox.showerror("Publication impossible", str(exc))

    def recuperer(self, nom):
        choix = self.panneaux[nom][0].selection()
        if not choix:
            return
        annonce, source = self.annonces[nom][choix[0]]
        flux, service, _ = self.pairs[nom]
        try:
            telecharger(service.partage, annonce)
            publier(flux, service)
            self.actualiser()
            self.ajouter_action(f"{nom} a récupéré {annonce['nom']} chez {source} et le partage.")
        except (OSError, ValueError, EOFError) as exc:
            messagebox.showerror("Téléchargement impossible", str(exc))

    def changer_connexion(self, nom):
        if nom not in self.pairs:
            inscrire = nom not in self.inscrits
            titre = "Créer le compte" if inscrire else "Se connecter"
            invite = "Choisissez un mot de passe" if inscrire else "Mot de passe"
            mot = simpledialog.askstring(titre, f"{invite} pour {nom}", show="*", parent=self.fenetre)
            if not mot:
                return
            try:
                self.pairs[nom] = self.ouvrir_session(nom, mot, inscrire)
            except (OSError, ValueError, EOFError) as exc:
                messagebox.showerror("Connexion impossible", str(exc))
                return
            if nom not in self.panneaux:
                self.ajouter_panneau(nom)
            self.inscrits.add(nom)
            self.actualiser()
            self.ajouter_action(f"{nom} est en ligne et publie son catalogue.")
            return
        flux, _, ressources = self.pairs.pop(nom)
        try:
            requete(flux, "quitter")
        except (OSError, ValueError, EOFError) as exc:
            messagebox.showwarning("Déconnexion", str(exc))
        finally:
            ressources.close()
        self.actualiser()
        self.ajouter_action(f"{nom} a quitté la connexion.")


def main():
    projet = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix="demo-p2p-", dir=projet) as tmp, ExitStack() as pile:
        session = Path(tmp) / "partages"
        session.mkdir()
        print(f"Dossier temporaire de cette simulation : {session}", flush=True)
        preparer_alice(session / "alice")
        generer("127.0.0.1", tmp)
        cert = Path(tmp) / "central.crt"
        central = servir(pile, Annuaire(("127.0.0.1", 0), Path(tmp) / "comptes.sqlite",
                                        cert, Path(tmp) / "central.key"))
        contexte = ssl.create_default_context(cafile=str(cert))
        dossiers = {"Alice": "alice", "Bob": "bob", "Chloé": "chloe"}
        pairs = {}
        def fermer_pairs():
            for _, _, ressources in pairs.values():
                ressources.close()
        pile.callback(fermer_pairs)

        def ouvrir_session(nom, mot, inscrire):
            if nom not in dossiers:
                dossiers[nom] = f"pair-{len(dossiers)}"
            with ExitStack() as ressources:
                flux, service = connecter_pair(ressources, central, contexte, nom,
                                               session / dossiers[nom], mot, inscrire)
                return flux, service, ressources.pop_all()

        fenetre = tk.Tk()
        Interface(fenetre, pairs, ouvrir_session, dossiers)
        fenetre.mainloop()


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nSimulation terminée.")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Erreur : {exc}") from None
