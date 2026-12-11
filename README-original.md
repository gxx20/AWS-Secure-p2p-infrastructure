# Partage de fichiers en P2P

Ce projet Python utilise TCP/IP pour le partage de fichiers. Le serveur central authentifie les utilisateurs et indexe les descriptions des fichiers. Chaque pair publie son catalogue, recherche des fichiers et répond directement aux demandes de téléchargement des autres pairs.

## Démo avec interface

Depuis le dossier du projet, lancer `python main.py`. La fenêtre présente un panneau pour Alice, Bob et Chloé. Dans le panneau de chaque utilisateur, cliquer sur **Créer le compte** et choisir son mot de passe. Pour ajouter un autre utilisateur, cliquer sur **Nouveau compte**, choisir un identifiant et saisir un mot de passe. Le panneau du nouvel utilisateur apparaît à droite. La barre de défilement permet de passer d’un panneau à l’autre. Les comptes de la simulation durent jusqu’à la fermeture de la fenêtre. 

À sa connexion, Alice publie cinq fiches. Depuis le panneau de Bob, saisir `r` puis `rou` pour filtrer immédiatement les noms commençant par le texte saisi. Effacer la saisie réaffiche tous les fichiers. Le bouton **Rechercher** et la touche Entrée gardent le même filtre. Sélectionner un résultat pour voir sa description, son hôte, son adresse IP et son port. Les résultats sont classés par nom de document. **Tout afficher** efface le filtre. 

Dans chaque panneau, cliquer sur **Postuler**, choisir un fichier local, saisir sa description dans la fenêtre **Publier un fichier**, puis cliquer sur **Publier**. Pour le télécharger, sélectionner sa ligne dans le panneau du destinataire, puis cliquer sur **Récupérer**. Le destinataire apparaît ensuite comme nouvelle source. 

**Quitter** déconnecte uniquement l’utilisateur de ce panneau. Le bouton **Se connecter** permet ensuite de revenir avec le même compte et de republier son catalogue. Le bouton **Historique**, en haut à droite, ouvre une fenêtre indépendante qui affiche les actions depuis le début de la session et se met à jour pendant la démo. **Fin** arrête toute la démonstration.

Le central et les trois pairs utilisent TCP sur cet ordinateur. Chaque lancement utilise un dossier temporaire `demo-p2p-…` à côté de `main.py`, dont le chemin est affiché au démarrage. Cliquer sur **Fin** ou fermer la fenêtre supprime les fichiers de la session, y compris les copies partagées et téléchargées. Les fichiers originaux sélectionnés avec **Postuler** sont conservés. La préparation manuelle ci-dessous sert à la démonstration en terminaux séparés.

## Préparation de la démonstration en terminaux

Depuis le dossier du projet, générer le certificat local avec Python 3.9 ou ultérieur et OpenSSL. Conserver le certificat pour les lancements suivants.

```
python certificat.py
```

Créer le dossier `demo/alice` et y enregistrer deux fichiers texte en UTF-8.

**cours.txt**

```text
Exemple de cours sur les tables de routage.
```

**catalogue.json**

```json
{"cours.txt": "Introduction au routage IP"}
```

Le catalogue associe chaque nom de fichier à sa description. Pour proposer un nouveau fichier, le placer dans le dossier du pair, ajouter son entrée à `catalogue.json`, puis saisir `actualiser`.

## Démonstration locale

Ouvrir trois terminaux dans le répertoire du projet. Lancer d'abord le central :

```
python central.py
```

Dans le deuxième terminal, démarrer Alice :

```
python pair.py --utilisateur alice --inscrire --port 5001 --dossier demo/alice
```

Dans le troisième, démarrer Bob :

```
python pair.py --utilisateur bob --inscrire --port 5002 --dossier demo/bob
```

Chaque utilisateur choisit son mot de passe à l'invite. Si `--utilisateur` est omis, le pair demande aussi l'identifiant. `--inscrire` crée le compte et ouvre la session. Pour les lancements ultérieurs, retirer cette option et saisir le même mot de passe.

1. Chez Bob, saisir `chercher routage`. Le résultat indique `cours.txt` à l'adresse du pair Alice sur le port 5001.
2. Saisir `prendre 1`. Bob vérifie l'empreinte du transfert, enregistre le fichier et sa description, puis publie son catalogue.
3. Saisir `quitter` chez Alice. Chez Bob, relancer `chercher routage` : seule la source sur le port 5002 apparaît.
4. Pour confirmer le repartage, lancer un troisième pair dans le terminal libéré avec `python pair.py --utilisateur chloe --inscrire --port 5003 --dossier demo/chloe`. Saisir `chercher routage`, puis `prendre 1`. Le fichier provient de Bob.

| Commande chez un pair | Effet |
|---|---|
| `chercher MOT` | Recherche une sous-chaîne dans les noms et les descriptions, sans distinction de casse. |
| `trier nom` ou `trier hote` | Réordonne et renumérote les derniers résultats. |
| `prendre N` | Télécharge le résultat N et l'ajoute au partage. Un fichier existant est préservé. |
| `actualiser` | Relit le catalogue du disque et le republie. |
| `quitter` | Retire les annonces et ferme le pair. |

## Essai avec deux ordinateurs

Relier les deux machines au même réseau local. Exemple avec le central sur la machine A d'adresse **192.168.1.20** (adapter cette adresse).

- Sur A, générer un certificat pour son adresse avec `python certificat.py 192.168.1.20 certs-lan`. Conserver la clé privée sur A. Transmettre uniquement `central.crt` au binôme par un canal de confiance.
- Lancer le central sur A avec `python central.py --hote 0.0.0.0 --cert certs-lan/central.crt --cle certs-lan/central.key`.
- Sur chaque machine, lancer le pair avec les arguments de la démonstration et ajouter `--central 192.168.1.20 --cert CHEMIN/central.crt`. Chaque pair annonce son nom d’hôte et le port sur lequel il écoute. Le central utilise l'adresse IP source de sa connexion.
- Si un pare-feu filtre les connexions entrantes, autoriser le port TCP 5000 sur A et le port de partage choisi sur chaque machine. La démonstration suppose que les pairs peuvent se joindre directement.

## Fonctionnement

- **Annuaire** (`central.py`). Une connexion TCP/TLS persistante par pair, traitée dans un thread. Le serveur conserve les comptes dans SQLite avec un sel aléatoire et PBKDF2-HMAC-SHA256. L'index des fichiers est en mémoire et protégé par un verrou. Une fermeture de connexion détectée retire les annonces associées.
- **Protocole** (`protocole.py`). Chaque message de contrôle est un objet JSON UTF-8 terminé par un saut de ligne. Les actions du central sont `inscrire`, `connexion`, `publier`, `chercher` et `quitter`. Chaque réponse indique `ok` et, en cas d'échec, `erreur`.
- **Transfert** (`transfert.py`). Le pair destinataire envoie `obtenir` et le nom du fichier. La source répond par sa taille, les octets du fichier, puis une trame contenant son SHA-256. Le destinataire reçoit dans un répertoire temporaire et intègre le fichier après vérification. Les transferts directs utilisent TCP en clair sur le réseau local. L'empreinte vérifie la cohérence du transfert ; elle n'authentifie pas la source.
- **Client** (`pair.py`). Le serveur de fichiers reste disponible en arrière-plan pendant les commandes interactives. Après un redémarrage du central, relancer les pairs pour rétablir leurs sessions et republier les catalogues.

## Tests

```
python -m unittest -v
```

Les tests utilisent un certificat temporaire, des ports locaux attribués par le système et des dossiers de partage isolés. Ils couvrent l'authentification concurrente, l'interface en ligne de commande, le nettoyage après interruption et le repartage entre trois pairs.
