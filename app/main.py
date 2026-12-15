from pathlib import Path
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import text
from sqlalchemy.orm import Session
from passlib.context import CryptContext
from starlette.middleware.sessions import SessionMiddleware
from fastapi.middleware.cors import CORSMiddleware
import pandas as pd

from app.database import get_db
from app.queries import (
    GET_MOVIE, GET_SIMILAR_MOVIES, SEARCH_MOVIES,
    GET_USER_BY_USERNAME, CREATE_USER,
    GET_USER_BY_EMAIL, UPDATE_PASSWORD
)

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title="MovieMatch")

# Cấu hình CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Cấu hình Session
app.add_middleware(SessionMiddleware, secret_key="super-secret-key-change-me")

app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Hàm kiểm tra đăng nhập
def get_current_user(request: Request):
    return request.session.get("user")

# Hàm kiểm tra và chặn truy cập nếu chưa đăng nhập
def require_login(request: Request):
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    return user

@app.get("/", response_class=HTMLResponse)
def index(request: Request, q: str = "", db: Session = Depends(get_db), user: dict = Depends(require_login)):
    movies = []
    is_search = False
    if q:
        movies = db.execute(SEARCH_MOVIES, {"pattern": f"%{q}%", "limit": 50}).mappings().all()
        is_search = True
    else:
        # Nếu không tìm kiếm, lấy Top 10 phim hay nhất
        top_movies_query = text("""
            SELECT movie_id, title, genres, average_rating, rating_count
            FROM movies
            WHERE average_rating >= 4.2 AND rating_count > 100
            ORDER BY rating_count DESC
            LIMIT 10
        """)
        movies = db.execute(top_movies_query).mappings().all()
        
    return templates.TemplateResponse(
        "index.html", {"request": request, "movies": movies, "q": q, "user": user, "is_search": is_search}
    )

@app.get("/movie/{movie_id}", response_class=HTMLResponse)
def movie_detail(movie_id: int, request: Request, db: Session = Depends(get_db), user: dict = Depends(require_login)):
    movie = db.execute(GET_MOVIE, {"movie_id": movie_id}).mappings().first()
    if not movie:
        raise HTTPException(status_code=404, detail="Movie not found")
    similar_movies = db.execute(GET_SIMILAR_MOVIES, {"movie_id": movie_id, "limit": 20}).mappings().all()
    return templates.TemplateResponse(
        "recommendations.html", {"request": request, "movie": movie, "similar_movies": similar_movies, "user": user}
    )

# --- CÁC ROUTE ĐĂNG NHẬP / ĐĂNG KÝ ---

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request, "user": get_current_user(request), "error": None})

@app.post("/login")
def login_submit(request: Request, username: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = db.execute(GET_USER_BY_USERNAME, {"username": username}).mappings().first()
    if not user or not pwd_context.verify(password, user["password_hash"]):
        return templates.TemplateResponse("login.html", {"request": request, "user": None, "error": "Sai tên đăng nhập hoặc mật khẩu!"})
    request.session["user"] = {"id": user["id"], "username": user["username"], "email": user["email"]}
    return RedirectResponse(url="/", status_code=303)

@app.get("/register", response_class=HTMLResponse)
def register_page(request: Request):
    return templates.TemplateResponse("register.html", {"request": request, "user": get_current_user(request), "error": None})

@app.post("/register")
def register_submit(request: Request, username: str = Form(...), email: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    existing = db.execute(GET_USER_BY_USERNAME, {"username": username}).mappings().first()
    if existing:
        return templates.TemplateResponse("register.html", {"request": request, "user": None, "error": "Tên đăng nhập đã tồn tại!"})
    
    hashed_pwd = pwd_context.hash(password)
    try:
        db.execute(CREATE_USER, {"username": username, "email": email, "password_hash": hashed_pwd})
        db.commit()
    except Exception:
        db.rollback()
        return templates.TemplateResponse("register.html", {"request": request, "user": None, "error": "Email đã được sử dụng!"})
    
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
        "email": "guest@moviematch.com"
    }
    return RedirectResponse(url="/", status_code=303)

# --- CÁC ROUTE QUÊN MẬT KHẨU ---

@app.get("/forgot-password", response_class=HTMLResponse)
def forgot_password_page(request: Request):
    return templates.TemplateResponse("forgot_password.html", {"request": request, "user": None, "error": None, "success": None})

@app.post("/forgot-password")
def forgot_password_submit(request: Request, email: str = Form(...), db: Session = Depends(get_db)):
    user = db.execute(GET_USER_BY_EMAIL, {"email": email}).mappings().first()
    if not user:
        return templates.TemplateResponse("forgot_password.html", {"request": request, "user": None, "error": "Email này chưa được đăng ký!", "success": None})
    
    success_msg = f"Hệ thống đã xác nhận Gmail {email} tồn tại. Vui lòng bấm nút bên dưới để tiến hành đổi mật khẩu."
    return templates.TemplateResponse("forgot_password.html", {
        "request": request, "user": None, "error": None, 
        "success": success_msg, "reset_email": email
    })

@app.get("/reset-password", response_class=HTMLResponse)
def reset_password_page(request: Request, email: str):
    return templates.TemplateResponse("reset_password.html", {"request": request, "user": None, "email": email, "error": None})

@app.post("/reset-password")
def reset_password_submit(request: Request, email: str = Form(...), new_password: str = Form(...), db: Session = Depends(get_db)):
    hashed_pwd = pwd_context.hash(new_password)
    db.execute(UPDATE_PASSWORD, {"email": email, "password_hash": hashed_pwd})
    db.commit()
    return RedirectResponse(url="/login", status_code=303)

# --- API RECOMMEND ---
BASE_DIR = Path(__file__).resolve().parent.parent
MOVIES_PATH = BASE_DIR / "data" / "movies_ready.csv"
SIMILARITIES_PATH = BASE_DIR / "data" / "similarities_ready.csv"

@app.get("/api/recommend/{movie_id}")
async def api_recommend(movie_id: int, top_n: int = 5):
    try:
        movies_df = pd.read_csv(MOVIES_PATH)
        movie = movies_df[movies_df['movie_id'] == movie_id]
        if movie.empty:
            raise HTTPException(status_code=404, detail="Không tìm thấy phim với ID này")
        movie_title = movie.iloc[0]['title']
        recommendations = movies_df[movies_df['movie_id'] != movie_id].nlargest(top_n, 'average_rating')[['movie_id', 'title', 'average_rating']]
        result = recommendations.to_dict(orient='records')
        return {
            "status": "success",
            "movie_id": movie_id,
            "movie_title": movie_title,
            "recommendations": result
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))