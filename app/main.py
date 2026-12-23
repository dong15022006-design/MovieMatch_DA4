import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from passlib.context import CryptContext
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app.database import get_db, initialize
from app.queries import CREATE_USER, GET_USER_BY_EMAIL, GET_USER_BY_USERNAME, UPDATE_PASSWORD
from app.views import router, templates

BASE_DIR = Path(__file__).resolve().parent


def session_key():
    configured = os.getenv("SESSION_SECRET")
    if configured:
        return configured
    path = BASE_DIR.parent / "data" / ".session-key"
    path.parent.mkdir(exist_ok=True)
    try:
        with path.open("x", encoding="ascii") as output:
            output.write(secrets.token_urlsafe(48))
    except FileExistsError:
        pass
    return path.read_text(encoding="ascii")


@asynccontextmanager
async def lifespan(app):
    initialize()
    yield


app = FastAPI(title="MovieMatch", lifespan=lifespan)
app.add_middleware(
    SessionMiddleware, secret_key=session_key(),
    https_only=os.getenv("APP_ENV") == "production",
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
app.include_router(router)

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def get_current_user(request: Request):
    return request.session.get("user")


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(
        "login.html",
        {"request": request, "user": get_current_user(request), "error": None},
    )


@app.post("/login")
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    user = db.execute(GET_USER_BY_USERNAME, {"username": username}).mappings().first()
    if not user or not pwd_context.verify(password, user["password_hash"]):
        return templates.TemplateResponse(
            "login.html",
            {"request": request, "user": None, "error": "Sai tên đăng nhập hoặc mật khẩu!"},
        )
    request.session["user"] = {
        "id": user["id"],
        "username": user["username"],
        "email": user["email"],
    }
    return RedirectResponse(url="/", status_code=303)


@app.get("/register", response_class=HTMLResponse)
def register_page(request: Request):
    return templates.TemplateResponse(
        "register.html",
        {"request": request, "user": get_current_user(request), "error": None},
    )


@app.post("/register")
def register_submit(
    request: Request,
    username: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    existing = db.execute(GET_USER_BY_USERNAME, {"username": username}).mappings().first()
    if existing:
        return templates.TemplateResponse(
            "register.html",
            {"request": request, "user": None, "error": "Tên đăng nhập đã tồn tại!"},
        )

    hashed_pwd = pwd_context.hash(password)
    try:
        db.execute(
            CREATE_USER,
            {"username": username, "email": email, "password_hash": hashed_pwd},
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        return templates.TemplateResponse(
            "register.html",
            {"request": request, "user": None, "error": "Email đã được sử dụng!"},
        )

    return RedirectResponse(url="/login", status_code=303)


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/", status_code=303)


# --- ROUTE GUEST MODE (CHẾ ĐỘ KHÁCH) ---

@app.get("/guest-login")
def guest_login(request: Request):
    request.session["user"] = {
        "id": 0,
        "username": "Khách (Guest)",
        "email": "guest@moviematch.com",
    }
    return RedirectResponse(url="/", status_code=303)


# --- CÁC ROUTE QUÊN MẬT KHẨU ---

@app.get("/forgot-password", response_class=HTMLResponse)
def forgot_password_page(request: Request):
    return templates.TemplateResponse(
        "forgot_password.html",
        {"request": request, "user": None, "error": None, "success": None},
    )


@app.post("/forgot-password")
def forgot_password_submit(
    request: Request,
    email: str = Form(...),
    db: Session = Depends(get_db),
):
    user = db.execute(GET_USER_BY_EMAIL, {"email": email}).mappings().first()
    if not user:
        return templates.TemplateResponse(
            "forgot_password.html",
            {"request": request, "user": None, "error": "Email này chưa được đăng ký!", "success": None},
        )

    success_msg = f"Hệ thống đã xác nhận Gmail {email} tồn tại. Vui lòng bấm nút bên dưới để tiến hành đổi mật khẩu."
    return templates.TemplateResponse(
        "forgot_password.html",
        {
            "request": request,
            "user": None,
            "error": None,
            "success": success_msg,
            "reset_email": email,
        },
    )


@app.get("/reset-password", response_class=HTMLResponse)
def reset_password_page(request: Request, email: str):
    return templates.TemplateResponse(
        "reset_password.html",
        {"request": request, "user": None, "email": email, "error": None},
    )


@app.post("/reset-password")
def reset_password_submit(
    request: Request,
    email: str = Form(...),
    new_password: str = Form(...),
    db: Session = Depends(get_db),
):
    hashed_pwd = pwd_context.hash(new_password)
    db.execute(UPDATE_PASSWORD, {"email": email, "password_hash": hashed_pwd})
    db.commit()
    return RedirectResponse(url="/login", status_code=303)