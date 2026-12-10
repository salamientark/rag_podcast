"""Tests for ``sync_env.sh``, run against a fake ``bw`` CLI (no vault, no network)."""

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "sync_env.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("jq") is None,
    reason="sync_env.sh needs bash and jq",
)

TEMPLATE = """\
# Feed URL
FEED_URL=https://example.com/feed.xml

GEMINI_API_KEY=your_gemini_api_key_here
POSTGRES_PORT=5432
BACKEND_URL=postgresql://${USER}@localhost:${POSTGRES_PORT}/db
# Signing region (default: ams3)
# BUCKET_REGION=ams3
# PROVIDER_MAX_ATTEMPTS=5
"""

FAKE_BW = """\
#!/usr/bin/env bash
# Fake Bitwarden CLI: answers from files in $FAKE_BW_DIR, logs calls.
echo "$*" >> "$FAKE_BW_DIR/calls.log"
case "$1" in
  status) cat "$FAKE_BW_DIR/status.json" ;;
  unlock) echo "fake-session" ;;
  sync) ;;
  get)
    file="$FAKE_BW_DIR/$(echo "$3" | tr '/' '_').json"
    if [ ! -f "$file" ]; then echo "Not found." >&2; exit 1; fi
    cat "$file" ;;
  *) echo "unexpected bw call: $*" >&2; exit 64 ;;
esac
"""


def _item(fields: dict[str, str]) -> str:
    """Builds the JSON ``bw get item`` returns for a note with custom fields."""
    return json.dumps(
        {
            "name": "item",
            "fields": [
                {"name": name, "value": value, "type": 1}
                for name, value in fields.items()
            ],
        }
    )


class Sandbox:
    """A copy of the script next to a template, with a fake ``bw`` on PATH."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.bw_dir = root / "fake_bw"
        self.bin_dir = root / "bin"
        self.bw_dir.mkdir()
        self.bin_dir.mkdir()
        shutil.copy(SCRIPT, root / "sync_env.sh")
        (root / ".env.example").write_text(TEMPLATE)
        fake = self.bin_dir / "bw"
        fake.write_text(FAKE_BW)
        fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
        self.set_status("unlocked")

    @property
    def env_file(self) -> Path:
        return self.root / ".env"

    def set_status(
        self, status: str, server: str = "https://vault.bitwarden.eu"
    ) -> None:
        (self.bw_dir / "status.json").write_text(
            json.dumps({"serverUrl": server, "status": status})
        )

    def set_item(self, name: str, fields: dict[str, str]) -> None:
        (self.bw_dir / f"{name.replace('/', '_')}.json").write_text(_item(fields))

    def calls(self) -> list[str]:
        log = self.bw_dir / "calls.log"
        return log.read_text().splitlines() if log.exists() else []

    def run(self, *args: str, session: str | None = "s") -> subprocess.CompletedProcess:
        env = {
            "PATH": f"{self.bin_dir}{os.pathsep}{os.environ['PATH']}",
            "FAKE_BW_DIR": str(self.bw_dir),
            "HOME": str(self.root),
        }
        if session is not None:
            env["BW_SESSION"] = session
        return subprocess.run(
            ["bash", str(self.root / "sync_env.sh"), *args],
            capture_output=True,
            text=True,
            env=env,
            cwd=self.root.parent,  # the script must not depend on the cwd
            check=False,
        )

    def values(self) -> dict[str, str]:
        """Parses the generated file the way the backend does."""
        from dotenv import dotenv_values

        return dict(dotenv_values(self.env_file, interpolate=False))


@pytest.fixture
def sandbox(tmp_path: Path) -> Sandbox:
    root = tmp_path / "repo"
    root.mkdir()
    return Sandbox(root)


def test_help_prints_usage_and_does_not_call_bitwarden(sandbox: Sandbox) -> None:
    result = sandbox.run("--help")

    assert result.returncode == 0
    for option in ("--help", "--dev", "--prod"):
        assert option in result.stdout
    assert sandbox.calls() == []
    assert not sandbox.env_file.exists()


def test_no_option_defaults_to_dev(sandbox: Sandbox) -> None:
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": "dev-key"})
    sandbox.set_item("rag_podcast/prod", {"GEMINI_API_KEY": "prod-key"})

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    assert sandbox.values()["GEMINI_API_KEY"] == "dev-key"
    assert "get item rag_podcast/dev" in sandbox.calls()


def test_prod_reads_the_prod_item(sandbox: Sandbox) -> None:
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": "dev-key"})
    sandbox.set_item("rag_podcast/prod", {"GEMINI_API_KEY": "prod-key"})

    result = sandbox.run("--prod")

    assert result.returncode == 0, result.stderr
    assert sandbox.values()["GEMINI_API_KEY"] == "prod-key"
    assert "prod" in sandbox.env_file.read_text().splitlines()[0]


def test_template_structure_and_unset_values_are_kept(sandbox: Sandbox) -> None:
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": "dev-key"})

    result = sandbox.run("--dev")

    text = sandbox.env_file.read_text()
    assert result.returncode == 0, result.stderr
    assert "# Feed URL\nFEED_URL=https://example.com/feed.xml\n" in text
    assert "POSTGRES_PORT=5432\n" in text
    # Interpolation written in the template is left for the dotenv loader.
    assert "BACKEND_URL=postgresql://${USER}@localhost:${POSTGRES_PORT}/db\n" in text
    assert "# PROVIDER_MAX_ATTEMPTS=5\n" in text
    # The variables the vault did not provide are reported, by name.
    assert "FEED_URL" in result.stderr
    assert "GEMINI_API_KEY" not in result.stderr


def test_commented_variable_is_enabled_when_the_vault_has_it(sandbox: Sandbox) -> None:
    sandbox.set_item("rag_podcast/dev", {"BUCKET_REGION": "eu-central-1"})

    sandbox.run()

    text = sandbox.env_file.read_text()
    assert "\nBUCKET_REGION=eu-central-1\n" in text
    assert "# BUCKET_REGION" not in text
    assert "# Signing region (default: ams3)\n" in text


def test_values_never_appear_in_output(sandbox: Sandbox) -> None:
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": "s3cr3t-value"})

    result = sandbox.run()

    assert "s3cr3t-value" not in result.stdout + result.stderr


@pytest.mark.parametrize(
    "value",
    ["with space", "hash#inside", "a #comment", 'dq"uote', "dollar$sign", "a=b&c;d|e"],
)
def test_special_characters_survive_a_dotenv_round_trip(
    sandbox: Sandbox, value: str
) -> None:
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": value})

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    assert sandbox.values()["GEMINI_API_KEY"] == value


@pytest.mark.parametrize("value", ["two\nlines", "it's"])
def test_unwritable_value_aborts_and_keeps_the_old_file(
    sandbox: Sandbox, value: str
) -> None:
    sandbox.env_file.write_text("OLD=1\n")
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": value})

    result = sandbox.run()

    assert result.returncode != 0
    assert "GEMINI_API_KEY" in result.stderr
    assert sandbox.env_file.read_text() == "OLD=1\n"


def test_existing_env_is_backed_up_and_new_file_is_private(sandbox: Sandbox) -> None:
    sandbox.env_file.write_text("OLD=1\n")
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": "dev-key"})

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    assert (sandbox.root / ".env.bak").read_text() == "OLD=1\n"
    assert stat.S_IMODE(sandbox.env_file.stat().st_mode) == 0o600
    assert stat.S_IMODE((sandbox.root / ".env.bak").stat().st_mode) == 0o600
    leftovers = [p.name for p in sandbox.root.glob(".env.tmp.*")]
    assert leftovers == []


def test_vault_field_missing_from_template_is_reported(sandbox: Sandbox) -> None:
    sandbox.set_item("rag_podcast/dev", {"NOT_IN_TEMPLATE": "x"})

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    assert "NOT_IN_TEMPLATE" in result.stderr
    assert "NOT_IN_TEMPLATE" not in sandbox.env_file.read_text()


def test_locked_vault_is_unlocked_when_no_session_is_set(sandbox: Sandbox) -> None:
    sandbox.set_status("locked")
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": "dev-key"})

    result = sandbox.run(session=None)

    assert result.returncode == 0, result.stderr
    assert "unlock --raw" in sandbox.calls()
    assert sandbox.values()["GEMINI_API_KEY"] == "dev-key"


@pytest.mark.parametrize(
    ("args", "setup", "expected"),
    [
        (("--staging",), {}, "--staging"),
        (("--dev", "--prod"), {}, "only one"),
        ((), {"status": "unauthenticated"}, "bw login"),
        ((), {"server": "https://vault.bitwarden.com"}, "vault.bitwarden.eu"),
        ((), {}, "rag_podcast/dev"),  # item absent from the vault
    ],
)
def test_failures_explain_themselves_and_write_nothing(
    sandbox: Sandbox, args: tuple[str, ...], setup: dict[str, str], expected: str
) -> None:
    sandbox.set_status(
        setup.get("status", "unlocked"),
        setup.get("server", "https://vault.bitwarden.eu"),
    )

    result = sandbox.run(*args)

    assert result.returncode != 0
    assert expected in result.stderr
    assert not sandbox.env_file.exists()


def test_missing_template_fails(sandbox: Sandbox) -> None:
    (sandbox.root / ".env.example").unlink()

    result = sandbox.run()

    assert result.returncode != 0
    assert ".env.example" in result.stderr
