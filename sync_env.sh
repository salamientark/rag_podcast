#!/usr/bin/env bash
# Generate .env from .env.example, with values taken from Bitwarden.
# Run ./sync_env.sh --help for usage.
set -euo pipefail

readonly BW_SERVER="https://vault.bitwarden.eu"
readonly ITEM_DEV="rag_podcast/dev"
readonly ITEM_PROD="rag_podcast/prod"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly ROOT
readonly TEMPLATE="$ROOT/.env.example"
readonly TARGET="$ROOT/.env"
readonly BACKUP="$ROOT/.env.bak"

# Values that python-dotenv and a shell both read unchanged without quotes.
readonly PLAIN_VALUE='^[A-Za-z0-9_./:@%+=,-]*$'
readonly ACTIVE_LINE='^([A-Za-z_][A-Za-z0-9_]*)=(.*)$'
readonly COMMENTED_LINE='^#[[:space:]]?([A-Z][A-Z0-9_]*)=(.*)$'

usage() {
  cat <<EOF
Usage: ./sync_env.sh [--dev | --prod | --help]

Writes .env at the repository root: the structure and variable list come from
.env.example, the values from one Bitwarden item on $BW_SERVER.

  --dev    use the item "$ITEM_DEV" (default when no option is given)
  --prod   use the item "$ITEM_PROD"
  --help   show this help

Each item is a secure note with one custom field per variable, the field named
exactly like the variable (GEMINI_API_KEY, BACKEND_URL, ...).

  - A variable with a field gets the field's value.
  - A variable without a field keeps its .env.example value, and is listed.
  - A commented variable (# BUCKET_REGION=...) is enabled if a field exists.
  - A field naming no variable of .env.example is ignored, and is listed.

An existing .env is saved to .env.bak first. Values are never printed.

Needs: bw (Bitwarden CLI, logged in: "bw config server $BW_SERVER" then
"bw login") and jq. A locked vault asks for the master password, unless
BW_SESSION already holds a valid session.
EOF
}

die() {
  echo "sync_env: error: $*" >&2
  exit 1
}

warn() {
  echo "sync_env: $*" >&2
}

# Sets ENV_NAME from the options; exits on --help or misuse. It sets a global
# rather than printing: inside $(...) its exit would only leave the subshell.
ENV_NAME=""
parse_args() {
  local chosen=""
  local arg
  for arg in "$@"; do
    case "$arg" in
      -h | --help)
        usage
        exit 0
        ;;
      --dev | --prod)
        if [[ -n "$chosen" && "$chosen" != "${arg#--}" ]]; then
          echo "sync_env: error: only one of --dev and --prod can be given" >&2
          exit 2
        fi
        chosen="${arg#--}"
        ;;
      *)
        echo "sync_env: error: unknown option: $arg" >&2
        usage >&2
        exit 2
        ;;
    esac
  done
  ENV_NAME="${chosen:-dev}"
}

check_requirements() {
  ((BASH_VERSINFO[0] >= 4)) || die "bash 4 or newer is needed"
  local tool
  for tool in bw jq base64; do
    command -v "$tool" >/dev/null || die "'$tool' is not installed"
  done
  [[ -f "$TEMPLATE" ]] || die "template not found: $TEMPLATE (.env.example)"
}

# Checks the server and the login, and unlocks the vault if it is locked.
open_vault() {
  local status_json server status
  status_json="$(bw status)" || die "'bw status' failed"
  server="$(jq -r '.serverUrl // "https://vault.bitwarden.com"' <<<"$status_json")"
  status="$(jq -r '.status // "unknown"' <<<"$status_json")"

  [[ "${server%/}" == "$BW_SERVER" ]] ||
    die "bw points at $server, expected $BW_SERVER. Run: bw logout; bw config server $BW_SERVER; bw login"

  case "$status" in
    unlocked) ;;
    locked)
      BW_SESSION="$(bw unlock --raw)" || die "could not unlock the vault"
      export BW_SESSION
      ;;
    unauthenticated) die "not logged in to Bitwarden. Run: bw login" ;;
    *) die "unexpected Bitwarden status: $status" ;;
  esac

  bw sync >/dev/null || die "'bw sync' failed"
}

# Fills VAULT (name -> value) from the custom fields of the item JSON in $1.
declare -A VAULT=()
load_fields() {
  local item_json="$1" name encoded
  jq -e 'type == "object"' <<<"$item_json" >/dev/null ||
    die "Bitwarden returned something that is not an item"
  # Linked fields (type 3) hold a reference, not a value. Values travel in
  # base64 so that a newline inside one cannot be mistaken for a new field.
  while IFS=$'\t' read -r name encoded; do
    VAULT["$name"]="$(base64 -d <<<"$encoded")"
  done < <(
    jq -r '
      (.fields // [])[]
      | select(.type != 3 and (.name | type) == "string")
      | select(.name | test("^[A-Za-z_][A-Za-z0-9_]*$"))
      | [.name, ((.value // "") | tostring | @base64)]
      | @tsv' <<<"$item_json"
  )
}

# Prints "NAME=value" in a form python-dotenv reads back as the exact value.
format_assignment() {
  local name="$1" value="$2"
  if [[ "$value" == *$'\n'* || "$value" == *$'\r'* ]]; then
    die "$name: the value spans several lines, which .env cannot hold"
  fi
  if [[ "$value" == *"'"* ]]; then
    die "$name: the value contains a single quote, which cannot be written safely"
  fi
  if [[ "$value" =~ $PLAIN_VALUE ]]; then
    printf '%s=%s\n' "$name" "$value"
  else
    # Single quotes keep '#', spaces and '$' literal. python-dotenv reads a
    # backslash inside them as an escape character, so it is doubled.
    printf "%s='%s'\n" "$name" "${value//\\/\\\\}"
  fi
}

# Prints the new file: the template, with values from VAULT. Records in KEPT
# the variables left at their template value and in USED the fields consumed.
KEPT=()
declare -A USED=()
render() {
  local env_name="$1" item_name="$2" line name
  printf '# Generated by sync_env.sh --%s from the Bitwarden item "%s" on %s.\n' \
    "$env_name" "$item_name" "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  printf '# Change a value in Bitwarden and run the script again: this file is overwritten.\n\n'

  while IFS= read -r line || [[ -n "$line" ]]; do
    if [[ "$line" =~ $ACTIVE_LINE ]]; then
      name="${BASH_REMATCH[1]}"
      if [[ -v VAULT["$name"] ]]; then
        format_assignment "$name" "${VAULT[$name]}"
        USED["$name"]=1
      else
        printf '%s\n' "$line"
        KEPT+=("$name")
      fi
    elif [[ "$line" =~ $COMMENTED_LINE && -v VAULT["${BASH_REMATCH[1]}"] ]]; then
      name="${BASH_REMATCH[1]}"
      format_assignment "$name" "${VAULT[$name]}"
      USED["$name"]=1
    else
      printf '%s\n' "$line"
    fi
  done <"$TEMPLATE"
}

report() {
  local env_name="$1" name
  local unused=() interpolated=()
  for name in "${!VAULT[@]}"; do
    [[ -v USED["$name"] ]] || unused+=("$name")
    [[ -v USED["$name"] && "${VAULT[$name]}" == *'${'* ]] && interpolated+=("$name")
  done

  if ((${#KEPT[@]})); then
    warn "kept the .env.example value (no field in Bitwarden): ${KEPT[*]}"
  fi
  if ((${#unused[@]})); then
    warn "ignored Bitwarden fields that .env.example does not list: ${unused[*]}"
  fi
  if ((${#interpolated[@]})); then
    warn "these values contain \${...}, which the dotenv loader expands: ${interpolated[*]}"
  fi
  echo "Wrote $TARGET for the $env_name environment (${#USED[@]} values from Bitwarden)."
}

main() {
  local env_name item_name item_json tmp
  parse_args "$@"
  env_name="$ENV_NAME"
  [[ "$env_name" == "prod" ]] && item_name="$ITEM_PROD" || item_name="$ITEM_DEV"

  check_requirements
  open_vault
  item_json="$(bw get item "$item_name")" ||
    die "could not read the Bitwarden item \"$item_name\" (missing, or several items match that name)"
  load_fields "$item_json"

  umask 077
  tmp="$(mktemp "$ROOT/.env.tmp.XXXXXX")"
  # shellcheck disable=SC2064  # expand $tmp now: it is local to main
  trap "rm -f '$tmp'" EXIT
  # Not a pipeline or a subshell: render fills KEPT and USED, and must be able
  # to stop the script before the current .env is touched.
  render "$env_name" "$item_name" >"$tmp"

  if [[ -f "$TARGET" ]]; then
    cp "$TARGET" "$BACKUP"
    chmod 600 "$BACKUP"
  fi
  mv "$tmp" "$TARGET"
  report "$env_name"
}

main "$@"
