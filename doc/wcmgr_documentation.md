# Documentation wcrmgr - WinConveyoR Manager CLI

## Vue d'ensemble

`wcrmgr` est l'outil en ligne de commande pour gérer un serveur miroir WinConveyoR. Il permet de se connecter au serveur, gérer les packages et effectuer des opérations administratives.

## Installation

Le client est disponible dans le container `custom-server` :

```bash
# Depuis l'intérieur du container
wcrmgr localhost
```

## Architecture

```
┌─────────────────────────────────────────────┐
│          NetworkCLI (Interface)             │
│  - Gestion du terminal                      │
│  - Historique des commandes                 │
│  - Prompt interactif                        │
└──────────────────┬──────────────────────────┘
                   │
┌──────────────────▼──────────────────────────┐
│         ClientSocket (Network)              │
│  - Connexion TCP au serveur                 │
│  - Protocole WCR                            │
│  - Gestion des sessions                     │
└──────────────────┬──────────────────────────┘
                   │
┌──────────────────▼──────────────────────────┐
│        wcrmirror Server (Port 1674)         │
│  - Authentification                         │
│  - Gestion des packages                     │
│  - Opérations CRUD                          │
└─────────────────────────────────────────────┘
```

## Commandes

### connect

Authentifie l'utilisateur et crée une nouvelle session.

**Syntaxe** :
```
connect <password>
```

**Arguments** :
- `password` (obligatoire) : Mot de passe du serveur

**Exemple** :
```
>>> connect mypassword
```

**Réponse** :
- Succès : Le prompt change pour afficher l'ID de session `[<session_id>]>>>`
- Échec : Affiche un message d'erreur

**Comportement** :
1. Envoie la requête d'authentification au serveur
2. Reçoit un `session_id` en cas de succès
3. Crée une session locale
4. Change le prompt pour inclure l'ID de session
5. Rend disponibles les commandes protégées

---

### disconnect

Ferme une session active.

**Syntaxe** :
```
disconnect
```

**Arguments** : aucun. L'identifiant de la session active est ajouté automatiquement.

**Exemple** :
```
[a1b2c3]>>> disconnect
```

**Comportement** :
1. Envoie la requête de déconnexion au serveur
2. Supprime la session côté serveur
3. Supprime la session locale
4. Si c'était la session active, réinitialise le prompt à `>>>`

**Note** : Commande protégée - nécessite d'être dans une session

---

### list_sessions

Affiche toutes les sessions locales actives.

**Syntaxe** :
```
list_sessions
```

**Arguments** : Aucun

**Exemple** :
```
>>> list_sessions
SESSION  RIGHTS
a1b2c3   Admin, User  active
d4e5f6   User
```

**Sortie** :
Un tableau : ID de session en hexadécimal, droits, et la session active.

**Note** : N'affiche que les sessions locales, pas celles du serveur

---

### switch_session

Change la session active ou revient au mode sans session.

**Syntaxe** :
```
switch_session [session_id]
```

**Arguments** :
- `session_id` (optionnel) : ID hexadécimal de la session

**Exemples** :
```
>>> switch_session a1b2c3
[a1b2c3]>>>

[a1b2c3]>>> switch_session
>>>
```

**Comportement** :
- Avec argument : Active la session spécifiée et change le prompt
- Sans argument : Désactive la session active et revient au prompt de base
- La session doit exister localement

---

### list_packages

Liste tous les packages disponibles dans le dépôt.

**Syntaxe** :
```
list_packages
```

**Arguments** : aucun. L'identifiant de la session active est ajouté automatiquement.

**Exemple** :
```
[a1b2c3]>>> list_packages
gcc
python
nodejs

3 packages.
```

**Sortie** :
Les noms des packages disponibles, un par ligne.

**Note** : Commande protégée - nécessite une session valide

---

### write

Sauvegarde toutes les modifications dans le système de fichiers.

**Syntaxe** :
```
write
```

**Arguments** : aucun. L'identifiant de la session active est ajouté automatiquement.

**Exemple** :
```
[a1b2c3]>>> write
✓ ok, 3 builds of 2 packages written
```

**Sortie** :
Affiche le nombre d'instances de packages et de packages écrits.

**Comportement** :
1. Demande au serveur de persister les modifications
2. Le serveur crée un backup timestampé
3. Écrit tous les fichiers modifiés (pkgs.list, register/, pkgs/)
4. Recalcule le checksum global
5. Retourne les statistiques

**Note** : Commande protégée - nécessite une session valide

---

### quit

Quitte l'application proprement.

**Syntaxe** :
```
quit
```

**Arguments** : Aucun

**Exemple** :
```
>>> quit
```

**Comportement** :
1. Envoie un message `goodbye` au serveur
2. Ferme toutes les sessions locales
3. Ferme la connexion TCP
4. Restaure les paramètres du terminal
5. Quitte l'application

---

### Autres commandes

| Commande | Effet |
|---|---|
| `help` | Liste les commandes et leurs arguments |
| `user <clé d'accès>` | Ouvre une session avec les droits d'un client |
| `get_hash` | Somme de contrôle de la liste des paquets |
| `get_listing` | Tableau des paquets : dernière version et somme de contrôle |
| `get_pkg_listing <paquet>` | Variantes d'un paquet, avec leur identifiant |
| `get_pkg_metadata <paquet> <identifiant>` | Description d'une variante |
| `new_pkg <paquet>` | Crée un paquet sans variante |
| `add_pkg <description.json> <archive>` | Ajoute une variante |
| `remove_pkg <paquet> <identifiant>` | Retire une variante |
| `purge_pkg <paquet>` | Retire un paquet et toutes ses variantes |
| `undo`, `redo` | Annule ou rétablit la dernière modification |
| `list_backups` | Liste les sauvegardes |
| `restore_backup <nom>` | Restaure une sauvegarde |

Guide pas à pas (en anglais) : [Host a mirror](user/host-a-mirror.md).

---

## Fonctionnalités Avancées

### Historique des Commandes

L'interface conserve un historique des commandes saisies :

- **Flèche Haut / Flèche Bas** : Naviguer dans l'historique
- **Ctrl+C / Ctrl+Z** : Quitter l'application
- Historique persistant durant toute la session

### Navigation dans la Ligne

- **Flèche Gauche / Flèche Droite** : Déplacer le curseur
- **Backspace / Delete** : Supprimer des caractères
- **Tab** : Compléter le nom de la commande

### Prompts

- **Base** : `>>> ` - Mode sans session
- **Session** : `[<session_id>]>>> ` - Mode avec session active (les 8 premiers caractères de l'ID)

### Middlewares

Toutes les commandes réseau passent par des middlewares de validation :

1. **check_response** : Vérifie que la réponse est du JSON valide
2. **check_status** : Vérifie le code de statut (0 = succès, 1 = erreur)
3. **check_refused** : Repère un refus dans la réponse des commandes qui renvoient du texte brut

En cas d'échec, un message d'erreur descriptif est affiché.

## Gestion des Erreurs

### Erreurs de Connexion

```
✗ failed to connect to server. (Connection refused)
```
Le serveur n'est pas accessible ou n'écoute pas sur le port.

### Erreurs d'Authentification

```
✗ command failed: invalid password
```
Le mot de passe fourni est incorrect.

### Erreurs de Session

```
✗ this command needs a session: use connect or user first.
```
La commande nécessite d'être dans une session active.

```
✗ command failed: invalid session id
```
L'ID de session n'existe pas sur le serveur.

```
✗ command failed: unauthorized session
```
La session appartient à un autre client.

### Erreurs de Commande

```
✗ command not found 'xyz', type help for the list.
```
La commande saisie n'existe pas.

```
✗ usage: connect <password>
```
Il manque des arguments, ou il y en a trop.

## Options de lancement

```
wcrmgr [--port=N] [--key=public.pem] [--secure] <hôte>
```

- **hôte** (obligatoire) : adresse du serveur, par exemple `localhost`
- **--port** : port du serveur, `1674` par défaut
- **--key** : fichier de la clé publique du serveur
- **--secure** : chiffre aussi les réponses du serveur

## Exemple de Session Complète

```bash
# Démarrage du client
$ wcrmgr localhost

******************************
*                            *
*      wcr source server     *
*                            *
******************************

>>> connect mypassword
✓ ok, session opened as administrator
[a1b2c3]>>> list_packages
gcc
python
nodejs

3 packages.

[a1b2c3]>>> write
✓ ok, 3 builds of 3 packages written

[a1b2c3]>>> list_sessions
SESSION  RIGHTS
a1b2c3   Admin, User  active

[a1b2c3]>>> disconnect
✓ ok, session closed

>>> quit
```

## Notes Techniques

### Format des Session IDs

- Générés via `uuid4().int` (UUID version 4 converti en entier)
- Affichés en hexadécimal sans le préfixe `0x`
- Exemple : `a1b2c3d4e5f6` au lieu de `0xa1b2c3d4e5f6`

### Terminal

- Mode raw activé pour capturer toutes les touches
- Compatible Linux/macOS (termios) et Windows (msvcrt)
- Restauration automatique des paramètres à la sortie

### Réseau

- Protocole personnalisé (WCR) sur TCP
- Messages binaires avec magic number `0xffc407ec`
- Payload JSON encodé en UTF-8
- Timeout implicite sur les opérations réseau

## Dépannage

### Le prompt ne s'affiche pas correctement

Vérifiez que le terminal supporte les séquences ANSI.

### Les flèches ne fonctionnent pas sous Windows

Utilisez les alternatives Windows : Flèche Haut = Ctrl+P, Flèche Bas = Ctrl+N

### "Lost connection to the server"

Le serveur a fermé la connexion. Redémarrez wcrmgr et reconnectez-vous.

### Les commandes protégées ne fonctionnent pas

Assurez-vous d'être dans une session active (prompt avec `[session_id]`).
