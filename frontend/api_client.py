"""HTTP transport for the Streamlit frontend."""
import os

import httpx


class APIError(RuntimeError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def request(method: str, path: str, **kwargs):
    base = os.getenv('RESEARCH_API_URL', 'http://127.0.0.8:8080').rstrip('/')
    timeout = float(os.getenv('RESEARCH_API_TIMEOUT', '900'))
    try:
        response = httpx.request(method, base + '/v1' + path,
                                 timeout=httpx.Timeout(timeout, connect=5), **kwargs)
    except httpx.TimeoutException as exc:
        raise APIError('The API request timed out. Refresh the chat to check its status before retrying.') from exc
    except httpx.RequestError as exc:
        raise APIError('Could not reach the research API. Check that FastAPI is running and the URL is correct.') from exc
    if response.is_error:
        try:
            detail = response.json().get('detail')
        except (ValueError, AttributeError):
            detail = None
        if isinstance(detail, list):
            detail = '; '.join(item.get('msg', 'Invalid input') for item in detail)
        raise APIError(detail or f'API request failed (HTTP {response.status_code}).', response.status_code)
    if response.status_code != 204:
        try:
            return response.json()
        except ValueError as exc:
            raise APIError('The research API returned an invalid response.') from exc
