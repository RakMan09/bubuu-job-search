"""Optionally make Python's TLS use the operating-system trust store.

On machines behind a corporate VPN/proxy that performs TLS inspection, the
proxy presents its own root CA. The OS (macOS Keychain / Windows cert store)
trusts it, but Python's bundled ``certifi`` list does not, so every HTTPS
request fails with ``CERTIFICATE_VERIFY_FAILED``. ``truststore`` routes TLS
verification through the OS store, fixing this.

This is **opt-in**: set ``JOBSEARCH_SYSTEM_CERTS=1`` to enable it. It is not on by
default because on some Python builds injecting it interferes with the SSL stack.
Only turn it on if you actually hit certificate errors behind a VPN/proxy.
"""

from __future__ import annotations

import logging
import os

log = logging.getLogger("jobsearch.nettrust")

_INJECTED = False


def enable_system_trust() -> bool:
    global _INJECTED
    if _INJECTED:
        return True
    if not os.environ.get("JOBSEARCH_SYSTEM_CERTS"):
        return False  # opt-in only
    try:
        import truststore

        truststore.inject_into_ssl()
        _INJECTED = True
        log.info("Using the OS trust store for TLS verification (JOBSEARCH_SYSTEM_CERTS).")
        return True
    except Exception as exc:  # ImportError or unsupported platform
        log.warning("Could not enable system trust store (%s).", exc)
        return False
