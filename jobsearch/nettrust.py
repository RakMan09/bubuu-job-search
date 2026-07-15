"""Make Python's TLS use the operating-system trust store.

On machines behind a corporate VPN/proxy that performs TLS inspection, the
proxy presents its own root CA. The OS (macOS Keychain / Windows cert store)
trusts it, but Python's bundled ``certifi`` list does not, so every HTTPS
request fails with ``CERTIFICATE_VERIFY_FAILED``. ``truststore`` routes TLS
verification through the OS store, fixing this transparently.

Safe no-op when ``truststore`` isn't installed or the platform is unsupported.
"""

from __future__ import annotations

import logging

log = logging.getLogger("jobsearch.nettrust")

_INJECTED = False


def enable_system_trust() -> bool:
    global _INJECTED
    if _INJECTED:
        return True
    try:
        import truststore

        truststore.inject_into_ssl()
        _INJECTED = True
        log.debug("Using the OS trust store for TLS verification.")
        return True
    except Exception as exc:  # ImportError or unsupported platform
        log.debug("truststore not active (%s); using default certificates.", exc)
        return False
