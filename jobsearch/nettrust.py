"""Make Python's TLS use the OS trust store — automatically, only when needed.

Behind a corporate VPN/proxy that inspects TLS, the proxy presents its own root
CA. The OS (macOS Keychain / Windows store) trusts it, but Python's bundled
``certifi`` list does not, so requests fail with ``CERTIFICATE_VERIFY_FAILED``.
``truststore`` routes verification through the OS store and fixes this.

We must support two very different machines with **no per-machine config**:
- a normal machine, where injecting truststore at startup can break the SSL
  stack (observed as ``RecursionError`` on some Python builds), and
- a VPN machine, which needs the OS trust store or every request fails.

So injection is **lazy**: we do NOT touch TLS at startup. Only after a real
certificate-verification error do we enable the OS trust store and retry. The
normal machine never hits that path (its requests succeed) and is never touched;
the VPN machine self-heals on its first request.

Escape hatches:
- ``JOBSEARCH_SYSTEM_CERTS=1`` forces it on at startup.
- ``JOBSEARCH_NO_SYSTEM_CERTS=1`` disables the auto-recovery entirely.
"""

from __future__ import annotations

import logging
import os

log = logging.getLogger("jobsearch.nettrust")

_INJECTED = False
_FAILED = False


def _inject() -> bool:
    global _INJECTED, _FAILED
    if _INJECTED:
        return True
    if _FAILED:
        return False
    try:
        import truststore

        truststore.inject_into_ssl()
        _INJECTED = True
        log.info("Enabled the OS trust store for TLS verification.")
        return True
    except Exception as exc:  # not installed / unsupported / injection error
        _FAILED = True
        log.warning("Could not enable OS trust store (%s).", exc)
        return False


def enable_system_trust() -> bool:
    """Startup hook: only act when explicitly requested via env."""
    if os.environ.get("JOBSEARCH_SYSTEM_CERTS"):
        return _inject()
    return False


def recover_from_ssl_error() -> bool:
    """Called after a TLS certificate error. Enables the OS trust store once so
    the caller can retry. Returns True only when it was newly enabled."""
    if _INJECTED or _FAILED:
        return False
    if os.environ.get("JOBSEARCH_NO_SYSTEM_CERTS"):
        return False
    return _inject()


def is_active() -> bool:
    return _INJECTED
