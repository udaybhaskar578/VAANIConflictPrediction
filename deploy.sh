#!/usr/bin/env bash
# deploy.sh — build, push, and deploy vaani-conflict-agent to AWS Lambda
# Run from the project root: ./deploy.sh
set -euo pipefail

ACCOUNT_ID="672003403129"
REGION="us-east-1"
REPO_NAME="vaani-conflict-agent"
FUNCTION_NAME="vaani-conflict-agent"
DYNAMO_TABLE="vaani-profiles"
ROLE_NAME="vaani-lambda-role"
IMAGE_TAG="latest"

ECR_URI="${ACCOUNT_ID}.dkr.ecr.${REGION}.amazonaws.com/${REPO_NAME}"

# ------------------------------------------------------------------
# 1. ECR repository
# ------------------------------------------------------------------
echo ">>> Ensuring ECR repository exists..."
aws ecr describe-repositories --repository-names "$REPO_NAME" --region "$REGION" > /dev/null 2>&1 || \
  aws ecr create-repository --repository-name "$REPO_NAME" --region "$REGION" > /dev/null
echo "    ECR: ${ECR_URI}"

# ------------------------------------------------------------------
# 2. DynamoDB table for profiles
# ------------------------------------------------------------------
echo ">>> Ensuring DynamoDB table exists..."
aws dynamodb describe-table --table-name "$DYNAMO_TABLE" --region "$REGION" > /dev/null 2>&1 || \
  aws dynamodb create-table \
    --table-name "$DYNAMO_TABLE" \
    --attribute-definitions AttributeName=profile_name,AttributeType=S \
    --key-schema AttributeName=profile_name,KeyType=HASH \
    --billing-mode PAY_PER_REQUEST \
    --region "$REGION" > /dev/null
echo "    DynamoDB table: ${DYNAMO_TABLE}"

# ------------------------------------------------------------------
# 3. IAM role with Lambda + DynamoDB permissions
# ------------------------------------------------------------------
echo ">>> Ensuring IAM role exists..."
if ! aws iam get-role --role-name "$ROLE_NAME" > /dev/null 2>&1; then
  aws iam create-role \
    --role-name "$ROLE_NAME" \
    --assume-role-policy-document '{
      "Version":"2012-10-17",
      "Statement":[{
        "Effect":"Allow",
        "Principal":{"Service":"lambda.amazonaws.com"},
        "Action":"sts:AssumeRole"
      }]
    }' > /dev/null

  aws iam attach-role-policy \
    --role-name "$ROLE_NAME" \
    --policy-arn "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"

  aws iam put-role-policy \
    --role-name "$ROLE_NAME" \
    --policy-name "vaani-dynamodb" \
    --policy-document "{
      \"Version\":\"2012-10-17\",
      \"Statement\":[{
        \"Effect\":\"Allow\",
        \"Action\":[
          \"dynamodb:GetItem\",
          \"dynamodb:PutItem\",
          \"dynamodb:DeleteItem\",
          \"dynamodb:Scan\"
        ],
        \"Resource\":\"arn:aws:dynamodb:${REGION}:${ACCOUNT_ID}:table/${DYNAMO_TABLE}\"
      }]
    }"

  echo "    Waiting for role to propagate..."
  sleep 10
fi
ROLE_ARN="arn:aws:iam::${ACCOUNT_ID}:role/${ROLE_NAME}"
echo "    Role: ${ROLE_ARN}"

# ------------------------------------------------------------------
# 4. Docker build (cross-compile for linux/amd64 from M2 Mac)
# ------------------------------------------------------------------
echo ">>> Building Docker image for linux/amd64..."
docker buildx build \
  --platform linux/amd64 \
  --provenance=false \
  -t "${ECR_URI}:${IMAGE_TAG}" \
  --load \
  .
echo "    Build complete."

# ------------------------------------------------------------------
# 5. Push to ECR
# ------------------------------------------------------------------
echo ">>> Pushing image to ECR..."
aws ecr get-login-password --region "$REGION" | \
  docker login --username AWS --password-stdin "${ACCOUNT_ID}.dkr.ecr.${REGION}.amazonaws.com"
docker push "${ECR_URI}:${IMAGE_TAG}"
echo "    Push complete."

# ------------------------------------------------------------------
# 6. Create or update Lambda function
# ------------------------------------------------------------------
echo ">>> Deploying Lambda function..."
if aws lambda get-function --function-name "$FUNCTION_NAME" --region "$REGION" > /dev/null 2>&1; then
  # Update existing function
  aws lambda update-function-code \
    --function-name "$FUNCTION_NAME" \
    --image-uri "${ECR_URI}:${IMAGE_TAG}" \
    --region "$REGION" > /dev/null
  aws lambda wait function-updated \
    --function-name "$FUNCTION_NAME" \
    --region "$REGION"
  aws lambda update-function-configuration \
    --function-name "$FUNCTION_NAME" \
    --timeout 60 \
    --memory-size 512 \
    --environment "Variables={PROFILES_TABLE=${DYNAMO_TABLE}}" \
    --region "$REGION" > /dev/null
else
  # Create new function
  aws lambda create-function \
    --function-name "$FUNCTION_NAME" \
    --package-type Image \
    --code "ImageUri=${ECR_URI}:${IMAGE_TAG}" \
    --role "$ROLE_ARN" \
    --timeout 60 \
    --memory-size 512 \
    --environment "Variables={PROFILES_TABLE=${DYNAMO_TABLE}}" \
    --region "$REGION" > /dev/null
  aws lambda wait function-active \
    --function-name "$FUNCTION_NAME" \
    --region "$REGION"
fi
echo "    Lambda deployed."

# ------------------------------------------------------------------
# 7. API Gateway HTTP API
#    Lambda Function URLs are blocked by AWS Lambda Block Public Access
#    (enabled by default on accounts created after Oct 2024). API Gateway
#    is not affected and is the correct pattern for production.
# ------------------------------------------------------------------
echo ">>> Configuring API Gateway HTTP API..."

API_ID=$(aws apigatewayv2 get-apis \
  --region "$REGION" \
  --query "Items[?Name=='${FUNCTION_NAME}'].ApiId" \
  --output text 2>/dev/null || echo "")

if [ -z "$API_ID" ]; then
  API_ID=$(aws apigatewayv2 create-api \
    --name "$FUNCTION_NAME" \
    --protocol-type HTTP \
    --region "$REGION" \
    --query 'ApiId' \
    --output text)
  echo "    Created API Gateway: ${API_ID}"

  INTEGRATION_ID=$(aws apigatewayv2 create-integration \
    --api-id "$API_ID" \
    --integration-type AWS_PROXY \
    --integration-uri "arn:aws:lambda:${REGION}:${ACCOUNT_ID}:function:${FUNCTION_NAME}" \
    --payload-format-version 2.0 \
    --region "$REGION" \
    --query 'IntegrationId' \
    --output text)

  aws apigatewayv2 create-route \
    --api-id "$API_ID" \
    --route-key 'ANY /{proxy+}' \
    --target "integrations/${INTEGRATION_ID}" \
    --region "$REGION" > /dev/null

  aws apigatewayv2 create-stage \
    --api-id "$API_ID" \
    --stage-name '$default' \
    --auto-deploy \
    --region "$REGION" > /dev/null

  # Allow API Gateway to invoke the Lambda
  aws lambda add-permission \
    --function-name "$FUNCTION_NAME" \
    --statement-id apigateway-invoke \
    --action lambda:InvokeFunction \
    --principal apigateway.amazonaws.com \
    --source-arn "arn:aws:execute-api:${REGION}:${ACCOUNT_ID}:${API_ID}/*" \
    --region "$REGION" > /dev/null
else
  echo "    API Gateway already exists: ${API_ID}"
fi

API_URL=$(aws apigatewayv2 get-api \
  --api-id "$API_ID" \
  --region "$REGION" \
  --query 'ApiEndpoint' \
  --output text)

echo ""
echo "================================================================"
echo "  Deployment complete!"
echo "  MCP endpoint: ${API_URL}/mcp"
echo "================================================================"
echo ""
echo "Add this to your Claude Desktop / MCP client config:"
echo '  {'
echo '    "mcpServers": {'
echo "      \"vaani\": {"
echo '        "type": "http",'
echo "        \"url\": \"${API_URL}/mcp\""
echo '      }'
echo '    }'
echo '  }'
