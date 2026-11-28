# Copyright 2025-2026 Fulfillment WMS
# Licensed under the Apache License, Version 2.0: http://www.apache.org/licenses/LICENSE-2.0
"""A small client and console tour for the INSPIRE public REST API."""

from .client import InspireClient, InspireApiError

__all__ = ["InspireClient", "InspireApiError"]
