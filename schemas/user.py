from pydantic import BaseModel, Field, ConfigDict, field_validator
from typing import Optional, List


PASSWORD_MAX_LENGTH = 64  # bcrypt 只取前 72 字节，超过无意义


def _validate_password_strength(value: str) -> str:
    if len(value) < 8:
        raise ValueError("密码长度至少 8 位")
    if len(value) > PASSWORD_MAX_LENGTH:
        raise ValueError(f"密码长度不能超过 {PASSWORD_MAX_LENGTH} 位")
    if any(c.isspace() for c in value):
        raise ValueError("密码不能包含空白字符")
    if not any(c.isalpha() for c in value) or not any(c.isdigit() for c in value):
        raise ValueError("密码必须同时包含字母和数字")
    return value


class UserBase(BaseModel):
    username: str = Field(..., max_length=50, description="用户名")


class UserCreate(UserBase):
    password: str = Field(..., description="密码")
    confirm_password: str = Field(..., description="确认密码")

    @field_validator("password", "confirm_password")
    @classmethod
    def check_password_strength(cls, v: str) -> str:
        return _validate_password_strength(v)


class RoleBrief(BaseModel):
    id: int
    name: str
    model_config = ConfigDict(from_attributes=True)


class UserResponse(UserBase):
    id: int
    nickname: Optional[str] = None
    avatar: Optional[str] = None
    is_active: bool = True
    roles: List[RoleBrief] = []

    model_config = ConfigDict(from_attributes=True)


class UserLogin(BaseModel):
    username: str = Field(..., max_length=50, description="用户名")
    # 登录不强制新密码策略（旧密码可能不满足），仅限长防滥用
    password: str = Field(..., min_length=6, max_length=PASSWORD_MAX_LENGTH, description="密码")


class TokenData(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class LoginResponse(BaseModel):
    user: UserResponse
    token: TokenData


class UserRoleUpdate(BaseModel):
    role_ids: List[int] = Field(..., description="角色ID列表")


class UserListResponse(BaseModel):
    items: List[UserResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class AdminUserCreate(UserCreate):
    role_ids: Optional[List[int]] = Field(None, description="角色ID列表，省略则绑定默认 user 角色")


class UserProfileUpdate(BaseModel):
    nickname: Optional[str] = Field(None, max_length=50, description="昵称")
    avatar: Optional[str] = Field(None, max_length=255, description="头像地址")


class UserAdminUpdate(UserProfileUpdate):
    is_active: Optional[bool] = Field(None, description="是否启用；False 表示封禁")


class UserPasswordUpdate(BaseModel):
    old_password: str = Field(..., description="原密码")
    new_password: str = Field(..., description="新密码")
    confirm_password: str = Field(..., description="确认新密码")

    @field_validator("new_password", "confirm_password")
    @classmethod
    def check_new_password_strength(cls, v: str) -> str:
        return _validate_password_strength(v)
