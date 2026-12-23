import csv
import json
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from sqlalchemy import text

from app.queries import GET_SIMILAR_MOVIES

DATA = Path(__file__).resolve().parent.parent / "data"
GENRES = {
    "Action": "Hành động", "Adventure": "Phiêu lưu", "Animation": "Hoạt hình",
    "Children": "Gia đình", "Comedy": "Hài", "Crime": "Tội phạm",
    "Documentary": "Tài liệu", "Drama": "Chính kịch", "Fantasy": "Kỳ ảo",
    "Film-Noir": "Phim đen", "Horror": "Kinh dị", "IMAX": "IMAX",
    "Musical": "Âm nhạc", "Mystery": "Bí ẩn", "Romance": "Lãng mạn",
    "Sci-Fi": "Viễn tưởng", "Thriller": "Giật gân", "War": "Chiến tranh",
    "Western": "Cao bồi",
}


def csv_rows(filename):
    path = DATA / filename
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as source:
            yield from csv.DictReader(source)


@lru_cache(maxsize=1)
def artwork():
    with (DATA / "tmdb_artwork.json").open(encoding="utf-8-sig") as source:
        return json.load(source)


def decorate(row):
    movie = dict(row)
    title = movie["title"].strip()
    year = re.search(r"\s*\((\d{4})\)$", title)
    movie["year"] = int(year[1]) if year else None
    movie["name"] = title[:year.start()] if year else title
    if movie["name"].endswith(", The"):
        movie["name"] = "The " + movie["name"][:-5]
    movie["genres_list"] = movie["genres"].split("|")
    movie["genres_vi"] = [GENRES[key] for key in movie["genres_list"] if key in GENRES]
    movie.update(artwork().get(str(movie["movie_id"]), {}))
    return movie


def load_movies(db):
    rows = db.execute(text("SELECT movie_id, title, genres, average_rating, rating_count FROM movies")).mappings()
    return [decorate(row) for row in rows]


def related_movies(db, movie, limit=20):
    rows = db.execute(GET_SIMILAR_MOVIES, {"movie_id": movie["movie_id"], "limit": limit}).mappings()
    return [decorate(row) for row in rows]


def personalized(db, seeds, movies, limit=24, *, model_only=False):
    if not seeds:
        if model_only:
            return []
        return sorted(movies, key=popularity, reverse=True)[:limit]
    known = {movie["movie_id"] for movie in seeds}
    scores = defaultdict(float)
    for seed in seeds[:20]:
        for movie in related_movies(db, seed):
            if movie["movie_id"] not in known:
                scores[movie["movie_id"]] += 1 / movie["rank"]
    genres = set() if model_only else {genre for seed in seeds for genre in seed["genres_list"]} & GENRES.keys()
    candidates = [
        movie for movie in movies
        if movie["movie_id"] not in known
        and (movie["movie_id"] in scores or genres.intersection(movie["genres_list"]))
    ]
    return sorted(candidates, key=lambda movie: (scores.get(movie["movie_id"], 0), *popularity(movie)), reverse=True)[:limit]


def popularity(movie):
    return movie["rating_count"], movie["average_rating"], -movie["movie_id"]
