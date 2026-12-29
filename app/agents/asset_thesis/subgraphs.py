"""Placeholders used until the composition root injects the real child graphs."""

from app.agents.asset_thesis.state import (
    ThesisAssetOverviewState,
    ThesisCatalystsState,
    ThesisDataPreparationState,
    ThesisRisksState,
)
from app.core.exceptions import AssetThesisNotImplementedError


class UnconfiguredDataPreparationGraph:
    """Placeholder until the composition root injects the real data preparation."""

    async def ainvoke(
        self, state: ThesisDataPreparationState
    ) -> ThesisDataPreparationState:
        raise AssetThesisNotImplementedError(
            "Asset thesis research is not implemented yet."
        )


class UnconfiguredAssetOverviewGraph:
    """Placeholder until the composition root injects the real overview graph."""

    async def ainvoke(
        self, state: ThesisAssetOverviewState
    ) -> ThesisAssetOverviewState:
        raise AssetThesisNotImplementedError(
            "Asset thesis research is not implemented yet."
        )


class UnconfiguredCatalystsGraph:
    """Placeholder until the composition root injects the real catalyst graph."""

    async def ainvoke(self, state: ThesisCatalystsState) -> ThesisCatalystsState:
        raise AssetThesisNotImplementedError(
            "Asset thesis research is not implemented yet."
        )


class UnconfiguredRisksGraph:
    """Placeholder until the composition root injects the real risk graph."""

    async def ainvoke(self, state: ThesisRisksState) -> ThesisRisksState:
        raise AssetThesisNotImplementedError(
            "Asset thesis research is not implemented yet."
        )
