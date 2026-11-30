Filtered requests, 40 queries, 4799 movies.

Parser read the filters exactly right on 39/40 queries (98%).

| Method | Top-10 results meeting every filter |
|---|---|
| Hybrid search on the raw text | 12.5% |
| Smart search | 93.2% |

Parser disagreements:

- `claustrophobic space thriller rated at least 6.5`: read as `{'genres': ['Thriller'], 'rating_min': 6.5}`, labelled `{'genres': ['Science Fiction', 'Thriller'], 'rating_min': 6.5}`
