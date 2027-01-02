import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

_DEFAULT_API_URL = "https://91.134.65.7/api/v1"
_TIMEOUT = 30       # seconds
_TOKEN_PATH = os.path.expanduser("~/.config/wcr/token")

def _api_url() -> str:
    return os.environ.get("WCR_API_URL", _DEFAULT_API_URL)

_FIELD_HINTS = {
    "email": "not a valid email (e.g. user@example.com)",
    "password": "must be at least 8 characters",
    "username": "must be between 3 and 50 characters",
}

def _format_error(detail) -> str:
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        parts = []
        for err in detail:
            field = err.get("loc", [])[-1] if err.get("loc") else "?"
            parts.append(f"{field}: {_FIELD_HINTS.get(field, err.get('msg', 'invalid'))}")
        return "\n".join(parts)
    return str(detail)

def _error_text(error: HTTPError) -> str:
    """message of the hub, or the text of a proxy that answered in its place"""
    content = error.read().decode("utf-8", errors="replace").strip()
    try:
        return _format_error(json.loads(content)["detail"])
    except (ValueError, KeyError, TypeError):
        # an HTML page would not help
        return content if content and len(content) < 200 and "<" not in content else f"{error.code} {error.reason}"

def _send(req: Request) -> dict:
    try:
        with urlopen(req, timeout=_TIMEOUT) as resp:
            return json.loads(resp.read())
    except HTTPError as e:
        raise RuntimeError(_error_text(e)) from e
    except URLError as e:
        raise RuntimeError(f"cannot reach the hub ({e.reason})") from e
    except (OSError, ValueError) as e:
        raise RuntimeError(f"no usable answer from the hub ({e})") from e

def _post(endpoint: str, body: dict, token: str | None = None) -> dict:
    url = f"{_api_url()}{endpoint}"
    data = json.dumps(body).encode()
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    return _send(Request(url, data=data, headers=headers, method="POST"))

def _get(endpoint: str, token: str | None = None) -> dict:
    url = f"{_api_url()}{endpoint}"
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    return _send(Request(url, headers=headers, method="GET"))

def save_token(token: str) -> None:
    os.makedirs(os.path.dirname(_TOKEN_PATH), exist_ok=True)
    # readable by its owner only, also when an older version left another mode
    temporary = f"{_TOKEN_PATH}.tmp"
    if os.path.exists(temporary):
        os.remove(temporary)
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        f.write(token)
    os.replace(temporary, _TOKEN_PATH)

def load_token() -> str | None:
    try:
        with open(_TOKEN_PATH) as f:
            return f.read().strip()
    except FileNotFoundError:
        return None

def register(username: str, email: str, password: str, full_name: str | None = None) -> dict:
    body = {"username": username, "email": email, "password": password}
    if full_name:
        body["full_name"] = full_name
    return _post("/auth/register", body)

def login(email: str, password: str) -> str:
    resp = _post("/auth/login", {"email": email, "password": password})
    token = resp["access_token"]
    save_token(token)
    return token

def get_me(token: str) -> dict:
    return _get("/users/me", token)
