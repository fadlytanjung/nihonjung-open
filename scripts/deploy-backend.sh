#!/bin/bash
set -e

PROJECT=${PROJECT:-nihonjung}
REGION=${REGION:-asia-southeast1}

echo "Deploying backend to Cloud Run..."

# Deploy backend to Cloud Run. --project is explicit: the active gcloud config may point at
# another project, and builds/deploys must never land there.
gcloud builds submit --project=$PROJECT --config cloudbuild.yaml .

# Get the Cloud Run service URL
API_URL=$(gcloud run services describe nihonjung-api \
  --project=$PROJECT \
  --region=$REGION \
  --format='value(status.url)')

echo ""
echo "Backend deployed successfully!"
echo "API URL: $API_URL"

# Test health endpoint
echo ""
echo "Testing health endpoint..."
curl -f $API_URL/api/v1/health || echo "Health check failed"

echo ""
echo "Next steps:"
echo "1. Update frontend/cloudbuild.yaml with the API URL above"
echo "2. Run: ./scripts/deploy-frontend.sh"
