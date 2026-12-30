from fastapi import Depends, HTTPException, status
from fastapi.routing import APIRouter

from app.composition.snapshot import get_asset_snapshot_service
from app.core.exceptions import ServiceError, UnsupportedAssetTypeError
from app.workflows.asset_snapshot.schemas import (
    AssetSnapshotRequest,
    StockAssetSnapshot,
)
from app.workflows.asset_snapshot.service import AssetSnapshotService

router = APIRouter()


@router.post("/snapshot")
async def get_asset_snapshot(
    request: AssetSnapshotRequest,
    service: AssetSnapshotService = Depends(get_asset_snapshot_service),
) -> StockAssetSnapshot:
    try:
        return await service.get_snapshot(request)
    except UnsupportedAssetTypeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except ServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
