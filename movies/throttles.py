from rest_framework.throttling import UserRateThrottle


class SearchRateThrottle(UserRateThrottle):
    """
    Limits the search and recommendation endpoints, which run
    model inference or scan the catalogue on every request.

    Counts per user when logged in, per IP address otherwise.
    The rate is set by SEARCH_RATE_LIMIT (default 30/minute).
    """

    scope = "search"
