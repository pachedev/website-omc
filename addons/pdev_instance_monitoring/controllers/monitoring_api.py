# -*- coding: utf-8 -*-
import hmac
import ipaddress
import json
import logging
import time

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)

# Requests per IP inside the current minute: {ip: [window_start, count]}.
# Per worker process, like everything else kept in memory here. It exists to
# make hammering expensive, not to enforce an exact quota.
_RATE_BUCKET = {}
_RATE_WINDOW = 60

# A bucket entry costs almost nothing, but a caller rotating source addresses
# would grow it without bound. Expired windows are dropped once it gets big.
_RATE_BUCKET_MAX = 1024


def _rate_limited(remote_addr, limit):
    """Count this request and tell whether the caller went over the limit."""
    if not limit:
        return False
    now = time.time()
    key = remote_addr or "unknown"
    window = _RATE_BUCKET.get(key)
    if window is None or now - window[0] >= _RATE_WINDOW:
        if len(_RATE_BUCKET) > _RATE_BUCKET_MAX:
            for expired in [
                k for k, v in _RATE_BUCKET.items() if now - v[0] >= _RATE_WINDOW
            ]:
                _RATE_BUCKET.pop(expired, None)
        _RATE_BUCKET[key] = [now, 1]
        return False
    window[1] += 1
    return window[1] > limit


def _ip_allowed(remote_addr, allowed):
    """Check the caller against the allow list. Empty list means anyone."""
    if not allowed:
        return True
    if not remote_addr:
        return False
    try:
        address = ipaddress.ip_address(remote_addr)
    except ValueError:
        return False
    for entry in allowed.split(","):
        entry = entry.strip()
        if not entry:
            continue
        try:
            if address in ipaddress.ip_network(entry, strict=False):
                return True
        except ValueError:
            _logger.warning("Monitoring: invalid entry in allowed IPs: %s", entry)
    return False


class InstanceMonitoringController(http.Controller):
    """Health endpoints consumed by an external monitoring tool.

    Plain HTTP and JSON on purpose: nothing here is specific to one product,
    so the tool watching the instance can be replaced without touching code.

    Authentication: ``X-API-KEY`` header, ``api_key`` parameter (query string
    or form) or JSON body ``{"api_key": "..."}``.

    Answers:
      200  healthy
      503  degraded or error (configurable per instance)
      401  missing or invalid key - deliberately the same body for both, so
           the endpoint never tells a caller when a key has the right shape
      429  too many requests from the same address
    """

    # -- Helpers -----------------------------------------------------------
    def _json_response(self, payload, status):
        return request.make_json_response(
            payload,
            status=status,
            headers=[("Cache-Control", "no-store")],
        )

    def _unauthorized(self, reason, remote_addr):
        # The reason is logged, never returned.
        _logger.warning(
            "Monitoring: rejected request from %s (%s)", remote_addr or "?", reason
        )
        return self._json_response({"status": "error", "message": "Unauthorized"}, 401)

    def _read_api_key(self, kwargs):
        api_key = request.httprequest.headers.get("X-API-KEY") or kwargs.get("api_key")
        if api_key:
            return api_key
        if request.httprequest.data:
            try:
                body = json.loads(request.httprequest.data.decode("utf-8"))
                return body.get("api_key") or (body.get("params") or {}).get("api_key")
            except (ValueError, AttributeError):
                return None
        return None

    def _authenticate(self, kwargs):
        """Return (config, error_response). Exactly one of the two is set."""
        remote_addr = request.httprequest.remote_addr
        config = request.env["pdev.instance.monitoring"].sudo()._get_config()

        # No configuration record means the module is installed but broken.
        # Treat it as unauthorized rather than crash on a public route.
        if not config:
            return None, self._unauthorized("no configuration record", remote_addr)

        if _rate_limited(remote_addr, config.rate_limit_per_minute):
            _logger.warning("Monitoring: rate limit hit by %s", remote_addr or "?")
            return None, self._json_response(
                {"status": "error", "message": "Too many requests"}, 429
            )

        if not _ip_allowed(remote_addr, config.allowed_ips):
            return None, self._unauthorized("source not allowed", remote_addr)

        api_key = self._read_api_key(kwargs)
        if not api_key or not config.api_key:
            return None, self._unauthorized("missing key", remote_addr)

        # Constant time comparison, and one query less than looking the key up
        # in the database on every single request.
        if not hmac.compare_digest(str(api_key), str(config.api_key)):
            return None, self._unauthorized("invalid key", remote_addr)

        return config, None

    def _status_code(self, config, status):
        if status == "ok":
            return 200
        return int(config.degraded_http_code or "503")

    # -- Routes ------------------------------------------------------------
    @http.route(
        "/pdev/instance/monitoring",
        type="http",
        auth="public",
        methods=["GET", "POST"],
        csrf=False,
        save_session=False,
    )
    def instance_monitoring(self, **kwargs):
        """Full health report. Meant for a long interval (5 min)."""
        config, error = self._authenticate(kwargs)
        if error:
            return error

        payload = config.get_health_payload()
        config.register_probe(payload["status"], request.httprequest.remote_addr)
        return self._json_response(payload, self._status_code(config, payload["status"]))

    @http.route(
        "/pdev/instance/monitoring/ping",
        type="http",
        auth="public",
        methods=["GET", "POST"],
        csrf=False,
        save_session=False,
    )
    def instance_monitoring_ping(self, **kwargs):
        """Cheap liveness check. Meant for a short interval (30-60 s).

        Runs a single query instead of the full report, so that a fast monitor
        does not turn into a load source of its own.
        """
        config, error = self._authenticate(kwargs)
        if error:
            return error

        payload = config.get_ping_payload()
        return self._json_response(payload, self._status_code(config, payload["status"]))
