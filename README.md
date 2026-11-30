# 🎬 Movie Discovery API

### An AI-Powered Movie Discovery and Recommendation System

A production-deployed RESTful API built with **Python, Django REST Framework, PostgreSQL, and Natural Language Processing (NLP)**.

The application goes beyond traditional movie search by integrating semantic search, hybrid retrieval, mood-based discovery, and personalized recommendations. It combines backend engineering with practical AI model integration to provide intelligent movie discovery experiences.

**Live API:** https://movie-discovery-api-1.onrender.com/

**Interactive API Documentation:** https://movie-discovery-api-1.onrender.com/api/docs/

---

## Overview

The Movie Discovery API is a backend system designed to help users discover movies through both traditional filtering and AI-powered recommendations.

It integrates movie metadata from **The Movie Database (TMDB)** and uses pretrained language models to understand the meaning behind search queries and movie descriptions.

The project demonstrates how machine learning capabilities can be incorporated into a REST API while addressing practical deployment challenges such as database persistence, authentication, inference memory consumption, and production hosting.

## Key Features

### Movie Management
- Movie retrieval, creation, updating, and deletion
- Search by movie title and description
- Filtering by genre and language
- Sorting and pagination
- TMDB API integration for importing movie metadata
- Actor, director, and genre relationships

### Authentication and User Features
- JWT-based user authentication
- User registration and login
- Protected user profile endpoints
- Personal watchlists
- Movie ratings and reviews
- Watched-movie tracking
- Personalized movie recommendations

### AI-Powered Movie Discovery

**Semantic Search**

Uses the pretrained `all-MiniLM-L6-v2` Sentence Transformer model to represent text as 384-dimensional embeddings.

Movie embeddings are stored in a **pgvector** column with an **HNSW** index, so the nearest-neighbour search runs inside PostgreSQL instead of loading every vector into Python on each request.

**Natural Language Search**

Uses PostgreSQL full-text search (stemming, English stop words, title words weighted above plot words) on a generated, GIN-indexed `search_document` column.

**Hybrid Search**

Each retriever (pgvector and full-text search) returns its top 50 candidates from the database; both scores are then computed for every candidate and fused. Two ranking methods are available:

- `rrf` (default): Reciprocal Rank Fusion, which combines ranks instead of raw scores and needs no score calibration
- `weighted_sum`: 70% semantic similarity + 30% keyword relevance

Select one with `?ranking=weighted_sum`. The response reports the method and its parameters. RRF is the default because it measured better (see Search Quality below).

**Mood-Based Recommendations**

Converts supported user-selected moods into descriptive search queries and retrieves relevant movies using semantic similarity.

**Personalized Recommendations**

Generates content-based recommendations using a weighted representation of positively rated and watchlisted movies.

The system excludes movies the user has already rated, watched, or added to their watchlist.

## Technology Stack

| Category | Technologies |
|---|---|
| Programming Language | Python |
| Backend Framework | Django, Django REST Framework |
| Database | PostgreSQL |
| Authentication | JWT, SimpleJWT |
| External API | TMDB |
| AI Model | all-MiniLM-L6-v2 |
| AI Inference | ONNX Runtime |
| NLP | Sentence Transformers, NLTK, scikit-learn |
| Numerical Computing | NumPy |
| API Documentation | Swagger UI, drf-spectacular |
| Deployment | Render, Gunicorn, WhiteNoise |
| Testing | Django Test Framework, unittest.mock |
| Version Control | Git, GitHub |

## System Architecture

```text
Client / Postman / Swagger UI
              |
              v
       Django REST API
              |
       JWT Authentication
              |
       Application Services
              |
       +------+-------+
       |              |
       v              v
  PostgreSQL      AI Search Engine
       |              |
       |        +-----+------------+
       |        |                  |
       |   ONNX query embedding    |
       |        |                  |
       |   pgvector HNSW      Full-text search
       |   (top 50)           (GIN, top 50)
       |        |                  |
       |        +-----+------------+
       |              |
       |   Hybrid ranking (weighted sum or RRF)
       |              |
       +------+-------+
              |
              v
         JSON Response
```

Movie metadata is retrieved from TMDB and persisted in PostgreSQL.

Movie embeddings are generated offline with the same ONNX model and stored in a pgvector column. At request time, ONNX Runtime encodes the user query and PostgreSQL returns the nearest movies from the HNSW index. No PyTorch is needed anywhere, including embedding generation.

## AI Inference Optimization

An important engineering challenge encountered during deployment was the memory consumption of PyTorch-based inference.

The initial deployment exceeded the memory available on the hosting instance.

To address this, the application was optimized to:

1. Use a pretrained ONNX version of the sentence embedding model.
2. Run query inference through ONNX Runtime instead of loading PyTorch.
3. Store generated movie embeddings persistently in PostgreSQL.
4. Avoid regenerating movie embeddings for every search request.
5. Use lazy initialization to reduce unnecessary startup memory consumption.

The optimized semantic search implementation was successfully tested on the deployed API.

## Search Quality

Every search method is measured on 150 "known-item" queries over the 4,799 movie TMDB 5000 catalogue. Each query describes one film the way a person half-remembers it, without naming it ("heist inside people's dreams"), and we check where that film ranks. Methodology: [eval/README.md](eval/README.md).

| Method | Hit@1 | Hit@10 | MRR | p50 latency |
|---|---|---|---|---|
| Keyword, PostgreSQL full-text search | 21.3% | 46.7% | 0.293 | 6 ms |
| Keyword, previous char n-gram TF-IDF | 24.0% | 50.7% | 0.322 | 1,677 ms |
| Semantic, previous (all vectors in Python) | 28.0% | 58.7% | 0.393 | 454 ms |
| Semantic, pgvector HNSW | 28.0% | 58.7% | 0.394 | 51 ms |
| Hybrid, 70/30 weighted sum | 32.0% | 59.3% | 0.420 | 77 ms |
| **Hybrid, Reciprocal Rank Fusion** | **33.3%** | **66.7%** | **0.444** | 76 ms |

What the numbers say:

- **The HNSW index costs no accuracy** at this size and makes semantic search 9x faster.
- **Full-text search is about 280x faster** than rebuilding TF-IDF per request, for a small quality loss that hybrid ranking more than recovers.
- **Combining retrievers beats either alone**, and **RRF beats the weighted sum**: it finds 18 movies the weighted sum misses, against 7 the other way (paired sign test, p = 0.043). That is why RRF is the default.
- Vague, mood-based queries are the hard part (45% Hit@10 for the best method), which points at the next improvement: richer movie text (keywords, taglines) or a stronger embedding model.

Reproduce with `python manage.py evaluate_search`; full results in [eval/RESULTS.md](eval/RESULTS.md).

## Smart Search

`GET /api/movies/smart-search/?q=90s sci-fi under 2 hours with a twist ending`

Smart search reads a request the way a person means it. Genre, release years, runtime, original language and minimum rating become database filters; whatever is left ("twist ending") is ranked with hybrid search. When nothing is left, the filtered movies are ranked by vote-weighted rating. The response explains how the request was read:

```json
{
  "interpreted_as": "Science Fiction, released 1990-1999, at most 120 minutes, about \"twist ending\"",
  "filters": {"genres": ["Science Fiction"], "year_min": 1990, "year_max": 1999, "runtime_max": 120},
  "theme": "twist ending",
  "results": [...]
}
```

It understands decades ("90s", "the 1980s", "70s or 80s"), "before/after/since 2010", "recent", runtimes ("under 2 hours", "over two and a half hours", "90 minutes or less"), languages ("korean", "french-language", "bollywood"), ratings ("highly rated", "rated above 7.5") and genre slang ("rom-com", "sci-fi", "heist", "scary"). It is rule-based on purpose: every interpretation is predictable, unit-tested and free to run.

Measured on 40 hand-labelled filtered requests ([eval/filter_queries.jsonl](eval/filter_queries.jsonl)):

| | Top-10 results meeting every filter |
|---|---|
| Hybrid search on the raw text | 12.5% |
| **Smart search** | **93.2%** |

The parser reads 39 of the 40 requests exactly as labelled. Reproduce with `python manage.py evaluate_smart_search`.

## API Capabilities

| Feature | HTTP Methods |
|---|---|
| Movie collection | GET, POST |
| Individual movie | GET, PUT, PATCH, DELETE |
| User registration | POST |
| JWT login and refresh | POST |
| User profile | GET |
| Watchlist | GET, POST, DELETE |
| Reviews | GET, POST, PATCH, DELETE |
| Watched movies | GET, POST, DELETE |
| Semantic search | GET |
| Natural-language search | GET |
| Hybrid search | GET |
| Mood-based recommendations | GET |
| Personalized recommendations | GET |

For exact endpoint paths, request schemas, authentication requirements, and response formats, visit the [interactive Swagger documentation](https://movie-discovery-api-1.onrender.com/api/docs/).

### Semantic Search Example

**Request**

```http
GET /api/movies/semantic-search/?q=space
```

**Example Response Structure**

```json
{
  "query": "space",
  "count": 1,
  "search_type": "semantic",
  "results": [
    {
      "id": 35,
      "title": "Project Hail Mary",
      "overview": "Science teacher Ryland Grace wakes up on a spaceship...",
      "similarity_score": 0.3408
    }
  ]
}
```

### Smart Search Example

```http
GET /api/movies/smart-search/?q=korean%20revenge%20movie%20from%20the%202000s
```

Read as: original language Korean, released 2000-2009, about "revenge". Top results: Sympathy for Lady Vengeance, Oldboy.

### Hybrid Search Example

**Request**

```http
GET /api/movies/hybrid-search/?q=astronauts%20exploring%20distant%20planets
```

Hybrid search combines pgvector semantic similarity with PostgreSQL full-text keyword relevance. Add `&ranking=rrf` for Reciprocal Rank Fusion.

The API returns semantic, keyword, and combined ranking scores for each result.

## Local Installation

### Prerequisites

- Python 3.12
- PostgreSQL 15 or later with the [pgvector](https://github.com/pgvector/pgvector) extension available (`brew install pgvector`, or the `pgvector/pgvector` Docker image). Render PostgreSQL supports it.
- Git
- A TMDB API access token (optional: see the dataset option below)

### 1. Clone the repository

```bash
git clone https://github.com/AbdulazeezFathiu/movie-discovery-api.git
cd movie-discovery-api
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

On Windows:

```powershell
.\.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file in the project root.

```dotenv
DJANGO_SECRET_KEY=your_secret_key
DEBUG=True
ALLOWED_HOSTS=127.0.0.1,localhost

DB_NAME=your_database_name
DB_USER=your_database_user
DB_PASSWORD=your_database_password
DB_HOST=127.0.0.1
DB_PORT=5432

TMDB_ACCESS_TOKEN=your_tmdb_access_token
```

Keep this file private.

### 5. Apply migrations

```bash
python manage.py migrate
```

### 6. Import movies

From the TMDB API:

```bash
python manage.py import_movies --pages 2
```

Or load the public TMDB 5000 dataset (about 4,800 movies with genres, cast and directors, no API key needed). Download it as JSON lines from Hugging Face ([AiresPucrs/tmdb-5000-movies](https://huggingface.co/datasets/AiresPucrs/tmdb-5000-movies)), then:

```bash
python manage.py load_tmdb_dataset path/to/tmdb5000.jsonl
```

### 7. Generate movie embeddings

```bash
python manage.py generate_embeddings
```

Only new or changed movies are embedded. Use `--force` when embeddings need to be regenerated after changing the movie representation. Embedding the full 4,800 movie catalogue takes about 70 seconds on a laptop CPU.

### 8. Start the development server

```bash
python manage.py runserver --noreload
```

The API will be available at:

http://127.0.0.1:8000/

Swagger documentation:

http://127.0.0.1:8000/api/docs/

**Note:** ONNX semantic inference requires the compatible model and tokenizer files in the expected `onnx_model/` directory. The production build downloads these model assets during deployment.

## Authentication

Protected endpoints require a JWT access token.

**Login**

```http
POST /api/auth/login/
Content-Type: application/json
```

```json
{
  "username": "example_user",
  "password": "your_password"
}
```

Use the returned access token:

```http
Authorization: Bearer YOUR_ACCESS_TOKEN
```

Never commit real credentials or access tokens.

## Automated Testing

The application includes automated tests covering:

- JWT authentication
- Watchlist management
- Movie reviews
- Watched-movie tracking
- Natural-language search
- Semantic search
- Personalized recommendations
- Hybrid search

Run the complete test suite (needs PostgreSQL with pgvector):

```bash
python manage.py test
```

The suite also runs on every push with GitHub Actions, against PostgreSQL 16 with pgvector.

AI tests use controlled embeddings and mocked model inference to verify ranking behavior without repeatedly loading heavyweight ML models.

## Deployment

The application is deployed using Render.

Production configuration includes:

- Django served with Gunicorn
- Managed PostgreSQL
- Environment-based configuration
- WhiteNoise static file serving
- Swagger/OpenAPI documentation
- Offline movie embedding generation
- ONNX-based semantic inference

**Live API:** https://movie-discovery-api-1.onrender.com/

**API Documentation:** https://movie-discovery-api-1.onrender.com/api/docs/

Hosting resources may be limited, and services on free-tier infrastructure may experience cold starts or availability limitations.

## Engineering Challenges and Solutions

| Challenge | Solution |
|---|---|
| High AI inference memory usage | Replaced PyTorch inference with ONNX Runtime |
| Repeated embedding generation | Persisted movie embeddings in PostgreSQL |
| Semantic matching limitations | Implemented hybrid ranking (weighted sum and Reciprocal Rank Fusion) |
| Search cost grew with the catalogue | Moved vector search to pgvector (HNSW) and keyword search to indexed PostgreSQL full-text search |
| Unauthorized access | Added JWT authentication and endpoint permissions |
| API discoverability | Integrated Swagger/OpenAPI documentation |
| Regression prevention | Added automated API and recommendation tests |

## Future Improvements

- Movie metadata validation and duplicate detection
- Richer movie documents for embeddings (keywords, taglines) to lift vague-query recall
- Recommendation quality benchmarking
- Redis caching
- Background jobs for movie imports and embedding updates
- Monitoring and performance profiling

## Project Focus

This project demonstrates practical experience in:

**Backend Engineering**
- REST API design
- Relational data modeling
- Authentication and authorization
- Database integration
- Automated testing
- Production deployment

**Applied AI Engineering**
- Pretrained model integration
- Sentence embeddings
- Semantic similarity
- Hybrid information retrieval
- Content-based recommendation systems
- Memory-efficient AI inference

---

Built with Python, Django REST Framework, PostgreSQL, and ONNX Runtime.