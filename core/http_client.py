"""A small, reusable HTTP client built on the requests library.

It only retrieves a URL and reports what happened. It does not parse,
save or follow links found inside the page.
"""

from datetime import datetime, timezone

import requests

# Seconds to wait: (to connect, for the server to send data).
# Without a timeout, a request can hang forever.
DEFAULT_TIMEOUT = (10, 30)

# Identifies our program to the websites we visit.
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "text/html,application/xhtml+xml",
}


def fetch_url(url, timeout=DEFAULT_TIMEOUT):
    """Send a GET request and return the outcome as a dictionary.

    Request errors are not raised. Check result["success"] and, if it is
    False, read result["error"].
    """
    # Start with every key present, so callers always get the same shape.
    result = {
        "requested_url": url,
        "final_url": None,
        "status_code": None,
        "content_type": None,
        "text": None,
        "retrieved_at": None,  # UTC time when the attempt finished
        "success": False,
        "error": None,
    }

    try:
        # Redirects are followed automatically for GET requests.
        response = requests.get(url, headers=DEFAULT_HEADERS, timeout=timeout)

        # Record the response details before checking the status,
        # so they are kept even for errors such as 404 or 500.
        result["final_url"] = response.url
        result["status_code"] = response.status_code
        result["content_type"] = response.headers.get("Content-Type")

        # If the server does not name a character set, requests may guess
        # poorly and garble Nepali text. Detect it from the content instead.
        if "charset" not in (result["content_type"] or "").lower():
            response.encoding = response.apparent_encoding

        result["text"] = response.text

        # Raises HTTPError for 4xx and 5xx status codes.
        response.raise_for_status()
        result["success"] = True

    # Order matters: Timeout comes first because a connection timeout
    # is also a kind of ConnectionError.
    except requests.exceptions.Timeout as error:
        result["error"] = f"Timeout error: {error}"
    except requests.exceptions.ConnectionError as error:
        result["error"] = f"Connection error: {error}"
    except requests.exceptions.HTTPError as error:
        result["error"] = f"HTTP error: {error}"
    except requests.exceptions.RequestException as error:
        # Anything else from requests, such as an invalid URL.
        result["error"] = f"Request error: {error}"

    result["retrieved_at"] = datetime.now(timezone.utc).isoformat()
    return result