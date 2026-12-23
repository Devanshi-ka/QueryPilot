import unittest

from backend.app.dataset_import import DatasetColumn
from backend.app.filter_intent import resolve_filter


class FilterIntentTests(unittest.TestCase):
    def setUp(self):
        self.columns = (
            DatasetColumn("Name", "col_1"),
            DatasetColumn("Age", "col_2"),
            DatasetColumn("City", "col_3"),
            DatasetColumn("Salary", "col_4"),
        )

    def test_detects_listing_intent(self):
        examples = (
            ("Show records where City is Ahmedabad.", 2, "Ahmedabad"),
            ("List people where Name is Rahul.", 0, "Rahul"),
        )
        for question, index, value in examples:
            with self.subTest(question=question):
                result = resolve_filter(question, self.columns)
                self.assertEqual(result.status, "supported")
                self.assertEqual(result.intent, "list")
                self.assertIs(result.column, self.columns[index])
                self.assertEqual(result.value, value)

    def test_detects_counting_intent(self):
        examples = (
            ("How many records have City set to Ahmedabad?", 2, "Ahmedabad"),
            ("Count records where Salary is 25000.", 3, "25000"),
        )
        for question, index, value in examples:
            with self.subTest(question=question):
                result = resolve_filter(question, self.columns)
                self.assertEqual(result.status, "supported")
                self.assertEqual(result.intent, "count")
                self.assertIs(result.column, self.columns[index])
                self.assertEqual(result.value, value)

    def test_prefers_exact_then_case_insensitive_header(self):
        columns = (DatasetColumn("Home City", "col_1"), DatasetColumn("Home_City", "col_2"))
        for header, index in (("Home City", 0), ("Home_City", 1), ("home_city", 1)):
            with self.subTest(header=header):
                result = resolve_filter(f"Show rows where {header} is Ahmedabad", columns)
                self.assertEqual(result.status, "supported")
                self.assertIs(result.column, columns[index])

    def test_accepts_case_whitespace_and_simple_formatting_variations(self):
        column = DatasetColumn("Home City", "col_1")
        for header in (" HOME CITY ", "home   city", "home_city", '" home-city "'):
            with self.subTest(header=header):
                result = resolve_filter(f"  LiST  rows  WHERE {header}  IS  Ahmedabad  ", (column,))
                self.assertEqual(result.status, "supported")
                self.assertIs(result.column, column)

    def test_preserves_filter_values_as_text(self):
        examples = (
            ("00123.", "00123"),
            ("New  Delhi?", "New  Delhi"),
            ("O'Neil", "O'Neil"),
            ('"  Research and Development!  ".', "  Research and Development!  "),
            ("'St. Louis.'", "St. Louis."),
        )
        for literal, expected in examples:
            with self.subTest(literal=literal):
                result = resolve_filter(f"Show records where Name is {literal}", self.columns)
                self.assertEqual(result.status, "supported")
                self.assertEqual(result.value, expected)

    def test_rejects_unsupported_comparisons_and_text_operations(self):
        values = (
            "over 40", "below 20", "above 20", "greater than 20", "less than 20",
            "greater than or equal to 2.5", "less than or equal to 20",
            "between 20 and 40", "starts with A", "ends with A", "contains med",
        )
        for value in values:
            with self.subTest(value=value):
                result = resolve_filter(f"Show records where Age is {value}.", self.columns)
                self.assertEqual(result.status, "unsupported")
                self.assertEqual(result.reason, "unsupported_question")

    def test_rejects_trailing_instructions(self):
        values = (
            "Ahmedabad, sorted by age.",
            "Ahmedabad order by age.",
            "Ahmedabad ascending.",
            "Ahmedabad, descending by age.",
            "Ahmedabad. Show the first 10 rows.",
            '"Ahmedabad", sorted by age.',
        )
        for value in values:
            with self.subTest(value=value):
                result = resolve_filter(f"Show records where City is {value}", self.columns)
                self.assertEqual(result.status, "unsupported")

    def test_requires_quotes_for_additional_comparison_expressions(self):
        values = (
            "no more than 40", "no less than 40", "at least 40", "at most 40",
            "approximately 40", "around 40", "around forty", "about -2.5", "40+",
            "greater than or equal to 40", "less than or equal to 40",
            ">= 40", "<= 40", "> = 40", "≥ 40", "≤ 40", "> 40", "< 40",
        )
        for value in values:
            with self.subTest(value=value):
                unquoted = resolve_filter(f"Count records where Age is {value}.", self.columns)
                self.assertEqual(unquoted.status, "unsupported")
                self.assertEqual(unquoted.reason, "unsupported_question")
                quoted = resolve_filter(f'Count records where Age is "{value}".', self.columns)
                self.assertEqual(quoted.status, "supported")
                self.assertIs(quoted.column, self.columns[1])
                self.assertEqual(quoted.value, value)

    def test_requires_quotes_for_additional_trailing_instructions(self):
        values = (
            "Ahmedabad, then show the first 10 rows",
            "Ahmedabad, newest first",
            "Ahmedabad, oldest first",
            "Ahmedabad, limit 10",
            "Ahmedabad, show only 5 results",
        )
        for value in values:
            with self.subTest(value=value):
                unquoted = resolve_filter(f"Show records where City is {value}.", self.columns)
                self.assertEqual(unquoted.status, "unsupported")
                quoted = resolve_filter(f"Show records where City is “{value}”.", self.columns)
                self.assertEqual(quoted.status, "supported")
                self.assertIs(quoted.column, self.columns[2])
                self.assertEqual(quoted.value, value)

    def test_preserves_bare_values_without_an_instruction_or_numeric_qualifier(self):
        for value in ("Around the World", "Around City", "C++", "New Delhi, India", "Newest First"):
            with self.subTest(value=value):
                result = resolve_filter(f"Show records where Name is {value}.", self.columns)
                self.assertEqual(result.status, "supported")
                self.assertEqual(result.value, value)

    def test_requires_quotes_for_comparisons_with_parentheses_or_hyphens(self):
        values = (
            "(>= 40)", "(≤ 40)", "(> 40)", "(less than 30)",
            "greater-than 40", "less-than 30", "  [  GrEaTeR-THAN  40  ]",
        )
        for value in values:
            with self.subTest(value=value):
                unquoted = resolve_filter(f"CoUnT  RECORDS  where Age  is {value}.", self.columns)
                self.assertEqual(unquoted.status, "unsupported")
                self.assertEqual(unquoted.reason, "unsupported_question")
                quoted = resolve_filter(f'CoUnT  RECORDS  where Age  is "{value}".', self.columns)
                self.assertEqual(quoted.status, "supported")
                self.assertIs(quoted.column, self.columns[1])
                self.assertEqual(quoted.value, value)

    def test_requires_quotes_for_comparisons_after_unicode_whitespace(self):
        values = ("( >= 40)", "(\t>= 40)", "(\u00a0>= 40)", "(\u202f>= 40)", "[ (\u202f≤ 40) ]")
        for value in values:
            with self.subTest(value=value):
                unquoted = resolve_filter(f"Count records where Age is {value}.", self.columns)
                self.assertEqual(unquoted.status, "unsupported")
                self.assertEqual(unquoted.reason, "unsupported_question")
                self.assertIsNone(unquoted.column)
                self.assertIsNone(unquoted.value)
                quoted = resolve_filter(f'Count records where Age is "{value}".', self.columns)
                self.assertEqual(quoted.status, "supported")
                self.assertEqual(quoted.intent, "count")
                self.assertIs(quoted.column, self.columns[1])
                self.assertEqual(quoted.value, value)

    def test_requires_quotes_for_sort_and_row_selection_clauses(self):
        values = (
            "Ahmedabad sorted alphabetically",
            "Ahmedabad, SoRt  Alphabetically",
            "Ahmedabad then show the first 10 rows",
            "Ahmedabad, take the first ten",
            "Ahmedabad first ten",
            "Ahmedabad newest first",
            "Ahmedabad (oldest first)",
            "Ahmedabad ascending",
            "Ahmedabad; descending",
            "Ahmedabad OrDeR  bY City",
            "Ahmedabad: limit 10",
            "Ahmedabad limit to ten",
            "Ahmedabad limit 10 rows",
        )
        for value in values:
            with self.subTest(value=value):
                unquoted = resolve_filter(f"Show records where City is {value}.", self.columns)
                self.assertEqual(unquoted.status, "unsupported")
                self.assertEqual(unquoted.reason, "unsupported_question")
                quoted = resolve_filter(f"Show records where City is ‘{value}’.", self.columns)
                self.assertEqual(quoted.status, "supported")
                self.assertEqual(quoted.value, value)

    def test_requires_quotes_for_separate_pagination_and_alphabetical_order_clauses(self):
        values = (
            "Ahmedabad, page 2",
            "Ahmedabad; skip 10 rows",
            "Ahmedabad, offset 20",
            "Ahmedabad (limit 10)",
            "Ahmedabad—limit 10",
            "Ahmedabad, in alphabetical order",
            "Ahmedabad,   PaGe  Two",
            "Ahmedabad ( SKIP ten rows )",
            "Ahmedabad — OfFsEt twenty-one",
            "Ahmedabad; In  Alphabetical  Order",
            "Ahmedabad [limit 10]",
            "Ahmedabad – limit 10",
            "Ahmedabad—next page",
            "Ahmedabad; sort A to Z",
            "Ahmedabad [ previous page ]",
            "Ahmedabad – SORT Z to A",
        )
        for value in values:
            with self.subTest(value=value):
                unquoted = resolve_filter(f"Show records where City is {value}.", self.columns)
                self.assertEqual(unquoted.status, "unsupported")
                self.assertEqual(unquoted.reason, "unsupported_question")
                self.assertIsNone(unquoted.column)
                self.assertIsNone(unquoted.value)
                quoted = resolve_filter(f"Show records where City is “{value}”.", self.columns)
                self.assertEqual(quoted.status, "supported")
                self.assertEqual(quoted.intent, "list")
                self.assertIs(quoted.column, self.columns[2])
                self.assertEqual(quoted.value, value)

    def test_requires_quotes_for_numeric_comparison_suffixes(self):
        values = (
            "40 +", "40+ years", "(40+)", "40 plus", "40 or more",
            "[ 40 + ]", "40+, please", "40+years", "40 PLUS years", "(40 OR  MORE)",
            "40 years minimum", "40 YEARS  MAXIMUM", "(40 months minimum)",
            "40 years at least", "40 days or more",
        )
        for value in values:
            with self.subTest(value=value):
                unquoted = resolve_filter(f"Count records where Age is {value}.", self.columns)
                self.assertEqual(unquoted.status, "unsupported")
                self.assertEqual(unquoted.reason, "unsupported_question")
                self.assertIsNone(unquoted.column)
                self.assertIsNone(unquoted.value)
                quoted = resolve_filter(f'Count records where Age is "{value}".', self.columns)
                self.assertEqual(quoted.status, "supported")
                self.assertEqual(quoted.intent, "count")
                self.assertIs(quoted.column, self.columns[1])
                self.assertEqual(quoted.value, value)

    def test_accepts_ordinary_values_with_instruction_words(self):
        values = (
            "Speed Limit 10", "Market, Order Desk", "Purchase Order 123",
            "First National Bank", "Sorted Goods", "Newest Products", "Limit Avenue",
            "The First Sorted Collection", "Greater Goods, Ltd.", "Page Two Press",
            "Skip 10 Games", "Offset 20 Print Shop", "40+X",
            "Market – Order Desk", "Page Design, Offset Printing",
            "Next Page Books", "Sorted Goods [Warehouse 10]", "A to Z Market",
            "40 Years of Service",
        )
        for value in values:
            with self.subTest(value=value):
                result = resolve_filter(f"Show records where Name is {value}.", self.columns)
                self.assertEqual(result.status, "supported")
                self.assertEqual(result.intent, "list")
                self.assertIs(result.column, self.columns[0])
                self.assertEqual(result.value, value)

    def test_preserves_literal_punctuation(self):
        examples = (
            ("Washington, D.C.", "Washington, D.C."),
            ("Washington, D.C.?", "Washington, D.C."),
            ("St. John's, NL.", "St. John's, NL"),
            ("O’Neil", "O’Neil"),
            ('"Dept.!"?', "Dept.!"),
            ('"Company ""Short"" Name".', 'Company "Short" Name'),
        )
        for literal, expected in examples:
            with self.subTest(literal=literal):
                result = resolve_filter(f"Show records where City is {literal}", self.columns)
                self.assertEqual(result.status, "supported")
                self.assertEqual(result.value, expected)

    def test_recognizes_curly_quotes_and_preserves_literal_content(self):
        examples = (
            ("“Ahmedabad”.", "Ahmedabad"),
            ("‘  St. Louis.  ’?", "  St. Louis.  "),
            ("“below 20”", "below 20"),
            ("‘Research and Development’", "Research and Development"),
            ("“Current is Yes”", "Current is Yes"),
        )
        for literal, expected in examples:
            with self.subTest(literal=literal):
                result = resolve_filter(f"Show records where City is {literal}", self.columns)
                self.assertEqual(result.status, "supported")
                self.assertEqual(result.value, expected)

    def test_preserves_internal_apostrophes_with_or_without_outer_quotes(self):
        examples = (
            ("‘O’Neil’", "O’Neil"),
            ('"O’Neil"', "O’Neil"),
            ("O’Neil", "O’Neil"),
            ("'O'Neil'", "O'Neil"),
            ("'O''Neil'", "O'Neil"),
            ("O'Neil", "O'Neil"),
            ('"Ahmedabad\'"', "Ahmedabad'"),
        )
        for literal, expected in examples:
            with self.subTest(literal=literal):
                result = resolve_filter(f"Show records where Name is {literal}.", self.columns)
                self.assertEqual(result.status, "supported")
                self.assertEqual(result.value, expected)

    def test_rejects_unmatched_value_quotes(self):
        for literal in ("Ahmedabad'", "Ahmedabad’", "'Ahmedabad", "‘O’Neil", "‘Ahmedabad'", 'Ahmedabad"'):
            with self.subTest(literal=literal):
                result = resolve_filter(f"Show records where Name is {literal}.", self.columns)
                self.assertEqual(result.status, "unsupported")
                self.assertIsNone(result.value)

    def test_resolves_headers_that_contain_grammar_keywords(self):
        cases = (
            ("Status is Current", "Show records where Status is Current is Yes.", "list"),
            ("Status set to Current", "How many records have Status set to Current set to Yes?", "count"),
            ("Status is", "Show records where Status is is Yes.", "list"),
        )
        for label, question, intent in cases:
            with self.subTest(question=question):
                column = DatasetColumn(label, "col_1")
                result = resolve_filter(question, (column,))
                self.assertEqual(result.status, "supported")
                self.assertEqual(result.intent, intent)
                self.assertIs(result.column, column)
                self.assertEqual(result.value, "Yes")

    def test_reports_ambiguity_when_two_header_value_splits_match(self):
        cases = (
            ("Status is Current", "Show records where Status is Current is Yes."),
            ("Status set to Current", "How many records have Status set to Current set to Yes?"),
        )
        for label, question in cases:
            with self.subTest(question=question):
                columns = (DatasetColumn("Status", "col_1"), DatasetColumn(label, "col_2"))
                result = resolve_filter(question, columns)
                self.assertEqual(result.status, "ambiguous_column")
                self.assertEqual(result.candidates, ("Status", label))
                self.assertIsNone(result.column)
                self.assertIsNone(result.value)

    def test_explicit_quotes_disambiguate_the_header_or_value(self):
        columns = (DatasetColumn("Status", "col_1"), DatasetColumn("Status is Current", "col_2"))
        cases = (
            ('Show records where "Status is Current" is Yes.', columns[1], "Yes"),
            ('Show records where Status is "Current is Yes".', columns[0], "Current is Yes"),
            ("Show records where Status is Current is ‘Yes’.", columns[1], "Yes"),
        )
        for question, column, value in cases:
            with self.subTest(question=question):
                result = resolve_filter(question, columns)
                self.assertEqual(result.status, "supported")
                self.assertIs(result.column, column)
                self.assertEqual(result.value, value)

    def test_accepts_doubled_double_quotes_inside_a_quoted_header(self):
        column = DatasetColumn('Company "Short" Name', "col_1")
        result = resolve_filter('Show records where "Company ""Short"" Name" is HQ.', (column,))
        self.assertEqual(result.status, "supported")
        self.assertIs(result.column, column)
        self.assertEqual(result.value, "HQ")

        result = resolve_filter('Show records where "Company "Short" Name" is HQ.', (column,))
        self.assertEqual(result.status, "unsupported")
        self.assertIsNone(result.column)

    def test_reports_ambiguous_original_headers_without_selecting_a_column(self):
        columns = (DatasetColumn("Home City", "col_1"), DatasetColumn("Home_City", "col_2"))
        result = resolve_filter("Count records where home-city is Ahmedabad", columns)
        self.assertEqual(result.status, "ambiguous_column")
        self.assertEqual(result.intent, "count")
        self.assertEqual(result.candidates, ("Home City", "Home_City"))
        self.assertEqual(result.value, "Ahmedabad")
        self.assertIsNone(result.column)

    def test_rejects_unknown_headers_and_unmapped_internal_names(self):
        for header in ("Country", "col_3"):
            with self.subTest(header=header):
                result = resolve_filter(f"Show records where {header} is Ahmedabad", self.columns)
                self.assertEqual(result.status, "unsupported")
                self.assertEqual(result.reason, "unknown_column")
                self.assertIsNone(result.column)

    def test_rejects_questions_outside_the_single_value_grammar(self):
        examples = (
            "Show the average Salary.",
            "Show records where Salary is greater than 25000.",
            "Show records where City is not Ahmedabad.",
            "Show records where City is Ahmedabad or Surat.",
            "Show records where City is Ahmedabad and Age is 40.",
        )
        for question in examples:
            with self.subTest(question=question):
                result = resolve_filter(question, self.columns)
                self.assertEqual(result.status, "unsupported")
                self.assertEqual(result.reason, "unsupported_question")
                self.assertIsNone(result.column)

    def test_rejects_empty_or_malformed_questions(self):
        examples = (
            "", "   ", "Show records where", "Show records where City is .",
            'Show records where City is "".', 'Show records where City is "Ahmedabad.',
            "Show records where City is “Ahmedabad'.", "Show records where City is ‘Ahmedabad.",
            "Show records\nwhere City is Ahmedabad.", "x" * 501,
        )
        for question in examples:
            with self.subTest(question=question):
                result = resolve_filter(question, self.columns)
                self.assertEqual(result.status, "unsupported")
                self.assertEqual(result.reason, "unsupported_question")


if __name__ == "__main__":
    unittest.main()
