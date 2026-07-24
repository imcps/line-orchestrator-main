"""Vehicle endpoints. Routes are thin: validation + delegation only."""

from typing import List

from fastapi import APIRouter, status

from app.api.dependencies import VehicleServiceDep
from app.schemas.vehicle import VehicleCreate, VehicleRead

router = APIRouter(prefix="/vehicles", tags=["vehicles"])


@router.post("", response_model=VehicleRead, status_code=status.HTTP_201_CREATED)
def create_vehicle(payload: VehicleCreate, service: VehicleServiceDep) -> VehicleRead:
    """Register a vehicle with the Digital Twin."""
    return VehicleRead.model_validate(service.register(payload))


@router.get("", response_model=List[VehicleRead])
def list_vehicles(service: VehicleServiceDep) -> List[VehicleRead]:
    """List all tracked vehicles."""
    return [VehicleRead.model_validate(v) for v in service.list_all()]


@router.get("/{vin}", response_model=VehicleRead)
def get_vehicle(vin: str, service: VehicleServiceDep) -> VehicleRead:
    """Fetch one vehicle by VIN."""
    return VehicleRead.model_validate(service.get(vin))
