"""Shared backend settings. Configuration file is managed by the operator."""
import os
import json
from pathlib import Path
from dataclasses import dataclass
from urllib.parse import urlsplit

@dataclass(frozen=True)
class BackendConfig:
    mode: str
    url: str
    token_file: str
    allow_http: bool

def load_config():
    path = os.getenv("SMARTTERMINAL_CONFIG_FILE")
    if path:
        data = json.loads(Path(path).read_text())
    else:
        data = {
            "mode": os.getenv("SMARTTERMINAL_MODE", "demo"),
            "url": os.getenv("OPENCLOCKWORK_URL", ""),
            "token_file": os.getenv("OPENCLOCKWORK_TOKEN_FILE", ""),
            "allow_http": os.getenv("SMARTTERMINAL_ALLOW_HTTP") == "1",
        }
    config = BackendConfig(**data)
    if config.mode not in ("demo", "live") or type(config.allow_http) is not bool:
        raise ValueError("Invalid backend settings")
    if config.mode == "live":
        url = urlsplit(config.url)
        if not url.hostname or url.username or url.password or url.path not in ("", "/") or url.query or url.fragment:
            raise ValueError("Invalid server origin")
        if url.scheme != "https" and not (config.allow_http and url.scheme == "http"):
            raise ValueError("HTTPS required")
        if not Path(config.token_file).is_absolute():
            raise ValueError("Absolute token path required")
    return config
