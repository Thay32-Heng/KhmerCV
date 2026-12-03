"""Tests for model_one.py — run with:  python -m unittest test_model.py"""

from __future__ import annotations

import unittest

import model_one as model


def cv_with(experiences, certificates=(), languages=()):
    profile = model.Profile(name="Test CV")
    for title, duties, start, end in experiences:
        profile.experiences.append(
            model.Experience(title=title, duties=duties, start=start, end=end)
        )
    profile.certificates = [model.Certificate(name=name) for name in certificates]
    profile.languages = [(name, level) for name, level in languages]
    return profile


WELDER = {
    "title": "Shipbuilding Welder",
    "company": "Test Yard",
    "summary": "Welding experience (FCAW/CO2). Willing to learn basic Korean.",
    "responsibilities": "Training, test, departure.",
    "languages": ["Korean"],
}


class DateTests(unittest.TestCase):
    def test_years_from_range(self):
        item = model.Experience(start="2015", end="2025")
        self.assertEqual(item.years, 10)

    def test_present_counts_to_this_year(self):
        item = model.Experience(start=str(model.TODAY - 3), current=True)
        self.assertEqual(item.years, 3)

    def test_unstated_dates_are_zero_not_guessed(self):
        self.assertEqual(model.Experience(title="Driver").years, 0)


class EducationAnchorTests(unittest.TestCase):
    def test_school_heading_above_the_date_is_education(self):
        lines = ["KIRI SCHOOL", "PRIMARY SCHOOL", "2002 - 2008", "WAT SAMLANG"]
        self.assertTrue(model.is_education_anchor(lines, 2, lines[2]))

    def test_prose_that_mentions_a_school_is_not_education(self):
        lines = [
            "He completed primary education at Kok Pouy Primary School and",
            "secondary studies at Kok Pouy High School. His work demonstrates",
            "2019–2026 | Senior Leader, Cambodia",
        ]
        self.assertFalse(model.is_education_anchor(lines, 2, lines[2]))


class PositionTests(unittest.TestCase):
    def test_phone_and_address_are_not_positions(self):
        self.assertFalse(model.usable_position("0976770804"))
        self.assertFalse(model.usable_position("Street 2008, Paprak Tboung"))
        self.assertFalse(model.usable_position("Cheung Chhnok Village, Tang"))
        self.assertTrue(model.usable_position("Professional Driver – Passenger Services"))


class ScoreTests(unittest.TestCase):
    def test_certificate_names_the_trade(self):
        profile = cv_with(
            [("Factory Worker", "press machines, lathe, welding", "2015", "2025")],
            certificates=["Certificate in Welding"],
            languages=[("Khmer", "Native"), ("Korean", "Intermediate")],
        )
        result = model.score_pair(profile, WELDER)
        self.assertEqual(result.fit, "Strong")
        self.assertEqual(result.role_points, 60)
        self.assertIn("Welding", result.training_held)

    def test_same_trade_higher_level_is_a_stretch(self):
        profile = cv_with([("Production Worker", "ran packing machines", "2019", "2026")])
        manager = {
            "title": "Production Engineer",
            "company": "X",
            "summary": "",
            "responsibilities": "",
            "languages": [],
        }
        self.assertEqual(model.score_pair(profile, manager).fit, "Stretch")

    def test_trade_only_in_the_summary_is_partial(self):
        profile = cv_with([("Worker", "assembled and welded parts", "2020", "2023")])
        job = {
            "title": "Opening 12",
            "company": "Y",
            "summary": "Welding work on steel frames",
            "responsibilities": "",
            "languages": [],
        }
        self.assertEqual(model.score_pair(profile, job).fit, "Partial")

    def test_no_shared_trade_scores_nothing(self):
        profile = cv_with([("Cashier", "handled money", "2020", "2023")])
        self.assertEqual(model.score_pair(profile, WELDER).percentage, 0)

    def test_five_positions_and_duplicates_collapse(self):
        profile = cv_with([("Factory Worker", "assembly production line", "2015", "2025")])
        jobs = [
            {"title": f"Production Worker {index}", "company": f"C{index}", "summary": "",
             "responsibilities": "", "languages": []}
            for index in range(8)
        ]
        jobs.append({"title": "Production Worker 0", "company": "C0", "summary": "",
                     "responsibilities": "", "languages": []})
        ranked = model.rank_matches(profile, jobs, top=5)
        self.assertEqual(len(ranked), 5)
        keys = {f"{item.job['title']}|{item.job['company']}" for item in ranked}
        self.assertEqual(len(keys), 5)


class ParseTests(unittest.TestCase):
    TEXT = """JANE DOE
Position applied for: Production Supervisor
Work Experience
2015–2020 | Production Worker
Operated packing machines and quality checks.
2020–2025 | Production Leader
Led a line of twelve staff.
Education
2010–2012 Hun Sen High School
Languages
Khmer: Native
English: Intermediate
Certificates
Certificate in Leadership 2021
"""

    def test_profile_fields(self):
        profile = model.parse_profile(self.TEXT, "jane.pdf")
        self.assertEqual(profile.name, "Jane Doe")
        self.assertEqual(profile.position, "Production Supervisor")
        self.assertEqual(len(profile.experiences), 2)
        self.assertEqual(profile.experiences[1].title, "Production Leader")
        self.assertEqual(profile.years_total, 10)
        self.assertIn(("English", "Intermediate"), profile.languages)
        self.assertTrue(any("Leadership" in item.name for item in profile.certificates))

    def test_unreadable_is_reported(self):
        profile = model.parse_profile("", "scan.pdf", ["no usable text (scanned image?)"])
        self.assertEqual(profile.experiences, [])
        self.assertTrue(profile.warnings)


if __name__ == "__main__":
    unittest.main()
