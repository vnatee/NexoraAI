from __future__ import annotations


def classify_run_error(error: BaseException) -> str:
    """Return a stable, non-sensitive operations category for a Run failure."""

    error_type = type(error).__name__.casefold()
    module = type(error).__module__.casefold()
    if "cancel" in error_type:
        return "cancelled"
    if any(value in error_type for value in ("guardrail", "accesscontrol", "permission", "authentication")):
        return "policy"
    if "ratelimit" in error_type or "quota" in error_type:
        return "provider_rate_limit"
    if any(value in error_type for value in ("apiconnection", "timeout", "connecterror")):
        return "provider_connection"
    if any(value in error_type for value in ("badrequest", "contextlength", "unprocessable")):
        return "provider_request"
    if any(value in error_type for value in ("internalserver", "serviceunavailable", "apierror")):
        return "provider_service"
    if module.startswith(("openai", "httpx", "aiohttp")):
        return "provider_service"
    if any(value in error_type for value in ("knowledge", "retrieval", "search", "embedding")):
        return "knowledge"
    if any(value in error_type for value in ("tool", "integration", "mcp")):
        return "integration"
    if "attachment" in error_type or "audio" in error_type:
        return "attachment"
    return "application"


def run_error_details(error: BaseException) -> dict[str, str]:
    return {
        "error_type": type(error).__name__,
        "error_category": classify_run_error(error),
    }
