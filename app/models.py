from sqlalchemy import CheckConstraint, DateTime, func, ForeignKey, Integer, REAL, SmallInteger, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base
from datetime import datetime

class Movie(Base):
    __tablename__ = "movies"

    movie_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    genres: Mapped[str] = mapped_column(Text, nullable=False, default="")
    average_rating: Mapped[float] = mapped_column(REAL, nullable=False, default=0)
    rating_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

class MovieSimilarity(Base):
    __tablename__ = "movie_similarities"
    __table_args__ = (
        CheckConstraint("movie_id <> similar_movie_id"),
        CheckConstraint("similarity >= -1 AND similarity <= 1"),
    )

    movie_id: Mapped[int] = mapped_column(
        ForeignKey("movies.movie_id", ondelete="CASCADE"), primary_key=True
    )
    similar_movie_id: Mapped[int] = mapped_column(
        ForeignKey("movies.movie_id", ondelete="CASCADE"), primary_key=True
    )
    similarity: Mapped[float] = mapped_column(REAL, nullable=False)
    common_raters: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    rank: Mapped[int] = mapped_column(SmallInteger, nullable=False)

class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    email: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
class FavoriteMovie(Base):
    # Keep the existing table so previously saved movies still appear as favorites.
    __tablename__ = "library_entries"

    owner: Mapped[str] = mapped_column(Text, primary_key=True)
    movie_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
