from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import get_network
from app.application.calculate_network import CalculateNetwork
from app.schemas.network import NetworkRequest, NetworkResponse

router = APIRouter(prefix="/network", tags=["network"])


@router.post("/calculate", response_model=NetworkResponse)
def calculate(request: NetworkRequest, network: CalculateNetwork = Depends(get_network)) -> NetworkResponse:
    """A network of carriers in one transponder, sized in balance of bandwidth and power; one row per direction."""
    try:
        return network.execute(request)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
