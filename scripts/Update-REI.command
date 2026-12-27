#!/bin/bash
# Update only the user's installed checkout, even if this script was downloaded
# separately or launched from an unpacked release. Never reset or stash files.
set -euo pipefail

stop_update() {
    printf '%s\n' "$1" >&2
    exit 1
}

require_clean_checkout() {
    local state
    state="$(git status --porcelain --untracked-files=all)"
    [[ -z "$state" ]] || stop_update "REI has local changes. Save them before updating."
}

update_rei() {
    local root branch previous target origin
    root="${REI_INSTALL_DIR:-$HOME/RecursiveEpistemicIntelligence}"
    [[ -d "$root/.git" && -f "$root/pyproject.toml" && -d "$root/rei0" ]] ||
        stop_update "No REI Git installation at $root. To use an extracted copy, open Start-REI.command inside its scripts folder."
    cd -P "$root"
    unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR
    export GIT_TERMINAL_PROMPT=0
    origin="$(git remote get-url --all origin)"
    case "$origin" in
        https://github.com/ted-peters/RecursiveEpistemicIntelligence.git|https://github.com/ted-peters/RecursiveEpistemicIntelligence|git@github.com:ted-peters/RecursiveEpistemicIntelligence.git) ;;
        *) stop_update "The installed repository does not use the official REI origin. Update stopped." ;;
    esac
    branch="$(git symbolic-ref --quiet --short HEAD)" || stop_update "REI is on a detached commit."
    case "$branch" in
        main|challenge8-structured-output) ;;
        *) stop_update "Your working branch is $branch. Switch to main when ready to update." ;;
    esac
    require_clean_checkout
    previous="$(git rev-parse HEAD)"
    echo "Checking REI on GitHub for $PWD"
    git fetch --no-tags --no-recurse-submodules origin refs/heads/main:refs/remotes/origin/main ||
        stop_update "Could not fetch main. To start without updating, open Start-REI.command in the installed copy."
    target="$(git rev-parse --verify 'refs/remotes/origin/main^{commit}')"
    git merge-base --is-ancestor "$previous" "$target" ||
        stop_update "Your checkout contains commits outside main. A safe fast-forward is unavailable."
    git cat-file -e "$target:rei0/activity_subgroups.py" 2>/dev/null &&
        git cat-file -e "$target:scripts/start_rei_mac.sh" 2>/dev/null ||
        stop_update "GitHub main does not yet contain the Adaptive REI release. You can start the unpacked release directly."
    require_clean_checkout
    [[ "$(git symbolic-ref --quiet --short HEAD)" == "$branch" && "$(git rev-parse HEAD)" == "$previous" ]] ||
        stop_update "REI changed during the update. Please try again."
    if [[ "$branch" != main ]]; then
        # Retain the old branch intact. Never repoint a pre-existing main.
        if git show-ref --verify --quiet refs/heads/main; then
            git merge-base --is-ancestor refs/heads/main "$target" ||
                stop_update "Your local main has separate commits. Update stopped."
            git switch --no-overwrite-ignore main
        else
            git switch --no-overwrite-ignore -c main --track origin/main
        fi
    fi
    if [[ "$(git rev-parse HEAD)" != "$target" ]]; then
        git merge --ff-only --no-autostash --no-overwrite-ignore "$target"
    fi
    [[ "$(git rev-parse HEAD)" == "$target" ]] || stop_update "The checked-out commit changed. Stopping before installation."
    require_clean_checkout
    printf 'REI source updated from %.12s to %.12s.\n' "$previous" "$target"
    if [[ "${1:-}" == --start ]]; then
        # The standard launcher creates and refreshes this checkout's venv.
        exec /bin/bash scripts/start_rei_mac.sh
    fi
    if [[ ! -x .venv/bin/python ]]; then
        python3 -m venv .venv
    fi
    .venv/bin/python -m pip install --disable-pip-version-check -e .
    .venv/bin/python -I -c 'import rei0.activity_subgroups; from importlib.metadata import version; print("Installed REI", version("rei0-epistemic-graph"))'
    echo "Restart REI to use the update. Open Start-REI-with-Updates.command to check for updates at each launch."
}

update_rei "$@"
