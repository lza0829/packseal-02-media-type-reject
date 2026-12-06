from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import service
from app.modules.media_ban_gate import 媒拒Error

api = APIRouter(prefix="/api")


class 求解体(BaseModel):
    目标包: str = Field(default="包甲")


class 推进体(BaseModel):
    包号: str | None = Field(default=None)


class 换闸体(BaseModel):
    前缀: list[str] = Field(default_factory=list)
    注: str = Field(default="换白名单复测")


class 注入体(BaseModel):
    袋名: str | None = Field(default=None)
    包: list[dict] = Field(default_factory=list)


class 包号体(BaseModel):
    包号: str


def _媒拒响应(e: 媒拒Error) -> JSONResponse:
    return JSONResponse(
        status_code=409,
        content={
            "ok": False,
            "错码": e.错码,
            "码": e.码,
            "包号": e.包号,
            "介质码": e.介质码,
            "闸世代": e.闸世代,
            "媒拒证": e.证,
            "缘由": e.缘由,
        },
    )


@api.get("/情概况")
def 情概况():
    return service.情概况()


@api.get("/列表/{name}")
def 列表(name: str):
    return service.列表(name)


@api.get("/装核对")
def 装核对():
    return service.装核对()


@api.get("/介质核对")
def 介质核对():
    return service.介质核对()


@api.get("/媒拒证")
def 媒拒证(包号: str | None = None):
    return service.媒拒证列表(包号)


@api.get("/介质闸/世代")
def 闸世代():
    return service.闸世代列表()


@api.post("/介质闸/换白名单")
def 换白名单(body: 换闸体):
    return service.换白名单(body.前缀, body.注)


@api.post("/介质/注入")
def 介质注入(body: 注入体):
    if body.袋名:
        return service.注入介质袋(body.袋名)
    return service.注入介质文档({"包": body.包})


@api.post("/媒拒/收口")
def 媒拒收口(body: 包号体):
    return service.收口半阶(body.包号)


@api.post("/介质/塞匣")
def 介质塞匣(body: 包号体):
    return service.介质塞匣(body.包号)


@api.post("/清场归零")
def 清场归零():
    return service.清场归零()


@api.post("/求解一撮")
def 求解一撮(body: 求解体):
    return service.求解一撮(body.目标包)


@api.post("/落入暂存")
def 落入暂存():
    return service.落入暂存()


@api.post("/推进解包")
def 推进解包(body: 推进体 | None = None):
    目标 = body.包号 if body is not None else None
    try:
        return service.推进解包(目标)
    except 媒拒Error as e:
        return _媒拒响应(e)


@api.post("/提交装册")
def 提交装册():
    return service.提交装册()


@api.post("/半截提交")
def 半截提交():
    return service.半截提交()
