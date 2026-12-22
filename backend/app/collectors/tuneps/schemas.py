from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class TunepsPaginationRequest(BaseModel):
    offSet: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)


class TunepsSortItem(BaseModel):
    nameCol: str
    direction: str


class TunepsCriteriaSearch(BaseModel):
    key: str
    value: str
    specificSearch: str


class TunepsSearchRequest(BaseModel):
    pagination: TunepsPaginationRequest
    sort: TunepsSortItem = Field(
        default_factory=lambda: TunepsSortItem(
            nameCol="publicDt", direction="desc nulls last"
        )
    )
    dataSearch: list[TunepsCriteriaSearch] = Field(default_factory=list)
    listCol: list[Any] = Field(default_factory=list)


class TunepsListItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    epBidMasterId: int = Field(gt=0)
    bidNo: str = Field(min_length=1)
    bidModSeq: str | None = None
    bidInstNm: str | None = None
    bidNmFr: str | None = None
    bidNmAr: str | None = None
    bidNmEn: str | None = None
    publicDt: str | None = None
    bdRecvEndDt: str | None = None
    publicYn: str | None = None
    executionPlaceStrFr: str | None = None


class TunepsListPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    total: int = Field(ge=0)
    data: list[TunepsListItem]


class TunepsListResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    code: str
    payload: TunepsListPayload

    @field_validator("code")
    @classmethod
    def _must_be_200(cls, value: str) -> str:
        if value != "200":
            raise ValueError(f"Unexpected TUNEPS response code: {value}")
        return value


class TunepsDetailPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    epBidMasterId: int = Field(gt=0)
    bidNo: str = Field(min_length=1)
    refNo: str | None = None
    bidInstNm: str | None = None
    bidNmFr: str | None = None
    bidNmAr: str | None = None
    bidNmEn: str | None = None
    publicDt: str | None = None
    bdRecvEndDt: str | None = None
    executionPlaceStrFr: str | None = None
    executionPlaceStrAr: str | None = None
    pbkStrFr: str | None = None
    bizKindStrFr: str | None = None
    biddingDocPriceCurr: str | None = None
    bdRecvAddrsFr: str | None = None
    publicYn: str | None = None
    publicYnStrFr: str | None = None


class TunepsDetailResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    code: str
    payload: TunepsDetailPayload

    @field_validator("code")
    @classmethod
    def _must_be_200(cls, value: str) -> str:
        if value != "200":
            raise ValueError(f"Unexpected TUNEPS detail response code: {value}")
        return value


class TunepsConsultationListItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    spShopMasterId: int = Field(gt=0)
    shopNo: str = Field(min_length=1)
    instNm: str | None = None
    shopNmFr: str | None = None
    shopNmAr: str | None = None
    shopNmEn: str | None = None
    publicDt: str | None = None
    spRecvEndDt: str | None = None
    publicYn: str | None = None
    executionPlaceStrFr: str | None = None


class TunepsConsultationListPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    total: int = Field(ge=0)
    data: list[TunepsConsultationListItem]


class TunepsConsultationListResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    code: str
    payload: TunepsConsultationListPayload

    @field_validator("code")
    @classmethod
    def _must_be_200(cls, value: str) -> str:
        if value != "200":
            raise ValueError(f"Unexpected TUNEPS consultation response code: {value}")
        return value


class TunepsConsultationDetailPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    spShopMasterId: int = Field(gt=0)
    shopNo: str = Field(min_length=1)
    refNo: str | None = None
    instNm: str | None = None
    shopNmFr: str | None = None
    shopNmAr: str | None = None
    shopNmEn: str | None = None
    publicDt: str | None = None
    spRecvEndDt: str | None = None
    executionPlaceStrFr: str | None = None
    executionPlaceStrAr: str | None = None
    pbkStrFr: str | None = None
    bizKindStrFr: str | None = None
    spRecvAddrsFr: str | None = None
    publicYn: str | None = None
    publicYnStrFr: str | None = None


class TunepsConsultationDetailResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    code: str
    payload: TunepsConsultationDetailPayload

    @field_validator("code")
    @classmethod
    def _must_be_200(cls, value: str) -> str:
        if value != "200":
            raise ValueError(
                f"Unexpected TUNEPS consultation detail response code: {value}"
            )
        return value
