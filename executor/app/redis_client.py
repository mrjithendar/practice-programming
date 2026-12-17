"""
The one Redis client the API and the dispatcher use, with timeouts set on purpose.

redis-py 8 gives a client made with Redis.from_url a 5 second socket timeout and no retries. The shared Valkey
(Sentinel + HAProxy, behind Istio sidecars) sometimes answers later than that, and the dispatcher treated the
resulting TimeoutError as fatal (KAN-188 defect D1). Here:

- SOCKET_TIMEOUT is well above the dispatcher's 2 second BLMOVE block, so a slow reply is waited for, not dropped;
- a broken connection is retried a few times with backoff (ConnectionError only: a TimeoutError can mean the server
  ran the command, and repeating LPUSH or INCR would queue a job twice or count a run twice);
- idle pooled connections are checked before use and kept alive, so a connection that a proxy dropped quietly is
  replaced instead of failing the next command.
"""

from __future__ import annotations

from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import ExponentialWithJitterBackoff
from redis.exceptions import ConnectionError as RedisConnectionError

SOCKET_TIMEOUT = 15.0
CONNECT_TIMEOUT = 5.0
HEALTH_CHECK_INTERVAL = 30
CONNECTION_RETRIES = 3


def connect(url: str) -> Redis:
    return Redis.from_url(
        url,
        socket_timeout=SOCKET_TIMEOUT,
        socket_connect_timeout=CONNECT_TIMEOUT,
        socket_keepalive=True,
        health_check_interval=HEALTH_CHECK_INTERVAL,
        retry=Retry(ExponentialWithJitterBackoff(base=0.1, cap=2.0), CONNECTION_RETRIES, supported_errors=(RedisConnectionError,)),
    )
