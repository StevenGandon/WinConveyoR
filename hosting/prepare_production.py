#!/usr/bin/env python3
"""Prépare la mise en ligne : clé SSH de déploiement, mots de passe et réglages GitHub.

    python hosting/prepare_production.py <serveur> --user debian --repo proprietaire/depot

Les valeurs générées restent dans ~/winconveyor-production, hors du dépôt. Relancer le script
réutilise celles qui existent. Il faut `ssh`, et `gh` (connecté avec `gh auth login`) pour --repo.
"""
import sys
from argparse import ArgumentParser, RawDescriptionHelpFormatter
from os import chmod
from pathlib import Path
from secrets import token_hex, token_urlsafe
from subprocess import PIPE, CalledProcessError, run

ENVIRONMENT = "production"
KEY_NAME = "DEPLOY_SSH_KEY"
KNOWN_HOSTS_NAME = "DEPLOY_KNOWN_HOSTS"
INSTALL_KEY = ("umask 077; mkdir -p ~/.ssh; key=$(cat); touch ~/.ssh/authorized_keys; "
               "grep -qxF \"$key\" ~/.ssh/authorized_keys || echo \"$key\" >> ~/.ssh/authorized_keys")

def write_private(path: Path, content: str):
    path.touch(mode=0o600)
    path.write_text(content, newline="\n")

def generate(folder: Path, hub: bool, private: bool):
    """creates the missing values, one file for each secret"""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    chmod(folder, 0o700)

    values = {"WCR_PASSWORD": token_urlsafe(24), "WCR_RSA_PASS": token_urlsafe(24)}
    if (private):
        values["WCR_ACCESS"] = token_urlsafe(24)
    if (hub):
        values.update(POSTGRES_PASSWORD=token_urlsafe(24), API_SECRET_KEY=token_hex(32))
    for name, value in values.items():
        if (not (folder / name).exists()):
            write_private(folder / name, value)
    if (not (folder / KEY_NAME).exists()):
        run(
            ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "winconveyor-deploy", "-f", str(folder / KEY_NAME)],
            check=True,
        )


def accepted(folder: Path, host: str, user: str, port: int) -> bool:
    """the key opens the server, and the account can use sudo without a password"""
    result = run(
        [
            "ssh",
            "-p",
            str(port),
            "-i",
            str(folder / KEY_NAME),
            "-o",
            "IdentitiesOnly=yes",
            "-o",
            "BatchMode=yes",
            f"{user}@{host}",
            "sudo -n true",
        ],
        stderr=PIPE,
    )
    return (result.returncode == 0)

def authorize(folder: Path, host: str, user: str, port: int):
    """allows the key on the server; ssh asks to confirm the server and for the password if needed"""
    public = (folder / f"{KEY_NAME}.pub").read_text().strip()

    # already allowed, for instance in the form that creates a virtual machine
    if (not accepted(folder, host, user, port)):
        run(["ssh", "-p", str(port), f"{user}@{host}", INSTALL_KEY], input=f"{public}\n".encode(), check=True)
        print("Vérification de la clé et de sudo...")
        if (not accepted(folder, host, user, port)):
            raise RuntimeError(
                f"la clé est refusée, ou '{user}' ne peut pas utiliser sudo sans mot de passe sur le serveur"
            )

    # the entry the user has confirmed, not a new scan that nobody checked
    entry = host if port == 22 else f"[{host}]:{port}"
    known = run(["ssh-keygen", "-F", entry], stdout=PIPE, text=True, check=True).stdout
    write_private(folder / KNOWN_HOSTS_NAME, "".join(f"{x}\n" for x in known.splitlines() if not x.startswith("#")))

def configure_github(folder: Path, repo: str, variables: dict, secrets: list):
    run(["gh", "api", "--silent", "-X", "PUT", f"repos/{repo}/environments/{ENVIRONMENT}"], check=True)
    for name, value in variables.items():
        run(["gh", "variable", "set", name, "--env", ENVIRONMENT, "--repo", repo, "--body", value], check=True)
    for name in secrets:
        run(
            ["gh", "secret", "set", name, "--env", ENVIRONMENT, "--repo", repo],
            input=(folder / name).read_bytes(),
            check=True,
        )


def main() -> int:
    parser = ArgumentParser(description=__doc__, formatter_class=RawDescriptionHelpFormatter)
    parser.add_argument("host", help="adresse du serveur")
    parser.add_argument("--user", default="debian", help="compte SSH avec sudo (défaut : debian)")
    parser.add_argument("--port", type=int, default=22, help="port SSH (défaut : 22)")
    parser.add_argument(
        "--domain", help="nom qui pointe vers le serveur, ou son adresse IP publique, pour activer HTTPS"
    )
    parser.add_argument(
        "--own-certificate",
        action="store_true",
        help="HTTPS sans nom de domaine public : le serveur fait son certificat (--domain : son nom ou son adresse)",
    )
    parser.add_argument("--private", action="store_true", help="demande une clé d'accès à ceux qui utilisent la source")
    parser.add_argument("--client-certificates", action="store_true",
                        help="demande aussi un certificat, fait avec wcrgencert (active --private)")
    parser.add_argument("--hub", action="store_true", help="lance aussi l'API du community hub")
    parser.add_argument("--repo", help="dépôt GitHub à régler ; sans lui, les valeurs sont à recopier")
    parser.add_argument(
        "--folder", type=Path, default=Path.home() / "winconveyor-production", help="où garder les valeurs"
    )
    args = parser.parse_args()
    if ((args.own_certificate or args.client_certificates) and not args.domain):
        parser.error("--own-certificate et --client-certificates demandent --domain")
    private = args.private or args.client_certificates

    variables = {"DEPLOY_HOST": args.host, "DEPLOY_USER": args.user, "DEPLOY_PORT": str(args.port)}
    if (args.domain):
        variables["DOMAIN"] = args.domain
    # written even by default: running the script again must be able to turn them off
    if (args.domain):
        variables["HTTPS_CERTIFICATE"] = "own" if args.own_certificate else "public"
        variables["HTTPS_CLIENTS"] = "certificate" if args.client_certificates else "everyone"
    if (args.hub):
        variables["HUB_ENABLED"] = "true"
    secrets = [KEY_NAME, KNOWN_HOSTS_NAME, "WCR_PASSWORD", "WCR_RSA_PASS"]
    if (private):
        secrets.append("WCR_ACCESS")
    if (args.hub):
        secrets += ["POSTGRES_PASSWORD", "API_SECRET_KEY"]

    try:
        generate(args.folder, args.hub, private)
        authorize(args.folder, args.host, args.user, args.port)
        if (args.repo):
            configure_github(args.folder, args.repo, variables, secrets)
    except FileNotFoundError as e:
        print(f"erreur : programme introuvable ({e.filename})", file=sys.stderr)
        return (1)
    except CalledProcessError as e:
        print(f"erreur : {e.cmd[0]} a échoué (code {e.returncode})", file=sys.stderr)
        return (1)
    except RuntimeError as e:
        print(f"erreur : {e}", file=sys.stderr)
        return (1)

    print(f"\nLes valeurs sont dans {args.folder}. Gardez-en une copie en lieu sûr.")
    if (args.repo):
        print(f"L'environnement '{ENVIRONMENT}' de {args.repo} est prêt : lancez le workflow package-source.")
        return (0)
    print(f"À recopier dans Settings > Environments > {ENVIRONMENT} :")
    for name, value in variables.items():
        print(f"  variable  {name} = {value}")
    for name in secrets:
        print(f"  secret    {name} = contenu de {args.folder / name}")
    return (0)

if (__name__ == "__main__"):
    sys.exit(main())
