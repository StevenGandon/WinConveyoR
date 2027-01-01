# Releases and deployment

- [Workflows](#workflows)
- [Make a release](#make-a-release)
- [Variables and secrets](#variables-and-secrets)
- [Package server](#package-server)

## Workflows

They are in `.github/workflows`.

| Workflow | Starts on | Does |
|----------|-----------|------|
| `test` | Push and pull request on `dev` and `main`, or by hand on any branch | [Every part of the tests](testing.md#in-the-ci), on Linux |
| `build` | Push and pull request on `dev` and `main`, or by hand on any branch | Programs and graphical interface for Windows, Linux and macOS, then integration tests with them, and installation of the packages whose recipe changed |
| `installers` | Before each release, and when a pull request changes an installer | Installs each installer, starts every program, installs a package |
| `dependencies` | Every week, and when a dependency changes | Known vulnerabilities |
| `release` | After a successful `build` | Installers, GitHub release, Docker image |
| `publish-wrappers-python` | After `release` | Python module on PyPI, from the official repository only |
| `package-source` | Pull request and push that change the servers or the recipes, or by hand | Rehearses a deployment. From `main`, builds the packages that the server lacks and deploys them |
| `documentation` | Push on `dev` | Doxygen pages on GitHub Pages |

## Make a release

There is nothing to type: a merge makes the release.

| Merge into | Version | Example after `v1.4.2-dev` |
|------------|---------|----------------------------|
| `dev` | Next patch, marked as a pre-release | `v1.4.3-dev` |
| `main` | Next minor, stable | `v1.5.0-stable` |

For a new major version, create by hand a release named `v2.0.0-stable`: the next ones continue
from it.

`assets/VERSION` is the number that `wcr --version` shows. The workflows do not change it, so
update it before you merge into `main`.

Check before a stable release:

1. `test`, `build` and `package-source` are green.
2. The [user guide](../user/README.md) describes the new behaviour.
3. `THIRD_PARTY_NOTICES.md` lists the libraries shipped, with their versions.

The programs are not signed: Windows and macOS warn the user at the first start.

## Variables and secrets

**For the releases**, in **Settings > Secrets and variables > Actions**. All are optional.

| Secret | Without it |
|--------|------------|
| `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN` | The Docker image is not published |
| `CODECOV_TOKEN` | The coverage may not be sent to Codecov |

**For PyPI**, there is no secret. Declare the official repository as a
[trusted publisher](https://docs.pypi.org/trusted-publishers/) of the `libwconr` project, with
the workflow `publish-wrappers-python.yml` and the environment `pypi`. For the test site, use the
environment `testpypi`.

**For the documentation**, choose **GitHub Actions** as the source in **Settings > Pages**.

**For the package server**, run `python hosting/prepare_production.py <server> --repo <owner/repository>`.
It creates the keys and the passwords, and fills the environment `production`:

| Name | Type | Needed |
|------|------|--------|
| `DEPLOY_HOST` | Variable | Yes. Nothing is deployed without it. |
| `DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS` | Secret | Yes |
| `WCR_PASSWORD`, `WCR_RSA_PASS` | Secret | Yes, 12 characters or more |
| `DEPLOY_USER`, `DEPLOY_PORT` | Variable | No: `debian` and `22` |
| `DOMAIN` | Variable | For HTTPS |
| `WCR_ACCESS` | Secret | To ask an access key on the WCR protocol |
| `HUB_ENABLED` | Variable | `true` to run the community hub |
| `POSTGRES_PASSWORD`, `API_SECRET_KEY` | Secret | With the hub |

[hosting/README.md](../../hosting/README.md) (French) explains the options, and how to do it by hand.

## Package server

`ansible/deploy.yml` installs the servers on a Debian or Ubuntu machine: the source over HTTP and
over the WCR protocol, HTTPS if there is a domain, and the hub if it is enabled. The workflow runs
it, and you can run it yourself. Everything about the operation of the server is in
[hosting/README.md](../../hosting/README.md).
