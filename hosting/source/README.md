# Recettes de la source officielle

Un fichier de `packages/` décrit un paquet. `wcrsource.py` télécharge les fichiers d'origine, vérifie
leur SHA-256, en fait des paquets WinConveyoR et écrit les listes de la source.

```bash
python wcrsource.py lock ripgrep               # télécharger et noter les SHA-256
python wcrsource.py build /tmp/mirror ripgrep  # construire (sans nom : tous les paquets)
python wcrsource.py build /tmp/mirror --missing-from https://91.134.65.7   # ce que cette source n'a pas
python wcrsource.py select origin/dev          # recettes changées depuis cette référence Git
python wcrsource.py verify /tmp/mirror         # vérifier listes, hash et dépendances
python wcrsource.py publish /tmp/mirror /srv/mirror   # ajouter les nouveautés à une source en service
```

Les téléchargements sont gardés dans `.cache/` (ou `$WCR_SOURCE_CACHE`). Deux constructions des mêmes
recettes donnent les mêmes archives.

## Écrire une recette

```yaml
name: ripgrep                  # le nom du fichier, sans .yaml
description: "Fast recursive search that respects .gitignore"
homepage: https://github.com/BurntSushi/ripgrep
license: "Unlicense OR MIT"
#license_url: ...              # si l'archive d'origine ne contient pas la licence

layout: bin
commands:
  - rg

urls:                          # {version} est remplacé
  windows: https://.../{version}/ripgrep-{version}-x86_64-pc-windows-msvc.zip
  linux: https://.../{version}/ripgrep-{version}-x86_64-unknown-linux-musl.tar.gz

versions:
  "16.0.0":
    windows: ""                # rempli par "wcrsource.py lock"
    linux: ""
```

| `layout` | Contenu | `commands` |
|---|---|---|
| `bin` | Des exécutables autonomes, copiés dans `${MACHINE_BIN}` | Liste des noms, ou nom et fichier par plateforme |
| `tree` | Un dossier complet, copié dans `${PREFIX}/opt/<nom>`, avec un lanceur par commande | Nom et chemin du fichier par plateforme |
| `meta` | Rien d'autre que des dépendances (`depends`) | aucune |

Les archives acceptées sont `.zip`, `.tar.gz`, `.tgz`, `.tar.xz`, `.txz`, `.tar.bz2`, `.tbz`, et un
fichier seul, compressé (`.gz`, `.bz2`) ou non.

Quand une adresse contient autre chose que la version, donner cette valeur avec la version :

```yaml
urls:
  linux: https://www.sqlite.org/{year}/sqlite-tools-linux-x64-{number}.zip
versions:
  "3.55.0":
    year: "2026"
    number: "3550000"
```

Pour une nouvelle version, ajouter une entrée dans `versions` et relancer `lock`. Garder l'ancienne la
laisse installable avec `wcr install <nom>:<version>`.

## Vérifier les fichiers d'origine

`lock` note le hash du fichier reçu, il ne dit pas si ce fichier est sûr. Avant d'accepter une recette :

1. Vérifier que l'adresse est celle du projet d'origine, pas d'une copie ni d'un site personnel. Les
   catalogues comme Scoop peuvent pointer vers une copie.
2. Lancer `check_upstream.py`, qui n'exécute aucun fichier. Il cherche le hash publié par l'auteur et
   analyse le fichier avec ClamAV, puis note le résultat dans `checks.csv`. Les tests refusent une
   recette sans résultat.

```bash
sudo apt install clamav && sudo freshclam
python check_upstream.py ripgrep               # sans nom : ce qui n'a pas encore de résultat
```

Une analyse sans détection ne prouve pas qu'un programme est sans danger : elle ne trouve que ce que
l'antivirus connaît. Ne jamais essayer un nouveau paquet sur un ordinateur personnel : la CI le fait sur
des machines jetables.

Ne prendre que des logiciels dont la licence autorise la
redistribution.

Ne pas ajouter de tunnel réseau, d'outil d'accès à distance ni d'outil d'attaque, même libres et connus :
les antivirus les bloquent souvent. Retirer un paquet dès qu'un antivirus le signale.

## Tester avec le vrai client

`smoke_test.py` installe, lance et désinstalle chaque version de chaque paquet avec `wcr` :

```bash
python -m http.server 8080 --directory /tmp/mirror &
python smoke_test.py /chemin/vers/wcr ripgrep nodejs
```

La CI le fait sous Windows et Linux à chaque pull request, sur les paquets dont la recette a changé.
La clé `test` d'une recette remplace l'argument `--version` utilisé pour lancer une commande ;
`null` vérifie seulement que la commande est installée.
