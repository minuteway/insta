"""Distinct, user-facing failures. Keep the message strings exact."""


class ProviderError(Exception):
    code = "upstream"
    status = 502
    message = "Unable to retrieve profile."

    def __init__(self, message: str | None = None):
        super().__init__(message or self.message)
        if message:
            self.message = message


class NotFound(ProviderError):
    code, status, message = "not_found", 404, "Account not found."


class Unavailable(ProviderError):
    code, status, message = "unavailable", 403, "Profile data unavailable."


class Unsupported(ProviderError):
    code, status, message = "unsupported", 422, "Account type not supported by this source."


class LoginScopeLimited(ProviderError):
    code, status = "login_scope", 403
    message = (
        "Instagram Login access is limited to the connected account. "
        "Other usernames cannot be read with this setup."
    )


class AccountNotAssigned(ProviderError):
    code, status = "not_assigned", 403
    message = (
        "This app can only access Instagram accounts shared with it. "
        "Share the account with the app in Meta Business settings."
    )


class AuthRequired(ProviderError):
    code, status = "auth", 502
    message = "Instagram authentication required. Check the server access token."


class RateLimited(ProviderError):
    code, status = "rate_limit", 429
    message = "Instagram API rate limit reached. Try again shortly."


class UpstreamError(ProviderError):
    code, status, message = "upstream", 502, "Unable to retrieve profile."


class NotConfigured(ProviderError):
    code, status, message = "not_configured", 503, "Instagram API not configured."


class NameSearchUnsupported(ProviderError):
    code, status = "name_search_unsupported", 400
    message = "Search by username only. Profile-name search is not supported by this source."


class OAuthFailed(ProviderError):
    code, status = "oauth_failed", 400
    message = "Instagram authorization failed. Start the connection again."


class SetupLocked(ProviderError):
    code, status = "setup_locked", 403
    message = "Instagram connection setup is locked. Provide the setup key."


def map_graph_error(status_code: int, body: object) -> ProviderError:
    """Translate a Graph API error response into a specific ProviderError."""
    if status_code >= 500:
        return UpstreamError()
    err = body.get("error") if isinstance(body, dict) else None
    if not isinstance(err, dict):
        if status_code == 429:
            return RateLimited()
        if status_code in (401, 403):
            return AuthRequired()
        if status_code == 404:
            return NotFound()
        return UpstreamError()
    code = err.get("code")
    sub = err.get("error_subcode")
    text = str(err.get("message", "")).lower()
    if code == 190 or err.get("type") == "OAuthException" and code in (102, 463, 467):
        return AuthRequired()
    if code in (4, 17, 32, 613) or status_code == 429:
        return RateLimited()
    if sub == 2207013 or "cannot be found" in text or "does not exist" in text:
        return NotFound()
    if "not found" in text or "invalid user id" in text:
        return NotFound()
    if "business" in text or "creator" in text or "personal" in text:
        return Unsupported()
    if code in (10, 200, 299) or "permission" in text:
        return AuthRequired()
    if code == 100:
        return Unavailable()
    return UpstreamError()
