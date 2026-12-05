#!/bin/bash
set -e

PROJECT=${PROJECT:-nihonjung}
REGION=${REGION:-asia-southeast1}

echo "Deploying frontend to Firebase Hosting..."

# Check if frontend/.env.production has been updated with Cloud Run URL
if grep -q "REPLACE_WITH_CLOUD_RUN_URL" frontend/.env.production; then
  echo "Error: Please update frontend/.env.production with the actual Cloud Run URL"
  echo "Replace 'REPLACE_WITH_CLOUD_RUN_URL' with your Cloud Run URL (e.g., nihonjung-api-xxxxx.a.run.app)"
  exit 1
fi

# Update the secret with the latest .env.production
# echo "Updating nihonjung-pwa secret..."
# gcloud secrets versions add nihonjung-pwa --data-file=frontend/.env.production

# Deploy frontend to Firebase Hosting.
# Pin the build to $PROJECT (nihonjung) — the secret nihonjung-pwa and Firebase
# Hosting live there. Without --project, the build runs in whatever gcloud project
# is active (which may have drifted), where the secret doesn't exist and load-secrets
# fails with PERMISSION_DENIED.
gcloud builds submit --project "$PROJECT" --config frontend/cloudbuild.yaml frontend/

echo ""
echo "Frontend deployed successfully!"
echo ""
echo "Get Firebase URL:"
echo "  firebase hosting:sites:describe nihonjung"
echo ""
echo "Or open directly:"
echo "  open https://nihonjung.web.app"
