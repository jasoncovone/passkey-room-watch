#!/bin/bash
# Runs inside GitHub Actions (see .github/workflows/watch.yml).
# Settings and the ntfy topic come from repository secrets. Results are NOT printed
# in detail, so the run log reveals nothing about the trip.
# Optional args: CHECKIN CHECKOUT (used only for test runs).
mkdir -p .state
OUT="$(python3 -I check_rooms.py "$@" 2>&1)"; CODE=$?
PREV="$(cat .state/code 2>/dev/null)"
LAST=$(cat .state/last_alert 2>/dev/null || echo 0)
ERRS=$(cat .state/errors 2>/dev/null || echo 0)
NOW=$(date +%s)
echo "$CODE" > .state/code
echo "result code: $CODE (0 sold out, 10 open, 11 some nights, 2 error)"

push() {  # $1 title, $2 message, $3 priority
  curl -s -m 20 -o /dev/null -w "push sent: HTTP %{http_code}\n" \
    -H "Title: $1" -H "Priority: $3" -H "Tags: hotel,cloud" -H "Click: $PK_BASE/home" \
    --data-binary "$2" "https://ntfy.sh/$NTFY_TOPIC"
}

case $CODE in
  10|11)
    echo 0 > .state/errors
    if [ "$PREV" != "$CODE" ] || [ $((NOW - LAST)) -ge 1800 ]; then
      if [ $CODE = 10 ]; then T="Hotel rooms OPEN - book now"; P=5; else T="Hotel: some nights open"; P=4; fi
      push "$T (cloud)" "$OUT  (Tap to open. Choose Attendee, then search your dates.)" $P
      echo "$NOW" > .state/last_alert
    fi ;;
  0)
    echo 0 > .state/errors
    if [ "$PREV" = 10 ] || [ "$PREV" = 11 ]; then
      push "Hotel rooms gone again (cloud)" "Availability closed. Still watching." 3
    fi ;;
  *)
    ERRS=$((ERRS + 1)); echo "$ERRS" > .state/errors
    if [ "$ERRS" -eq 6 ]; then
      push "Hotel cloud watcher is failing" "Cloud checks have failed 6 times in a row: $OUT. The Mac watcher may still work." 3
    fi ;;
esac
exit 0
