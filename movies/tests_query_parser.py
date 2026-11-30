from django.test import SimpleTestCase

from movies.nlp.query_parser import parse_query


class QueryParserTests(SimpleTestCase):

    def test_decade_genre_runtime_and_theme(self):
        parsed = parse_query("90s sci-fi under 2 hours with a twist ending")

        self.assertEqual(parsed.genres, ["Science Fiction"])
        self.assertEqual((parsed.year_min, parsed.year_max), (1990, 1999))
        self.assertEqual(parsed.runtime_max, 120)
        self.assertEqual(parsed.theme, "twist ending")

    def test_decade_spellings(self):
        for text in ["1980s", "80s", "the 80's", "from the 80s"]:
            parsed = parse_query(f"comedy {text}")
            self.assertEqual(
                (parsed.year_min, parsed.year_max), (1980, 1989), text
            )

    def test_two_digit_decade_in_this_century(self):
        parsed = parse_query("2000s thriller")
        self.assertEqual((parsed.year_min, parsed.year_max), (2000, 2009))

    def test_decade_range(self):
        parsed = parse_query("space adventure from the 70s or 80s")
        self.assertEqual((parsed.year_min, parsed.year_max), (1970, 1989))

    def test_before_after_since(self):
        self.assertEqual(parse_query("war movie before 2000").year_max, 1999)
        self.assertEqual(parse_query("animated after 2010").year_min, 2011)
        self.assertEqual(parse_query("drama since 2010").year_min, 2010)

    def test_exact_year(self):
        parsed = parse_query("movies from 2012")
        self.assertEqual((parsed.year_min, parsed.year_max), (2012, 2012))

    def test_recent_is_relative_to_reference_year(self):
        parsed = parse_query("recent horror", reference_year=2017)
        self.assertEqual(parsed.year_min, 2010)
        self.assertIsNone(parsed.year_max)

    def test_new_york_is_not_recent(self):
        parsed = parse_query("rom-com set in new york")
        self.assertIsNone(parsed.year_min)
        self.assertEqual(parsed.theme, "new york")

    def test_runtime_phrases(self):
        self.assertEqual(parse_query("less than 90 minutes").runtime_max, 90)
        self.assertEqual(
            parse_query("over two and a half hours").runtime_min, 150
        )
        self.assertEqual(parse_query("1.5 hours or less").runtime_max, 90)
        self.assertEqual(parse_query("over 3 hours long").runtime_min, 180)

    def test_language(self):
        self.assertEqual(parse_query("korean thriller").language, "ko")
        self.assertEqual(
            parse_query("french-language drama").language, "fr"
        )
        self.assertEqual(parse_query("bollywood romance").language, "hi")

    def test_rating(self):
        self.assertEqual(parse_query("highly rated drama").rating_min, 7.0)
        self.assertEqual(parse_query("thriller rated above 7.5").rating_min, 7.5)
        self.assertEqual(parse_query("rated at least 6.5").rating_min, 6.5)

    def test_compound_genres(self):
        self.assertEqual(
            sorted(parse_query("rom-com").genres), ["Comedy", "Romance"]
        )
        self.assertEqual(
            sorted(parse_query("goofy heist comedy").genres),
            ["Comedy", "Crime"],
        )

    def test_family_secret_is_not_the_family_genre(self):
        parsed = parse_query("drama about a family secret")
        self.assertEqual(parsed.genres, ["Drama"])
        self.assertIn("family secret", parsed.theme)

    def test_plain_text_has_no_filters(self):
        parsed = parse_query("a man who keeps reliving the same day")
        self.assertFalse(parsed.has_filters)

    def test_explain(self):
        parsed = parse_query("90s sci-fi under 2 hours with a twist ending")
        self.assertEqual(
            parsed.explain(),
            'Science Fiction, released 1990-1999, at most 120 minutes, '
            'about "twist ending"',
        )
