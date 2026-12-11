"""Tests for ``sync_env.sh``, run against a fake ``bw`` CLI (no vault, no network)."""

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest
from dotenv import dotenv_values

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "sync_env.sh"

pytestmark = pytest.mark.skipif(
    any(shutil.which(tool) is None for tool in ("bash", "jq", "base64")),
    reason="sync_env.sh needs bash, jq and base64",
)

BASH = shutil.which("bash") or "bash"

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
# The subcommand named in $FAKE_BW_FAIL fails.
echo "$*" >> "$FAKE_BW_DIR/calls.log"
if [ "$1" = "${FAKE_BW_FAIL:-}" ]; then echo "fake failure" >&2; exit 1; fi
case "$1" in
  status) cat "$FAKE_BW_DIR/status.json" ;;
  unlock) echo "fake-session" ;;
  sync)
    if [ -z "${BW_SESSION:-}" ]; then echo "Vault is locked." >&2; exit 1; fi ;;
  get)
    if [ -z "${BW_SESSION:-}" ]; then echo "Vault is locked." >&2; exit 1; fi
    echo "$BW_SESSION" > "$FAKE_BW_DIR/session_used"
    file="$FAKE_BW_DIR/$(echo "$3" | tr '/' '_').json"
    if [ ! -f "$file" ]; then echo "Not found." >&2; exit 1; fi
    cat "$file" ;;
  *) echo "unexpected bw call: $*" >&2; exit 64 ;;
esac
"""


def _item(item_name: str, fields: dict[str, str]) -> str:
    """Builds the JSON ``bw get item`` returns for a note with custom fields."""
    return json.dumps(
        {
            "name": item_name,
            "type": 2,
            "fields": [
                {"name": name, "value": value, "type": 1}
                for name, value in fields.items()
            ],
        }
    )


def _warning(stderr: str, word: str) -> str:
    """Returns the script's warning lines that contain ``word``, joined."""
    return "\n".join(
        line
        for line in stderr.splitlines()
        if line.startswith("sync_env:") and word in line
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
        """The file the script writes."""
        return self.root / ".env"

    @property
    def backup_file(self) -> Path:
        """Where the script saves a hand-written ``.env``."""
        return self.root / ".env.bak"

    def leftovers(self) -> list[str]:
        """Names of the temporary files the script left behind."""
        return [path.name for path in self.root.glob(".env.tmp.*")]

    def set_status(
        self, status: str, server: str = "https://vault.bitwarden.eu"
    ) -> None:
        (self.bw_dir / "status.json").write_text(
            json.dumps({"serverUrl": server, "status": status})
        )

    def set_raw_status(self, text: str) -> None:
        (self.bw_dir / "status.json").write_text(text)

    def set_item(self, name: str, fields: dict[str, str]) -> None:
        self.set_raw_item(name, _item(name, fields))

    def set_raw_item(self, name: str, text: str) -> None:
        """Makes ``bw get item <name>`` print ``text`` as it is."""
        (self.bw_dir / f"{name.replace('/', '_')}.json").write_text(text)

    def calls(self) -> list[str]:
        log = self.bw_dir / "calls.log"
        return log.read_text().splitlines() if log.exists() else []

    def run(
        self,
        *args: str,
        session: str | None = "s",
        failing: str | None = None,
        path: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """Runs the script.

        Args:
            *args: Options passed to the script.
            session: Value of ``BW_SESSION``, or None to leave it unset.
            failing: The ``bw`` subcommand that must fail, if any.
            path: A ``PATH`` to use in place of the fake ``bw`` + the real one.
        """
        env = {
            "PATH": path or f"{self.bin_dir}{os.pathsep}{os.environ['PATH']}",
            "FAKE_BW_DIR": str(self.bw_dir),
            "HOME": str(self.root),
        }
        if session is not None:
            env["BW_SESSION"] = session
        if failing is not None:
            env["FAKE_BW_FAIL"] = failing
        return subprocess.run(
            [BASH, str(self.root / "sync_env.sh"), *args],
            capture_output=True,
            text=True,
            env=env,
            cwd=self.root.parent,  # the script must not depend on the cwd
            check=False,
        )

    def values(self) -> dict[str, str]:
        """Parses the generated file the way the backend does."""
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

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    text = sandbox.env_file.read_text()
    assert "\nBUCKET_REGION=eu-central-1\n" in text
    assert "# BUCKET_REGION" not in text
    assert "# Signing region (default: ams3)\n" in text


def test_values_never_appear_in_output(sandbox: Sandbox) -> None:
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": "s3cr3t-value"})

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    assert "s3cr3t-value" not in result.stdout + result.stderr


@pytest.mark.parametrize(
    "value",
    [
        "with space",
        "hash#inside",
        "a #comment",
        'dq"uote',
        "dollar$sign",
        "a=b&c;d|e",
        r"back\slash",
        r"two\\backslashes",
        "trail ",
        " lead",
        "",
    ],
)
def test_special_characters_survive_a_dotenv_round_trip(
    sandbox: Sandbox, value: str
) -> None:
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": value})

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    assert sandbox.values()["GEMINI_API_KEY"] == value


@pytest.mark.parametrize(
    "value",
    [
        "s3cr3t\nmore",
        "s3cr3t\n",
        "s3cr3t\rmore",
        "s3cr3t's",
        # python-dotenv reads the backslash as escaping the closing quote, and
        # then loses every variable down to the next quote in the file.
        "s3cr3t\\",
        "s3cr3t\\\\",
    ],
)
def test_unwritable_value_aborts_and_keeps_the_old_file(
    sandbox: Sandbox, value: str
) -> None:
    sandbox.env_file.write_text("OLD=1\n")
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": value})

    result = sandbox.run()

    assert result.returncode != 0
    assert "GEMINI_API_KEY" in result.stderr
    assert "s3cr3t" not in result.stdout + result.stderr
    assert sandbox.env_file.read_text() == "OLD=1\n"
    assert not sandbox.backup_file.exists()
    assert sandbox.leftovers() == []


def test_existing_env_is_backed_up_and_new_file_is_private(sandbox: Sandbox) -> None:
    sandbox.env_file.write_text("OLD=1\n")
    sandbox.env_file.chmod(0o644)  # loose, whatever the umask of the caller
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": "dev-key"})

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    assert sandbox.backup_file.read_text() == "OLD=1\n"
    assert stat.S_IMODE(sandbox.env_file.stat().st_mode) == 0o600
    assert stat.S_IMODE(sandbox.backup_file.stat().st_mode) == 0o600
    assert sandbox.leftovers() == []


def test_second_run_keeps_the_hand_written_backup(sandbox: Sandbox) -> None:
    sandbox.env_file.write_text("OLD=1\n")
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": "dev-key"})

    first = sandbox.run()
    second = sandbox.run()

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert sandbox.backup_file.read_text() == "OLD=1\n"
    assert ".env.bak" in first.stderr
    assert ".env.bak" not in second.stderr


def test_backup_replaces_a_loose_file_and_does_not_follow_a_symlink(
    sandbox: Sandbox,
) -> None:
    outside = sandbox.root / "outside.txt"
    outside.write_text("untouched\n")
    sandbox.backup_file.symlink_to(outside)
    sandbox.env_file.write_text("OLD=1\n")
    sandbox.env_file.chmod(0o644)
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": "dev-key"})

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    assert outside.read_text() == "untouched\n"
    assert not sandbox.backup_file.is_symlink()
    assert sandbox.backup_file.read_text() == "OLD=1\n"
    assert stat.S_IMODE(sandbox.backup_file.stat().st_mode) == 0o600


def test_backup_does_not_land_inside_a_symlinked_directory(sandbox: Sandbox) -> None:
    outside = sandbox.root / "outside"
    outside.mkdir()
    sandbox.backup_file.symlink_to(outside)
    sandbox.env_file.write_text("OLD=1\n")
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": "dev-key"})

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    assert list(outside.iterdir()) == []
    assert not sandbox.backup_file.is_symlink()
    assert sandbox.backup_file.read_text() == "OLD=1\n"


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a file of mode 000")
def test_failed_backup_keeps_the_previous_backup(sandbox: Sandbox) -> None:
    sandbox.backup_file.write_text("OLDER=1\n")
    sandbox.env_file.write_text("OLD=1\n")
    sandbox.env_file.chmod(0o000)
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": "dev-key"})

    result = sandbox.run()

    sandbox.env_file.chmod(0o600)
    assert result.returncode != 0
    assert sandbox.backup_file.read_text() == "OLDER=1\n"
    assert sandbox.env_file.read_text() == "OLD=1\n"
    assert sandbox.leftovers() == []


def test_env_that_is_a_directory_is_refused(sandbox: Sandbox) -> None:
    sandbox.env_file.mkdir()
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": "dev-key"})

    result = sandbox.run()

    assert result.returncode != 0
    assert "not a regular file" in result.stderr
    # mv would have dropped the file with the values inside the directory.
    assert list(sandbox.env_file.iterdir()) == []


def test_server_url_with_a_trailing_slash_is_accepted(sandbox: Sandbox) -> None:
    sandbox.set_status("unlocked", "https://vault.bitwarden.eu/")
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": "dev-key"})

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    assert sandbox.values()["GEMINI_API_KEY"] == "dev-key"


def test_vault_field_missing_from_template_is_reported(sandbox: Sandbox) -> None:
    sandbox.set_item(
        "rag_podcast/dev", {"NOT_IN_TEMPLATE": "x", "GEMINI_API_KEY": "dev-key"}
    )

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
    # The session the unlock returned reaches the commands that follow.
    assert (sandbox.bw_dir / "session_used").read_text().strip() == "fake-session"
    assert sandbox.values()["GEMINI_API_KEY"] == "dev-key"


@pytest.mark.parametrize(
    ("args", "setup", "expected"),
    [
        (("--staging",), {}, "--staging"),
        (("--dev", "--prod"), {}, "only one"),
        ((), {"status": "unauthenticated"}, "bw login"),
        ((), {"server": "https://vault.bitwarden.com"}, "vault.bitwarden.eu"),
        ((), {}, "could not read the Bitwarden item"),  # item absent
        ((), {"status": "paused"}, "unexpected Bitwarden status"),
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


def test_short_help_option(sandbox: Sandbox) -> None:
    result = sandbox.run("-h")

    assert result.returncode == 0
    assert "Usage" in result.stdout
    assert sandbox.calls() == []


def test_repeating_the_same_option_is_accepted(sandbox: Sandbox) -> None:
    sandbox.set_item("rag_podcast/prod", {"GEMINI_API_KEY": "prod-key"})

    result = sandbox.run("--prod", "--prod")

    assert result.returncode == 0, result.stderr
    assert sandbox.values()["GEMINI_API_KEY"] == "prod-key"
    # Production values in a local file are worth a warning.
    assert "production" in result.stderr


def test_dev_run_does_not_warn_about_production(sandbox: Sandbox) -> None:
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": "dev-key"})

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    assert "production" not in result.stderr


@pytest.mark.parametrize(
    ("raw_item", "expected"),
    [
        ('{"name": "rag_podcast/dev", "fields": "oops"}', "custom fields"),
        ('{"name": "rag_podcast/dev"}', "no custom field"),
        ('{"name": "rag_podcast/dev", "fields": []}', "no custom field"),
        ('["not", "an", "item"]', "did not return an item"),
        ("not json", "did not return an item"),
        # "bw get item" searches: a near match must not fill .env.
        (
            '{"name": "rag_podcast/dev-old", "fields": '
            '[{"name": "GEMINI_API_KEY", "value": "x", "type": 0}]}',
            "did not return an item",
        ),
        # The same field twice: neither value is picked silently.
        (
            '{"name": "rag_podcast/dev", "fields": ['
            '{"name": "GEMINI_API_KEY", "value": "first", "type": 0}, '
            '{"name": "GEMINI_API_KEY", "value": "second", "type": 0}]}',
            "GEMINI_API_KEY: the item has this field twice",
        ),
        # bash would drop the NUL and write a different value.
        (
            '{"name": "rag_podcast/dev", "fields": '
            '[{"name": "GEMINI_API_KEY", "value": "a\\u0000b", "type": 0}]}',
            "GEMINI_API_KEY: the value contains a NUL",
        ),
        # A field, but none that names a template variable.
        (
            '{"name": "rag_podcast/dev", "fields": '
            '[{"name": "NOT_IN_TEMPLATE", "value": "x", "type": 0}]}',
            "names a variable",
        ),
    ],
)
def test_unusable_item_aborts_and_keeps_the_old_file(
    sandbox: Sandbox, raw_item: str, expected: str
) -> None:
    sandbox.env_file.write_text("OLD=1\n")
    sandbox.set_raw_item("rag_podcast/dev", raw_item)

    result = sandbox.run()

    assert result.returncode != 0
    assert expected in result.stderr
    assert sandbox.env_file.read_text() == "OLD=1\n"
    assert not sandbox.backup_file.exists()
    assert sandbox.leftovers() == []


def test_linked_and_badly_named_fields_are_skipped(sandbox: Sandbox) -> None:
    sandbox.set_raw_item(
        "rag_podcast/dev",
        json.dumps(
            {
                "name": "rag_podcast/dev",
                "fields": [
                    {"name": "GEMINI_API_KEY", "value": "dev-key", "type": 1},
                    {"name": "FEED_URL", "value": None, "linkedId": 100, "type": 3},
                    {"name": "bad name", "value": "x", "type": 0},
                    {"name": None, "value": "x", "type": 0},
                    {"name": "POSTGRES_PORT", "value": 6543, "type": 0},
                    {"name": "BUCKET_REGION", "value": None, "type": 0},
                ],
            }
        ),
    )

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    values = sandbox.values()
    assert values["GEMINI_API_KEY"] == "dev-key"
    assert values["FEED_URL"] == "https://example.com/feed.xml"
    assert values["POSTGRES_PORT"] == "6543"
    assert values["BUCKET_REGION"] == ""
    assert "bad name" not in sandbox.env_file.read_text()
    # A field that was not read is named, so a typo does not pass unseen.
    skipped = _warning(result.stderr, "skipped")
    assert '"bad name"' in skipped
    assert '"FEED_URL"' in skipped
    assert "(no name)" in skipped
    assert "GEMINI_API_KEY" not in skipped
    assert "POSTGRES_PORT" not in skipped


def test_field_name_with_a_stray_space_is_reported(sandbox: Sandbox) -> None:
    sandbox.set_item(
        "rag_podcast/dev",
        {"GEMINI_API_KEY ": "s3cr3t-value", "FEED_URL": "https://example.com/x"},
    )

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    assert '"GEMINI_API_KEY "' in _warning(result.stderr, "skipped")
    assert "s3cr3t-value" not in result.stdout + result.stderr
    assert sandbox.values()["GEMINI_API_KEY"] == "your_gemini_api_key_here"


def test_field_name_ending_in_a_newline_is_skipped(sandbox: Sandbox) -> None:
    sandbox.set_item(
        "rag_podcast/dev",
        {"GEMINI_API_KEY\n": "s3cr3t-value", "FEED_URL": "https://example.com/x"},
    )

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    # "$" in the name pattern would accept it: it matches before a last newline.
    assert '"GEMINI_API_KEY\\n"' in _warning(result.stderr, "skipped")
    assert _warning(result.stderr, "ignored") == ""


def test_skipped_field_is_reported_when_nothing_else_is_usable(
    sandbox: Sandbox,
) -> None:
    sandbox.env_file.write_text("OLD=1\n")
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY ": "s3cr3t-value"})

    result = sandbox.run()

    assert result.returncode != 0
    assert '"GEMINI_API_KEY "' in _warning(result.stderr, "skipped")
    assert "s3cr3t-value" not in result.stdout + result.stderr
    assert sandbox.env_file.read_text() == "OLD=1\n"


@pytest.mark.parametrize("value", ["", None])
def test_empty_vault_value_is_written_and_reported(
    sandbox: Sandbox, value: str | None
) -> None:
    sandbox.set_raw_item(
        "rag_podcast/dev",
        json.dumps(
            {
                "name": "rag_podcast/dev",
                "fields": [
                    {"name": "GEMINI_API_KEY", "value": "dev-key", "type": 1},
                    {"name": "POSTGRES_PORT", "value": value, "type": 0},
                ],
            }
        ),
    )

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    # An empty field is a legitimate way to blank a placeholder, so it is
    # written, but it replaces a template default and must not do so silently.
    assert sandbox.values()["POSTGRES_PORT"] == ""
    empty = _warning(result.stderr, "empty")
    assert "POSTGRES_PORT" in empty
    assert "GEMINI_API_KEY" not in empty


def test_no_empty_or_skipped_warning_on_a_clean_item(sandbox: Sandbox) -> None:
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": "dev-key"})

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    assert _warning(result.stderr, "skipped") == ""
    assert _warning(result.stderr, "empty") == ""


def test_interpolation_in_a_vault_value_is_reported(sandbox: Sandbox) -> None:
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": "pre${HOME}post"})

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    assert "GEMINI_API_KEY" in result.stderr
    assert "pre${HOME}post" not in result.stdout + result.stderr
    assert sandbox.values()["GEMINI_API_KEY"] == "pre${HOME}post"


def test_variable_set_twice_in_the_template_is_enabled_once(sandbox: Sandbox) -> None:
    (sandbox.root / ".env.example").write_text(
        "# BUCKET_REGION=ams3\n#BUCKET_REGION=fra1\n# FEED_URL=old\nFEED_URL=new"
    )
    sandbox.set_item("rag_podcast/dev", {"BUCKET_REGION": "eu", "FEED_URL": "vault"})

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    lines = sandbox.env_file.read_text().splitlines()
    assert lines.count("BUCKET_REGION=eu") == 1
    assert "#BUCKET_REGION=fra1" in lines
    # The active line is the last one and has no newline: it is still seen.
    assert lines.count("FEED_URL=vault") == 1
    assert "# FEED_URL=old" in lines


def test_template_without_final_newline_keeps_its_last_line(sandbox: Sandbox) -> None:
    (sandbox.root / ".env.example").write_text("FEED_URL=a\nGEMINI_API_KEY=placeholder")
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": "dev-key"})

    result = sandbox.run()

    assert result.returncode == 0, result.stderr
    assert sandbox.env_file.read_text().endswith("GEMINI_API_KEY=dev-key\n")


@pytest.mark.parametrize(
    ("failing", "status", "expected"),
    [
        ("status", "unlocked", "'bw status' failed"),
        ("sync", "unlocked", "'bw sync' failed"),
        ("unlock", "locked", "could not unlock"),
    ],
)
def test_failing_bw_command_aborts_and_writes_nothing(
    sandbox: Sandbox, failing: str, status: str, expected: str
) -> None:
    sandbox.set_status(status)
    sandbox.set_item("rag_podcast/dev", {"GEMINI_API_KEY": "dev-key"})

    result = sandbox.run(failing=failing, session=None)

    assert result.returncode != 0
    assert expected in result.stderr
    assert not sandbox.env_file.exists()


def test_status_that_is_not_json_is_explained(sandbox: Sandbox) -> None:
    sandbox.set_raw_status("A new version of bw is available\n")

    result = sandbox.run()

    assert result.returncode != 0
    assert "did not return a JSON object" in result.stderr
    assert not sandbox.env_file.exists()


@pytest.mark.parametrize("missing", ["bw", "jq", "base64"])
def test_missing_tool_is_reported(
    sandbox: Sandbox, tmp_path: Path, missing: str
) -> None:
    tools = tmp_path / "tools"
    tools.mkdir()
    for tool in {"bw", "jq", "base64", "dirname"} - {missing}:
        found = sandbox.bin_dir / "bw" if tool == "bw" else shutil.which(tool)
        (tools / tool).symlink_to(found or tool)

    result = sandbox.run(path=str(tools))

    assert result.returncode != 0
    assert f"'{missing}' is not installed" in result.stderr
    assert not sandbox.env_file.exists()
