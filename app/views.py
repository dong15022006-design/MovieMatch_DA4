import math
import secrets
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.catalog import GENRES, decorate, load_movies, personalized, popularity, related_movies
from app.database import get_db
from app.models import FavoriteMovie
from app.queries import GET_MOVIE

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
PAGE_SIZE = 24


def get_user(request):
    return request.session.get("user")


def require_login(request):
    """Nếu chưa đăng nhập thì chuyển về /login."""
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    return user


def is_guest(user):
    return user and user.get("id") == 0


def favorite_owner(request):
    user = request.session.get("user")
    if user and user["id"]:
        return f"user:{user['id']}"
    if "viewer" not in request.session:
        request.session["viewer"] = secrets.token_urlsafe(24)
    return f"guest:{request.session['viewer']}"


def favorite_ids(request, db):
    statement = select(FavoriteMovie.movie_id).where(FavoriteMovie.owner == favorite_owner(request))
    return set(db.scalars(statement))


def render(request, template, **context):
    return templates.TemplateResponse(request, template, {"user": request.session.get("user"), **context})


def favorite_token(request):
    if "favorite_token" not in request.session:
        request.session["favorite_token"] = secrets.token_urlsafe(24)
    return request.session["favorite_token"]


@router.get("/")
@router.get("/explore")
def catalog_page(
    request: Request,
    q: str = Query("", max_length=100),
    genre: str = "",
    page: int = Query(1, ge=1),
    guest_blocked: int = 0,
    db: Session = Depends(get_db),
    user: dict = Depends(require_login),
):
    q = q.strip()
    path = request.url.path
    show_home = path == "/"
    if show_home and q:
        return RedirectResponse("/explore?" + urlencode({"q": q}), status_code=307)

    if show_home:
        genre = ""
    keyword = q.casefold()
    ranked = sorted(load_movies(db), key=popularity, reverse=True)
    matches = [
        movie for movie in ranked
        if (not keyword or keyword in movie["name"].casefold() or keyword in movie["title"].casefold())
        and (not genre or genre in movie["genres_list"])
    ]
    params = {key: value for key, value in {"q": q, "genre": genre}.items() if value}
    favorites = favorite_ids(request, db)

    pages = max(1, math.ceil(len(matches) / PAGE_SIZE))
    page = min(page, pages)
    return render(
        request, "index.html",
        active="home" if show_home else "explore",
        show_home=show_home,
        q=q, genre=genre, genres=GENRES, page=page, pages=pages,
        count=len(matches), trending=ranked[:5],
        movies=matches[(page - 1) * PAGE_SIZE:page * PAGE_SIZE],
        favorites=favorites, token=favorite_token(request),
        guest_blocked=guest_blocked,
        page_url=lambda number: path + "?" + urlencode({**params, "page": number}),
        clear_search_url="/explore" + ("?" + urlencode({"genre": genre}) if genre else ""),
    )


@router.post("/favorites/{movie_id}")
def save_favorite(
    request: Request,
    movie_id: int,
    action: str = Form(...),
    token: str = Form(...),
    return_to: str = Form(""),
    db: Session = Depends(get_db),
    user: dict = Depends(require_login),
):
    # Khách không được thêm/xóa yêu thích
    if is_guest(user):
        return RedirectResponse(url="/?guest_blocked=1", status_code=303)

    if not token or not secrets.compare_digest(token.encode(), request.session.get("favorite_token", "").encode()):
        raise HTTPException(403, "Phiên làm việc đã hết hạn.")
    if action not in {"add", "remove"}:
        raise HTTPException(422, "Thao tác không hợp lệ.")
    find_movie(db, movie_id)
    params = {"owner": favorite_owner(request), "movie_id": movie_id}
    if action == "remove":
        db.execute(text("DELETE FROM library_entries WHERE owner = :owner AND movie_id = :movie_id"), params)
    else:
        db.execute(text("""
            INSERT INTO library_entries (owner, movie_id, status) VALUES (:owner, :movie_id, 'favorite')
            ON CONFLICT (owner, movie_id) DO NOTHING
        """), params)
    db.commit()
    target = f"/movie/{movie_id}"
    if return_to.startswith("/") and not return_to.startswith("//"):
        parsed = urlsplit(return_to)
        if parsed.path in {"/", "/explore", "/favorites", "/recommendations"} and not parsed.netloc and not parsed.scheme:
            target = parsed.geturl()
    return RedirectResponse(target, status_code=303)


@router.get("/favorites")
@router.get("/recommendations")
def personal_movies(
    request: Request,
    db: Session = Depends(get_db),
    user: dict = Depends(require_login),
):
    # Khách không được vào trang yêu thích / gợi ý
    if is_guest(user):
        return RedirectResponse(url="/?guest_blocked=1", status_code=303)

    path = request.url.path
    show_suggestions = path == "/recommendations"
    favorites = favorite_ids(request, db)
    catalog = load_movies(db) if favorites else []
    saved = sorted(
        (movie for movie in catalog if movie["movie_id"] in favorites),
        key=popularity, reverse=True,
    )
    movies = personalized(db, saved, catalog, limit=20, model_only=True) if show_suggestions else saved
    return render(
        request, "personal_movies.html",
        active="suggestions" if show_suggestions else "favorites",
        title="Gợi ý cho bạn" if show_suggestions else "Phim yêu thích",
        show_suggestions=show_suggestions, has_favorites=bool(saved),
        movies=movies, favorites=favorites, token=favorite_token(request), return_to=path,
    )


def find_movie(db, movie_id):
    row = db.execute(GET_MOVIE, {"movie_id": movie_id}).mappings().first()
    if row is None:
        raise HTTPException(404, "Không tìm thấy phim.")
    return decorate(row)


@router.get("/movie/{movie_id}")
def movie_detail(
    movie_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: dict = Depends(require_login),
):
    # Chặn Khách xem chi tiết phim -> quay về trang chủ kèm thông báo
    if is_guest(user):
        return RedirectResponse(url="/?guest_blocked=1", status_code=303)

    movie = find_movie(db, movie_id)
    favorites = favorite_ids(request, db)
    similar = related_movies(db, movie)
    if not similar:
        similar = personalized(db, [movie], load_movies(db), limit=20)
    return render(
        request, "recommendations.html",
        active="explore", movie=movie, similar_movies=similar,
        is_favorite=movie_id in favorites, token=favorite_token(request),
    )


@router.get("/api/recommend/{movie_id}")
def api_recommend(
    movie_id: int,
    top_n: int = Query(5, ge=1, le=100),
    db: Session = Depends(get_db),
):
    movie = find_movie(db, movie_id)
    recommendations = related_movies(db, movie, top_n)
    if not recommendations:
        recommendations = personalized(db, [movie], load_movies(db), limit=top_n)
    fields = ("movie_id", "title", "average_rating")
    return {
        "status": "success",
        "movie_id": movie_id,
        "movie_title": movie["title"],
        "recommendations": [{field: candidate[field] for field in fields} for candidate in recommendations],
    }


@router.get("/api/health")
def health():
    return {"status": "ok"}
