from fastapi.encoders import jsonable_encoder


def success_response(message: str = "success", data=None) -> dict:
    """统一成功响应体 {code, message, data}。

    返回普通 dict（而非 JSONResponse）：FastAPI 会自行序列化，
    字典内容仍可被 response_model / OpenAPI 处理，不再绕过文档生成。
    """
    content = {
        "code": 200,
        "message": message,
        "data": data,
    }
    return jsonable_encoder(content)


def error_response(message: str = "error", code: int = 400, data=None) -> dict:
    content = {
        "code": code,
        "message": message,
        "data": data,
    }
    return jsonable_encoder(content)
