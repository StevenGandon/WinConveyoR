# Hub API

The community hub is a [FastAPI](https://fastapi.tiangolo.com/) application with a PostgreSQL
database.

- [Run it](#run-it)
- [Requests](#requests)
- [Share a package](#share-a-package)
- [Settings](#settings)
- [The code](#the-code)

## Run it

With Docker:

```bash
cd api
docker compose up
```

It listens on <http://localhost:8010>. The interactive documentation is on
<http://localhost:8010/docs>, and the OpenAPI file on <http://localhost:8010/openapi.json>.

Without Docker, from the root of the repository:

```bash
pip install -r api/requirements.txt
export DATABASE_URL=postgresql+psycopg2://postgres:postgres@localhost:5432/abstract_api
export SECRET_KEY=$(openssl rand -hex 32)
uvicorn api.main:app --reload --port 8010
```

The tables are created at the first start. There is no migration tool: after a change in
`api/db/models`, an existing database must be changed by hand.

## Requests

All the paths start with `/api/v1`.

| Request | Effect | Token | Limit per minute |
|---------|--------|-------|------------------|
| `POST /auth/register` | Create an account | | 5 |
| `POST /auth/login` | Get a token | | 10 |
| `GET /users/me` | Your account | Yes | |
| `GET /users/{id}` | The public part of an account: name and date | | |
| `PUT /users/{id}` | Change your account | Yes | |
| `DELETE /users/{id}` | Delete your account and your packages | Yes | |
| `GET /packages?q=text` | List or search in names and descriptions | | 60 |
| `POST /packages` | Share a package | Yes | 10 |
| `GET /packages/{id}` | One package | | 60 |
| `GET /packages/{id}/download` | Its archive | | 60 |
| `DELETE /packages/{id}` | Delete your package | Yes | 20 |
| `GET /packages/{id}/source/...` | The package as a source, for `wcr install --source` | | |

The last one serves `pkgs.list`, `checksum.hsh`, `register/` and `pkgs/`, with the
[format of a source](package-format.md#a-source). It exists for built packages only.

Errors use the HTTP status and a JSON body: `{"detail": "..."}`.

## Share a package

```bash
API=http://localhost:8010/api/v1

curl -X POST $API/auth/register -H "Content-Type: application/json" \
  -d '{"username": "ann", "email": "ann@example.com", "password": "a-long-password"}'

TOKEN=$(curl -s -X POST $API/auth/login -H "Content-Type: application/json" \
  -d '{"email": "ann@example.com", "password": "a-long-password"}' \
  | python3 -c 'import json, sys; print(json.load(sys.stdin)["access_token"])')

curl -X POST $API/packages -H "Authorization: Bearer $TOKEN" \
  -F archive=@hello.tar.gz -F config=@hello.json
```

| Field | Content |
|-------|---------|
| `archive` | `.zip`, `.tar.gz` or `.tgz` |
| `config` | `.json` for a built package (the `infos_...` file), `.yml` or `.yaml` for an unbuilt one |

The names, versions, architectures and systems accept letters, digits and `. _ + -`.

## Settings

Environment variables, or a file `api/.env`:

| Variable | Meaning | Default |
|----------|---------|---------|
| `DATABASE_URL` | Database | PostgreSQL on this computer |
| `SECRET_KEY` | Signs the tokens. The API does not start without it. | none |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Life of a token | `30` |
| `STORAGE_DIR` | Folder of the shared files | `api/storage/packages` |
| `MAX_ARCHIVE_SIZE` | Largest archive accepted, in bytes | `536870912` |

## The code

| Folder | Content |
|--------|---------|
| `api/main.py` | Application |
| `api/src/v1/endpoints` | The requests, one file for each subject |
| `api/schemas` | What the requests receive and return |
| `api/db/models` | Tables |
| `api/core` | Settings, passwords and tokens, rate limits |
| `api/tests` | [Tests](testing.md) |
