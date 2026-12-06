"""Production mode must refuse to start with a weak JWT secret."""
import os
import subprocess
import sys

WEAK = [None, "dev-only-change-me", "too-short"]


def import_config(**env):
    clean = {k: v for k, v in os.environ.items() if k not in ("JWT_SECRET", "APP_ENV")}
    return subprocess.run([sys.executable, "-c", "import app.config"],
                          env={**clean, **env}, capture_output=True, text=True)


def test_production_rejects_missing_default_and_short_secrets():
    for secret in WEAK:
        env = {"APP_ENV": "production"}
        if secret:
            env["JWT_SECRET"] = secret
        result = import_config(**env)
        assert result.returncode != 0, secret
        assert "JWT_SECRET" in result.stderr


def test_production_accepts_a_long_secret_and_development_needs_none():
    assert import_config(APP_ENV="production", JWT_SECRET="x" * 40).returncode == 0
    assert import_config().returncode == 0
