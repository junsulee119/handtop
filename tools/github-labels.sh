#!/bin/bash
set -euo pipefail

usage() {
    printf 'Usage: %s [--repo OWNER/NAME] [--dry-run]\n' "${0##*/}"
}

repo_args=()
dry_run=false
while (( $# )); do
    case "$1" in
        --repo)
            if (( $# < 2 )) || [[ ! "$2" =~ ^[A-Za-z0-9-]+/[A-Za-z0-9_.-]+$ ]]; then
                usage >&2
                exit 2
            fi
            repo_args=(--repo "$2")
            shift 2
            ;;
        --dry-run)
            dry_run=true
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            usage >&2
            exit 2
            ;;
    esac
done

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
shopt -s nullglob
profiles=(ports/profiles/models/*.toml)
if (( ${#profiles[@]} == 0 )); then
    printf 'No model profiles found in ports/profiles/models.\n' >&2
    exit 1
fi

models=()
for profile in "${profiles[@]}"; do
    model="${profile##*/}"
    model="${model%.toml}"
    if [[ ! "$model" =~ ^[a-z0-9-]{1,32}$ ]]; then
        printf 'Invalid model profile name: %s\n' "$profile" >&2
        exit 1
    fi
    models+=("$model")
done

label() {
    local name="$1" color="$2" description="$3"
    local -a command=(gh label create "$name" --force --color "$color" --description "$description" "${repo_args[@]}")
    if "$dry_run"; then
        printf '%q' "${command[0]}"
        printf ' %q' "${command[@]:1}"
        printf '\n'
    else
        "${command[@]}"
    fi
}

label bug d73a4a 'Something is broken'
label enhancement a2eeef 'A new feature or improvement'
label needs-triage fbca04 'Needs an area or model review'
label area:display 1d76db 'Screen, brightness, or external displays'
label area:controls 5319e7 'Gamepad, keyboard, mouse, or controller mapping'
label area:sound 0e8a16 'Audio input, output, or volume'
label area:wifi 006b75 'Wi-Fi setup and connections'
label area:bluetooth 0366d6 'Bluetooth pairing and devices'
label area:video 7057ff 'Video playback and decoding'
label area:sleep 1a47a1 'Sleep, wake, or screen-off behavior'
label area:update e99695 'Installing or updating Handtop'
label area:apps c5def5 'Desktop applications'
label area:other d4c5f9 'An area outside the listed categories'

for model in "${models[@]}"; do
    label "device:$model" bfdadc "Reports for $model"
done
