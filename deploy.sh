#!/usr/bin/env bash
# Deploys (or updates) the echo-lyrics Lambda and prints the page URL.
#   AMAZON_REFRESH_TOKEN=... ./deploy.sh         first deploy (token required)
#   ./deploy.sh                                  later: code-only update, settings kept
# Optional env: AWS_PROFILE, AWS_REGION (default us-east-1), AMAZON_DOMAIN (default amazon.com), ECHO_NAME
set -euo pipefail
cd "$(dirname "$0")"

FN=echo-lyrics
ROLE=echo-lyrics-role
export AWS_REGION="${AWS_REGION:-us-east-1}"
export AWS_PAGER=""

# Lambda env as JSON (device names like "Sam's Echo Show" break the shorthand syntax)
env_json() {
  ACCESS_KEY="$1" python3 -c 'import json,os;print(json.dumps({"Variables":{k:os.environ.get(k,d) for k,d in [("AMAZON_REFRESH_TOKEN",""),("AMAZON_DOMAIN","amazon.com"),("ACCESS_KEY",""),("ECHO_NAME","")]}}))'
}

zip -qj /tmp/echo-lyrics.zip app.py index.html

if ! aws iam get-role --role-name "$ROLE" >/dev/null 2>&1; then
  aws iam create-role --role-name "$ROLE" --assume-role-policy-document \
    '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null
  aws iam attach-role-policy --role-name "$ROLE" \
    --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
  sleep 10  # new roles take a moment before Lambda can use them
fi
ROLE_ARN=$(aws iam get-role --role-name "$ROLE" --query Role.Arn --output text)

if aws lambda get-function --function-name "$FN" >/dev/null 2>&1; then
  aws lambda update-function-code --function-name "$FN" --zip-file fileb:///tmp/echo-lyrics.zip >/dev/null
  if [ -n "${AMAZON_REFRESH_TOKEN:-}" ]; then  # new token given: replace settings, keep the access key
    aws lambda wait function-updated --function-name "$FN"
    KEY=$(aws lambda get-function-configuration --function-name "$FN" --query Environment.Variables.ACCESS_KEY --output text)
    aws lambda update-function-configuration --function-name "$FN" --environment "$(env_json "$KEY")" >/dev/null
  fi
else
  : "${AMAZON_REFRESH_TOKEN:?first deploy needs AMAZON_REFRESH_TOKEN (see README)}"
  KEY=$(openssl rand -hex 16)
  aws lambda create-function --function-name "$FN" --runtime python3.13 --architectures arm64 \
    --handler app.handler --role "$ROLE_ARN" --timeout 15 --memory-size 128 \
    --zip-file fileb:///tmp/echo-lyrics.zip \
    --environment "$(env_json "$KEY")" >/dev/null
  aws lambda wait function-active-v2 --function-name "$FN"
  # Public URL; /now is protected by ACCESS_KEY inside the function.
  aws lambda create-function-url-config --function-name "$FN" --auth-type NONE >/dev/null
  aws lambda add-permission --function-name "$FN" --statement-id public-url \
    --action lambda:InvokeFunctionUrl --principal '*' --function-url-auth-type NONE >/dev/null
fi
# Since late 2025 public URLs also need InvokeFunction; scoped to URL calls only (AWS CLI >= 2.31).
if ! aws lambda get-policy --function-name "$FN" --query Policy --output text | grep -q public-url-invoke; then
  aws lambda add-permission --function-name "$FN" --statement-id public-url-invoke \
    --action lambda:InvokeFunction --principal '*' --invoked-via-function-url >/dev/null
fi

# Cost cap: one copy at a time. Worst case (someone hammering the public URL) stays ~$1/month.
aws lambda put-function-concurrency --function-name "$FN" --reserved-concurrent-executions 1 >/dev/null

# Logs: one line per poll adds up; keep a week, not forever.
aws logs create-log-group --log-group-name "/aws/lambda/$FN" >/dev/null 2>&1 || true
aws logs put-retention-policy --log-group-name "/aws/lambda/$FN" --retention-in-days 7

URL=$(aws lambda get-function-url-config --function-name "$FN" --query FunctionUrl --output text)
KEY=$(aws lambda get-function-configuration --function-name "$FN" --query Environment.Variables.ACCESS_KEY --output text)
echo "Open on the Echo Show: ${URL}?k=${KEY}"
