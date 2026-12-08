"""Azure Functions (Python v2 programming model) entry point of the scoring API.

The deploy package is flat: function_app.py, host.json, requirements.txt, adapters.py and scoring_core.py.
Auth level FUNCTION: the host refuses calls without a function key before this code runs.
GET is routed on purpose so the scoring core answers 405 instead of the host answering 404.
"""

import azure.functions as func

import adapters

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)


@app.route(route="v1/predict", methods=["POST", "GET"])
def predict(req: func.HttpRequest) -> func.HttpResponse:
    result = adapters.azure_main(req)
    return func.HttpResponse(body=result.get_body(), status_code=result.status_code, headers=result.headers)
