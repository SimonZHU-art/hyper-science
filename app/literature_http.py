"""Bounded retries and request receipts for fixed public literature endpoints."""
from contextlib import contextmanager
from email.utils import parsedate_to_datetime
from threading import Lock
import time

import httpx


SHORT_WAIT_SECONDS = 3


def retry_after_seconds(header):
    if not header:
        return 1
    try:
        return max(0, int(header))
    except ValueError:
        try:
            return max(0, parsedate_to_datetime(header).timestamp() - time.time())
        except (ValueError, OverflowError, TypeError, OSError):
            return 1


class ProviderRateLimited(Exception):
    def __init__(self, header, until):
        self.header = header
        self.until = until
        super().__init__('公开文献服务限流，请稍后再试')


class InvalidProviderReply(Exception):
    """The fixed provider returned a body outside its documented contract."""


def json_object(response):
    response.read()
    try:
        body = response.json()
    except ValueError as exc:
        raise InvalidProviderReply('公开文献服务未返回可读记录') from exc
    if not isinstance(body, dict):
        raise InvalidProviderReply('公开文献服务未返回可读记录')
    return body


class LiteratureBackoff:
    """Share provider cooldowns across requests in this local service process."""
    def __init__(self):
        self._lock = Lock()
        self._limits = {}

    def remember(self, provider, limit):
        with self._lock:
            previous = self._limits.get(provider)
            if previous is None or previous.until < limit.until:
                self._limits[provider] = limit

    def active(self, provider):
        with self._lock:
            limit = self._limits.get(provider)
            if limit and limit.until <= time.time():
                self._limits.pop(provider, None)
                return None
            return limit


class LiteratureRequest:
    """One user action, including short retries and any deferred request."""
    def __init__(self, backoff=None):
        self.backoff = backoff or LiteratureBackoff()
        self.attempts = []

    @contextmanager
    def get(self, client, provider, operation, url, *, retry_short=True, **options):
        for index in range(2):
            if limit := self.backoff.active(provider):
                self.attempts.append({'provider':provider,'operation':operation,'status':'deferred',
                    'retry_at':limit.until,'will_retry':False})
                raise ProviderRateLimited(limit.header, limit.until)
            started = time.monotonic()
            receipt = {'provider':provider,'operation':operation}
            try:
                with client.stream('GET', url, **options) as response:
                    receipt['http_status'] = response.status_code
                    if response.status_code == 429:
                        header = response.headers.get('Retry-After')
                        # Retain the actual delay even if the header is unusually long.
                        delay = retry_after_seconds(header)
                        until = time.time() + min(delay, 2**53)
                        limit = ProviderRateLimited(header[:120] if header else None, until)
                        self.backoff.remember(provider, limit)
                        receipt.update(status='rate_limited',retry_at=until,retry_after_seconds=round(min(delay,2**53),2),
                                       will_retry=retry_short and index==0 and delay<=SHORT_WAIT_SECONDS)
                    else:
                        receipt['status'] = 'completed' if response.is_success else 'http_error'
                        yield response
                        return
            except httpx.RequestError:
                receipt['status'] = 'unavailable'
                raise
            except InvalidProviderReply:
                receipt['status'] = 'invalid_response'
                raise
            finally:
                receipt['duration_ms'] = round((time.monotonic() - started) * 1000)
                self.attempts.append(receipt)
            if not receipt['will_retry']:
                raise limit
            time.sleep(delay)


def provider_failure(exc):
    if isinstance(exc, ProviderRateLimited):
        return 'rate_limited',{'http_status':429,'retry_after':exc.header,'retry_at':exc.until}
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        state = 'access_restricted' if status in (401,403) else 'provider_unavailable'
        return state,{'http_status':status}
    return 'provider_unavailable',{}
