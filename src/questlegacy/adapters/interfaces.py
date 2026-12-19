"""Abstract interfaces for future authorized layer adapters.

The interfaces are intentionally small and read-only. They separate the four
runtime layers from the Phase 0 report so an adapter cannot merge device
session, platform initialization, entitlement, and app-backend outcomes, plus
the store/launcher visibility surface that drives the meta-less axis.

No live implementation ships in this repository. The only implementations are
the in-memory mock adapters in ``mock.py``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from .contracts import (
    AdapterDescriptor,
    BackendAuthProbe,
    EntitlementProbe,
    LibraryProbe,
    PlatformInitProbe,
    SessionProbe,
)


class AccountSessionAdapter(ABC):
    """Read the device account session layer without touching credentials."""

    @property
    @abstractmethod
    def descriptor(self) -> AdapterDescriptor:
        """Declare adapter identity and its network/credential posture."""

    @abstractmethod
    def probe_session(self, firmware_id: str) -> SessionProbe:
        """Report whether an account session is present for a firmware."""


class PlatformServiceAdapter(ABC):
    """Probe platform initialization and the local entitlement check."""

    @property
    @abstractmethod
    def descriptor(self) -> AdapterDescriptor:
        """Declare adapter identity and its network/credential posture."""

    @abstractmethod
    def initialize(self, firmware_id: str, app_id: str) -> PlatformInitProbe:
        """Report platform initialization state for an application."""

    @abstractmethod
    def check_entitlement(self, firmware_id: str, app_id: str) -> EntitlementProbe:
        """Report the viewer entitlement state for an application."""


class StoreLauncherAdapter(ABC):
    """Probe library/launcher visibility for an application."""

    @property
    @abstractmethod
    def descriptor(self) -> AdapterDescriptor:
        """Declare adapter identity and its network/credential posture."""

    @abstractmethod
    def probe_library(self, firmware_id: str, app_id: str) -> LibraryProbe:
        """Report library visibility and the launcher surface in use."""


class AppBackendAdapter(ABC):
    """Probe game-specific backend authentication state."""

    @property
    @abstractmethod
    def descriptor(self) -> AdapterDescriptor:
        """Declare adapter identity and its network/credential posture."""

    @abstractmethod
    def probe_backend_auth(self, firmware_id: str, app_id: str) -> BackendAuthProbe:
        """Report backend authentication state for an application."""
