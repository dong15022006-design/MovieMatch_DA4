import os
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATA = Path(__file__).resolve().parent.parent / "data"


def normalize_database_url(url: str) -> str:
    if url.startswith(("postgres://", "postgresql://")):
        return "postgresql+psycopg://" + url.split("://", 1)[1]
    return url


configured_url = os.getenv("DATABASE_URL")
engine = create_engine(
    normalize_database_url(configured_url) if configured_url else f"sqlite:///{DATA / 'local.sqlite3'}",
    pool_pre_ping=True,
)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def initialize():
    from app.catalog import csv_rows
    from app.models import FavoriteMovie, Movie, MovieSimilarity

    if configured_url:
        FavoriteMovie.__table__.create(engine, checkfirst=True)
        return

    DATA.mkdir(exist_ok=True)
    Base.metadata.create_all(engine)
    with SessionLocal.begin() as db:
        if db.scalar(select(func.count()).select_from(Movie)):
            return
        movies = [
            {**row, "movie_id": int(row["movie_id"]), "average_rating": float(row["average_rating"]),
             "rating_count": int(row["rating_count"])}
            for row in csv_rows("movies_ready.csv")
        ]
        if movies:
            db.execute(Movie.__table__.insert(), movies)
        if (DATA / "similarities_ready.csv").exists():
            db.execute(MovieSimilarity.__table__.insert(), [
                {key: float(value) if key == "similarity" else int(value) for key, value in row.items()}
                for row in csv_rows("similarities_ready.csv")
            ])


def get_db():
    with SessionLocal() as db:
        yield db
