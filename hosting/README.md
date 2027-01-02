# Serveur de paquets WinConveyoR

Ce dossier contient tout ce qu'il faut pour héberger la source de paquets officielle.

| Dossier | Rôle |
|---|---|
| `source/` | Recettes des paquets et outil `wcrsource.py` qui construit la source ([détails](source/README.md)) |
| `mirror-server/` | Serveur du protocole WCR (`wcrmirror`) et outils d'administration (`wcrmgr`, `wcrpackager`, `wcrgenkey`, `wcrgencert`) |
| `http/` | Serveur HTTP en lecture seule, sur les mêmes fichiers |
| `https/` | HTTPS devant la source et le community hub, avec un certificat public ou le vôtre |
| `docker-compose.yaml` | Lance les deux serveurs. Profils : `tls` (HTTPS), `hub` (API du community hub) |
| `mirror-example/` | Petite source de démonstration |

Le déploiement automatique est décrit par `ansible/deploy.yml` et `.github/workflows/source.yml`.

## Lancer la source en local

Il faut Docker avec Compose, et Python 3.12.

```bash
cd hosting
pip install -r mirror-server/requirements.txt

# 1. construire la source : environ 1 Go téléchargé la première fois
python source/wcrsource.py build mirror
# ou seulement quelques paquets, avec leurs dépendances
python source/wcrsource.py build mirror ripgrep nodejs

# 2. régler
cp .env.example .env
cp server.env.example server.env      # puis changer WCR_PASSWORD
mkdir -p keys

# 3. démarrer
docker compose up --build --detach --wait
```

La source répond sur `http://localhost:8080` (page d'accueil avec la liste des paquets) et sur
`localhost:1674` pour le protocole WCR. Pour l'essayer : `wcr source add http://localhost:8080`,
`wcr update`, puis `wcr install ripgrep`.

## Mettre le serveur en production

### Ce qu'il faut

- Un serveur Debian ou Ubuntu, x64 ou arm64, avec 5 Go libres.
- Un compte SSH avec `sudo` sans mot de passe, et une clé SSH réservée au déploiement.
- Les ports 8080 et 1674 ouverts. Avec `DOMAIN`, 80 et 443 aussi. Avec le hub
  sans `DOMAIN`, 8010 aussi.

### Depuis GitHub Actions

Le script `prepare_production.py` fait tout : il crée la clé SSH et les mots de passe, autorise la clé
sur le serveur, vérifie `sudo`, puis remplit l'environnement `production` du dépôt. Il faut `ssh`, et
[`gh`](https://cli.github.com) connecté avec `gh auth login`.

```bash
python hosting/prepare_production.py <serveur> --user <compte> --repo <propriétaire/dépôt>
# en option : --port 2222, --domain paquets.exemple.fr, --hub
# source protégée : --private, --own-certificate, --client-certificates (voir plus bas)
```

Les valeurs restent aussi dans `~/winconveyor-production`, à garder en lieu sûr. Sans `--repo`, le
script affiche ce qu'il faut recopier.

Pour le faire à la main, dans **Settings > Environments**, créer l'environnement `production`, puis y ajouter :

| Nom | Type | Obligatoire | Valeur |
|---|---|---|---|
| `DEPLOY_HOST` | variable | oui | Adresse du serveur. Tant qu'elle manque, rien n'est déployé. |
| `DEPLOY_USER` | variable | non | Compte SSH, `debian` par défaut |
| `DEPLOY_PORT` | variable | non | Port SSH, `22` par défaut |
| `DOMAIN` | variable | non | Active HTTPS. Un nom qui pointe déjà vers le serveur, ou son adresse IP publique. |
| `HTTPS_CERTIFICATE` | variable | non | `public` par défaut. `own` : certificat fait par le serveur, `DOMAIN` peut alors être son adresse IP. |
| `HTTPS_CLIENTS` | variable | non | `everyone` par défaut. `certificate` : un certificat est demandé à chaque utilisateur. |
| `HUB_ENABLED` | variable | non | `true` pour lancer aussi l'API du community hub |
| `DEPLOY_SSH_KEY` | secret | oui | Clé privée du compte de déploiement |
| `DEPLOY_KNOWN_HOSTS` | secret | oui | Résultat de `ssh-keyscan -p <port> <serveur>`, à comparer avec l'empreinte affichée sur le serveur |
| `WCR_PASSWORD` | secret | oui | Mot de passe administrateur, 12 caractères ou plus |
| `WCR_RSA_PASS` | secret | oui | Protège la clé privée du protocole WCR, 12 caractères ou plus |
| `WCR_ACCESS` | secret | non | Clé d'accès demandée aux utilisateurs, 12 caractères ou plus |
| `POSTGRES_PASSWORD` | secret | avec le hub | 12 caractères ou plus |
| `API_SECRET_KEY` | secret | avec le hub | `openssl rand -hex 32` |

Ensuite, chaque fusion dans `main` qui touche la source déploie toute seule. On peut aussi lancer
le workflow `package-source` à la main. Seules les versions absentes du serveur sont construites et
envoyées. Pour refaire un paquet sans changer sa version, donner son nom au lancement à la main.

### Réserver la source à certaines personnes

| Protection | HTTPS | Protocole WCR |
|---|---|---|
| Mot de passe | Clé d'accès `WCR_ACCESS`, nom d'utilisateur `wcr` | La même clé d'accès |
| Le client reconnaît le serveur | Certificat public, ou autorité `ca.pem` du serveur | Clé publique `server_pubkey.pem` |
| Le serveur reconnaît le client | Certificat de chaque utilisateur (`HTTPS_CLIENTS=certificate`) | Non prévu, la clé d'accès suffit |

Dès qu'une source est réservée, le port 8080 n'est plus ouvert : la clé y circulerait en clair. Il
faut donc `DOMAIN` pour la servir en HTTPS ; sans lui, seul le protocole WCR reste.

Avec `HTTPS_CERTIFICATE=own`, donner aux utilisateurs `/opt/winconveyor/keys/https/ca.pem`. Pour créer
le certificat d'une personne, sur le serveur, dans `/opt/winconveyor/app/hosting` :

```bash
sudo docker compose run --rm --no-deps -v /opt/winconveyor/keys:/keys custom-server \
    wcrgencert client ann --folder /keys/https
```

Lui envoyer `ann.pem` et `ann.key` par un moyen sûr, puis les supprimer du serveur. Un certificat ne se
retire pas un par un : pour les annuler tous, supprimer `keys/https`, déployer à nouveau, puis
redistribuer `ca.pem` et de nouveaux certificats. Changer `WCR_ACCESS` coupe aussi tous les accès.

Le certificat du serveur est valable 825 jours. Pour le renouveler, lancer la même commande avec
`wcrgencert server <DOMAIN> --folder /keys/https`, puis `sudo docker compose restart https-server`.

### Depuis sa machine

```bash
pip install ansible
cd ansible
cp group_vars/all/local.yml.example group_vars/all/local.yml   # puis remplir
python ../hosting/source/wcrsource.py build /tmp/mirror
ansible-playbook -i "<serveur>," deploy.yml --user debian --private-key ~/.ssh/deploy \
    -e built_source=/tmp/mirror
```

### Ce que fait un déploiement

1. Installer Docker et le pare-feu s'ils manquent.
2. Copier le code dans `/opt/winconveyor/app` et écrire les réglages, lisibles par `root` seulement.
3. Générer les clés du protocole WCR au premier passage.
4. Ajouter à `/opt/winconveyor/mirror` les paquets nouveaux ou modifiés. Les autres ne bougent pas,
   y compris ceux ajoutés à la main avec `wcrmgr`.
5. Démarrer les services et vérifier qu'ils répondent.

## Exploiter le serveur

Les commandes se lancent sur le serveur, dans `/opt/winconveyor/app/hosting`, avec `sudo`.

| Besoin | Commande |
|---|---|
| État des services | `docker compose ps` |
| Journaux | `docker compose logs --tail 100 custom-server` |
| Vérifier listes, hash et dépendances | `docker compose run --rm custom-server wcrsource verify /mnt/mirror` |
| Administrer à la main | `docker compose exec custom-server wcrmgr 127.0.0.1 --key /run/wcr/public.pem --secure` |

Chaque publication sauvegarde les listes d'avant dans `mirror/backups`, et les 10 dernières sont
gardées. Pour revenir en arrière : `wcrmgr`, `connect <mot de passe>`, `list_backups`,
`restore_backup <nom>`.

Depuis une autre machine, passer par un tunnel (`ssh -L 1674:localhost:1674 <serveur>`) ou donner la clé
publique du serveur à `wcrmgr` avec `--key` : le mot de passe est alors chiffré.

## Protocole WCR chiffré

En production, `wcrmirror` n'accepte que des messages chiffrés. La clé publique est sur
`http://<serveur>:8080/server_pubkey.pem`. Côté client, dans la configuration :

```ini
source=wcr <serveur>:1674
server_pubkey=/chemin/vers/server_pubkey.pem
```

La source HTTP n'a pas besoin de clé.

## Donner l'adresse aux utilisateurs

| Service | Sans `DOMAIN` | Avec `DOMAIN` |
|---|---|---|
| Source HTTP | `http://<serveur>:8080` (fermé si la source est réservée) | `https://<domaine>` |
| Source WCR | `<serveur>:1674` | `<domaine>:1674` |
| Community hub | `http://<serveur>:8010/api/v1` | `https://<domaine>/api/v1` |

Un utilisateur ajoute la source avec `wcr source add http <adresse>`, et règle le hub dans
l'interface graphique (Settings, Community hub) ou avec `WCR_API_URL`.

Pour que les prochaines versions du client connaissent ces adresses sans réglage, changer
`DEFAULT_SOURCES` dans `cli/src/cli/cli.py`, `_DEFAULT_API_URL` dans `cli/src/api_client.py` et
`DEFAULT_HUB_URL` dans `gui/src/services/api.ts`.

Sans HTTPS, les mots de passe des comptes du hub circulent en clair : n'ouvrir le hub au public
qu'avec `DOMAIN`. Le port 8010 est alors fermé.
