#!/bin/bash
set -e

# GCP Setup Script for NihonJung
# This script sets up all required GCP resources for deployment

PROJECT=${PROJECT:-nihonjung}
REGION=${REGION:-asia-southeast1}

echo "Setting up GCP resources for project: $PROJECT in region: $REGION"

# Set project
gcloud config set project $PROJECT

# Enable required APIs
echo "Enabling required APIs..."
gcloud services enable run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  secretmanager.googleapis.com \
  firebase.googleapis.com

# Create Artifact Registry repository
echo "Creating Artifact Registry repository..."
gcloud artifacts repositories create nihonjung \
  --repository-format=docker \
  --location=$REGION || echo "Repository may already exist"

# Create runtime service account
echo "Creating runtime service account..."
gcloud iam service-accounts create nihonjung-run \
  --display-name "NihonJung runtime" || echo "Service account may already exist"

SA=nihonjung-run@$PROJECT.iam.gserviceaccount.com

# Grant service account permissions
echo "Granting service account permissions..."
gcloud projects add-iam-policy-binding $PROJECT \
  --member="serviceAccount:$SA" \
  --role="roles/secretmanager.secretAccessor"

gcloud projects add-iam-policy-binding $PROJECT \
  --member="serviceAccount:$SA" \
  --role="roles/storage.objectAdmin"

gcloud projects add-iam-policy-binding $PROJECT \
  --member="serviceAccount:$SA" \
  --role="roles/cloudsql.client"

# Grant Cloud Build service account permissions (using nihonjung-run as Cloud Build SA)
echo "Granting Cloud Build service account permissions..."
gcloud projects add-iam-policy-binding $PROJECT \
  --member="serviceAccount:$SA" \
  --role="roles/run.admin"

gcloud projects add-iam-policy-binding $PROJECT \
  --member="serviceAccount:$SA" \
  --role="roles/iam.serviceAccountUser"

gcloud projects add-iam-policy-binding $PROJECT \
  --member="serviceAccount:$SA" \
  --role="roles/artifactregistry.writer"

# Grant Artifact Registry repository-level permissions
gcloud artifacts repositories add-iam-policy-binding nihonjung \
  --location=$REGION \
  --member="serviceAccount:$SA" \
  --role="roles/artifactregistry.writer" || echo "Repository permission may already exist"

# Create secret from .env file
echo "Creating nihonjung-env secret from backend/.env..."
if [ -f "backend/.env" ]; then
  gcloud secrets create nihonjung-env --replication-policy=automatic || echo "Secret may already exist"
  cat backend/.env | gcloud secrets versions add nihonjung-env --data-file=-
  echo "Secret created/updated successfully"
else
  echo "Error: backend/.env file not found"
  exit 1
fi

# Create frontend secret from .env.production file
echo "Creating nihonjung-pwa secret from frontend/.env.production..."
if [ -f "frontend/.env.production" ]; then
  gcloud secrets create nihonjung-pwa --replication-policy=automatic || echo "Secret may already exist"
  cat frontend/.env.production | gcloud secrets versions add nihonjung-pwa --data-file=-
  echo "Frontend secret created/updated successfully"
else
  echo "Warning: frontend/.env.production file not found (optional)"
fi

echo ""
echo "GCP setup complete!"
echo ""
echo "Next steps:"
echo "1. Initialize Firebase: npm install -g firebase-tools && firebase login && firebase init hosting"
echo "2. Deploy backend: ./scripts/deploy-backend.sh"
echo "3. Deploy frontend: ./scripts/deploy-frontend.sh"
