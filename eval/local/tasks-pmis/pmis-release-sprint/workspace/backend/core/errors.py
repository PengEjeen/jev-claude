from ninja.errors import AuthenticationError, HttpError, ValidationError


def register_handlers(api):
    """Every error leaves the API as {"detail": str}."""

    @api.exception_handler(ValidationError)
    def on_validation(request, exc):
        return api.create_response(request, {"detail": "Invalid request"}, status=400)

    @api.exception_handler(HttpError)
    def on_http_error(request, exc):
        return api.create_response(request, {"detail": str(exc)}, status=exc.status_code)

    @api.exception_handler(AuthenticationError)
    def on_auth(request, exc):
        return api.create_response(request, {"detail": "Not authenticated"}, status=401)
