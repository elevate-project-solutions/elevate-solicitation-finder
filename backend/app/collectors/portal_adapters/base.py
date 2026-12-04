"""Common interface for procurement portal adapters"""

from abc import ABC, abstractmethod

from app.collectors.portal_adapters.models import PortalInspection
from app.collectors.portal_sessions.intervention_manager import (
    InterventionManager
)


class PortalAdapter(ABC):

    provider: str

    def __init__(
        self,
        intervention_manager: InterventionManager | None = None,
    ):
        self.intervention_manager = intervention_manager

    @abstractmethod
    def inspect(
        self,
        url: str,
        solicitation_number: str | None,
        solicitation_title: str | None,
    ) -> PortalInspection:
        """Inspects a procurement opportunity"""
        
        raise NotImplementedError