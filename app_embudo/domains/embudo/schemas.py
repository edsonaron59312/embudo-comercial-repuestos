from pydantic import BaseModel


class SyncReq(BaseModel):
    periodo: str = ""


class SyncOut(BaseModel):
    ok: bool
    stdout: str
    stderr: str
    timestamp: str
