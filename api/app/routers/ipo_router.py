from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_state_db
from app.repositories.ipo_repository import IpoRepository
from app.schemas.ipo import IpoOut
from app.services.ipo_service import IpoService

router = APIRouter(prefix="/api/ipos", tags=["ipos"])


def get_ipo_service(db: Session = Depends(get_state_db)) -> IpoService:
    return IpoService(IpoRepository(db))


@router.get("", response_model=list[IpoOut])
def get_ipos(service: IpoService = Depends(get_ipo_service)):
    return service.get_ipos()
