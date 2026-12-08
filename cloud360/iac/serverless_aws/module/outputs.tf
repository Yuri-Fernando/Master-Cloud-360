output "endpoint" {
  value = "${aws_apigatewayv2_api.http.api_endpoint}/v1/predict"
}

output "function_name" {
  value = aws_lambda_function.score.function_name
}

output "live_version" {
  value = aws_lambda_alias.live.function_version
}

output "api_id" {
  value = aws_apigatewayv2_api.http.id
}
