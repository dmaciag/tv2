from pydantic import BaseModel, ConfigDict


class IpoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ticker: str
    company: str
    date: str
    precision: str
    logo: str
