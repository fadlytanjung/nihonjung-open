#!/usr/bin/env bash
# Create the realtime-notifications Pub/Sub topic for cross-instance fan-out (backend doc 35 §2).
#
# Why a topic but no fixed subscription: every Cloud Run instance creates its OWN short-lived,
# auto-expiring pull subscription at startup (app/providers/pubsub.py:GcpPubSub) so a notification
# fans out to ALL instances — hence all of a user's devices — rather than being load-balanced to
# one consumer. So this script only provisions the topic (+ a dead-letter topic for safety).
#
# Idempotent: re-running is safe. Requires `gcloud` authed as the project owner.
#
# Usage:  PROJECT=nihonjung REGION=asia-southeast1 scripts/setup_pubsub.sh
set -euo pipefail

PROJECT="${PROJECT:-nihonjung}"
REGION="${REGION:-asia-southeast1}"
TOPIC="${PUBSUB_NOTIFICATIONS_TOPIC:-nihonjung-user-notifications}"
DLQ="${TOPIC}-dlq"
RUN_SERVICE="${RUN_SERVICE:-nihonjung-api}"
# The service account Cloud Run runs as — it needs create/publish/consume on the topic
# (per-instance subscriptions). Auto-discovered from the deployed service; override with RUNTIME_SA.
RUNTIME_SA="${RUNTIME_SA:-$(gcloud run services describe "$RUN_SERVICE" --region="$REGION" \
  --project="$PROJECT" --format='value(spec.template.spec.serviceAccountName)' 2>/dev/null)}"
RUNTIME_SA="${RUNTIME_SA:-nihonjung-run@${PROJECT}.iam.gserviceaccount.com}"

echo "==> Project=${PROJECT}  Region=${REGION}  Topic=${TOPIC}"

create_topic() {
  local name="$1"
  if gcloud pubsub topics describe "$name" --project="$PROJECT" >/dev/null 2>&1; then
    echo "    topic '$name' already exists"
  else
    gcloud pubsub topics create "$name" \
      --project="$PROJECT" \
      --message-storage-policy-allowed-regions="$REGION"
    echo "    created topic '$name'"
  fi
}

create_topic "$TOPIC"
create_topic "$DLQ"

# Grant the runtime SA the rights to publish events and create/own per-instance subscriptions.
# Best-effort: skipped if the SA doesn't exist yet (local dev validates with your gcloud ADC, which
# already has rights — the SA only matters once the api runs on Cloud Run).
if gcloud iam service-accounts describe "$RUNTIME_SA" --project="$PROJECT" >/dev/null 2>&1; then
  # editor = create/delete subscriptions + publish + consume (the per-instance fan-out needs all).
  echo "==> Granting roles/pubsub.editor to ${RUNTIME_SA}"
  gcloud projects add-iam-policy-binding "$PROJECT" \
    --member="serviceAccount:${RUNTIME_SA}" \
    --role="roles/pubsub.editor" \
    --condition=None >/dev/null
  echo "    bound roles/pubsub.editor"
else
  echo "==> Runtime SA ${RUNTIME_SA} not found — skipping IAM (local ADC has rights; rerun after the SA exists for Cloud Run)"
fi

cat <<EOF

Done. To enable the GCP transport, set in the Cloud Run env (.env / secret nihonjung-env):

    PUBSUB_ENABLED=true
    PUBSUB_NOTIFICATIONS_TOPIC=${TOPIC}

Local dev + the e2e harness need NONE of this — they use the in-process transport by default.
EOF
