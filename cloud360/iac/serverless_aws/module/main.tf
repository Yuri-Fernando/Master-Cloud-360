# Cloud 360 scoring API on AWS serverless: Lambda (alias "live") behind an HTTP API.
# Everything here is free-tier sized and fully removed by `terraform destroy`:
# no VPC, NAT, load balancer, cluster or data store. Logs expire after one day.

locals {
  name = var.name_prefix
  tags = merge(var.tags, {
    Project   = "cloud360"
    ManagedBy = "terraform"
    ExpiresAt = var.expires_at
  })
}

data "aws_iam_policy_document" "assume_lambda" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "function" {
  name               = "${local.name}-fn"
  assume_role_policy = data.aws_iam_policy_document.assume_lambda.json
  tags               = local.tags
}

# Only what the function needs: write its own log stream.
data "aws_iam_policy_document" "logs" {
  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.function.arn}:*"]
  }
}

resource "aws_iam_role_policy" "logs" {
  name   = "${local.name}-logs"
  role   = aws_iam_role.function.id
  policy = data.aws_iam_policy_document.logs.json
}

resource "aws_cloudwatch_log_group" "function" {
  name              = "/aws/lambda/${local.name}-score"
  retention_in_days = var.log_retention_days
  tags              = local.tags
}

resource "aws_lambda_function" "score" {
  function_name    = "${local.name}-score"
  role             = aws_iam_role.function.arn
  runtime          = "python3.11"
  handler          = "adapters.lambda_handler"
  filename         = var.package_path
  source_code_hash = filebase64sha256(var.package_path)
  memory_size      = 128
  timeout          = var.timeout_seconds
  publish          = true
  architectures    = [var.architecture]
  tags             = local.tags

  depends_on = [aws_cloudwatch_log_group.function, aws_iam_role_policy.logs]
}

resource "aws_lambda_alias" "live" {
  name             = "live"
  function_name    = aws_lambda_function.score.function_name
  function_version = aws_lambda_function.score.version
}

resource "aws_apigatewayv2_api" "http" {
  name          = "${local.name}-api"
  protocol_type = "HTTP"
  tags          = local.tags
}

resource "aws_apigatewayv2_integration" "score" {
  api_id                 = aws_apigatewayv2_api.http.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_alias.live.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "predict" {
  api_id    = aws_apigatewayv2_api.http.id
  route_key = "POST /v1/predict"
  target    = "integrations/${aws_apigatewayv2_integration.score.id}"
}

# Throttling caps what a leaked URL can cost while the stack is up.
resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.http.id
  name        = "$default"
  auto_deploy = true
  tags        = local.tags

  default_route_settings {
    throttling_burst_limit = var.throttle_burst
    throttling_rate_limit  = var.throttle_rate
  }
}

resource "aws_lambda_permission" "api" {
  statement_id  = "AllowHttpApi"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.score.function_name
  qualifier     = aws_lambda_alias.live.name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.http.execution_arn}/*/*/v1/predict"
}
