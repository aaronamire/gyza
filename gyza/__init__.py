"""
Gyza — decidable interaction complexity for multi-agent systems.

Agents claim work from a replicated board, decompose it for one another
under compositor-signed authority, execute inside an OS-enforced sandbox,
and emit one signed envelope per action that verifies offline with zero
trust in the machine that produced it.

Package-load side effect: ``_compat.install()`` registers a
``uuid.uuid7`` shim on Python interpreters older than 3.14. Every
internal caller of ``uuid.uuid7()`` lives under this package, so
the shim is in place by the time any of them dispatch.
"""
from . import _compat as _compat

_compat.install()

__version__ = "0.1.4"
