#!/usr/bin/env bash
set -euo pipefail

readonly ISSUE_TITLE="Nightly checks are failing"
declare -rx ISSUE_MARKER="<!-- nightly-report -->"

existing_issue=""

main() {
  local repository_root
  repository_root=$(git rev-parse --show-toplevel)
  cd "$repository_root"

  # shellcheck source=scripts/log.sh
  source ./scripts/log.sh

  find_existing_issue

  if [[ "${NEEDS_ATTENTION:?}" == true ]]; then
    publish_issue
    return
  fi

  resolve_issue
}

find_existing_issue() {
  log::step "Find Existing Nightly Issue"

  existing_issue=$(gh api --paginate \
    "repos/${GH_REPO:?}/issues?state=open&creator=github-actions%5Bbot%5D&per_page=100" \
    --jq '.[] | select(.pull_request == null) | select((.body // "") | startswith(env.ISSUE_MARKER)) | .number' |
    sort -n | sed -n 1p)

  printf 'Open nightly issue: %s\n' "${existing_issue:-none}"
  log::step_end
}

publish_issue() {
  log::step "Publish Nightly Issue"

  if [[ -z "$existing_issue" ]]; then
    gh issue create --title "$ISSUE_TITLE" --label tests --body-file "${REPORT_FILE:?}"
    log::step_end
    return
  fi

  local previous_body
  previous_body=$(gh issue view "$existing_issue" --json body --jq .body)
  gh issue edit "$existing_issue" --body-file "${REPORT_FILE:?}"

  if [[ "$previous_body" != *"fingerprint:${FINGERPRINT:?}"* ]]; then
    gh issue comment "$existing_issue" \
      --body "The set of failures changed in [this run](${RUN_URL:?}). The issue text shows the current one."
  fi

  log::step_end
}

resolve_issue() {
  log::step "Resolve Nightly Issue"

  if [[ -n "$existing_issue" ]]; then
    gh issue edit "$existing_issue" --body-file "${REPORT_FILE:?}"
    gh issue close "$existing_issue" \
      --reason completed \
      --comment "Everything passed in [this run](${RUN_URL:?})."
  fi

  log::step_end
}

main "$@"
