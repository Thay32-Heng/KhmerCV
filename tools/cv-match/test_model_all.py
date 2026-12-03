"""Tests for model_all.py — run with:  python -m unittest test_model_all.py"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import model_all as model
from openpyxl import load_workbook


def profile_with(experiences, certificates=(), languages=(), name="Test CV"):
    profile = model.Profile(name=name)
    for title, duties, start, end in experiences:
        profile.experiences.append(
            model.Experience(title=title, duties=duties, start=start, end=end)
        )
    profile.certificates = [model.Certificate(name=item) for item in certificates]
    profile.languages = [(language, level) for language, level in languages]
    return profile


def job(title, summary="", responsibilities="", languages=(), company="Test Co"):
    return {
        "title": title,
        "company": company,
        "summary": summary,
        "responsibilities": responsibilities,
        "languages": list(languages),
    }


class AppliedForIsNotExperience(unittest.TestCase):
    TEXT = """JANE DOE
Position applied for: Professional Driver
Skills
I have driven trucks for many years on long routes.
"""

    def test_position_line_does_not_become_a_job_title(self):
        profile = model.parse_profile(self.TEXT, "jane.pdf")
        self.assertEqual(profile.position, "Professional Driver")
        titles = [item.title for item in profile.experiences]
        self.assertNotIn("Professional Driver", titles)
        self.assertTrue(all(item.start == "" for item in profile.experiences))

    def test_no_dates_never_scores_strong_on_the_applied_for_job(self):
        profile = model.parse_profile(self.TEXT, "jane.pdf")
        result = model.score_pair(profile, job("Truck Driver"))
        self.assertLessEqual(result.role_points, 35)
        self.assertNotEqual(result.fit, "Strong")
        self.assertNotEqual(result.percentage, 60)


class Names(unittest.TestCase):
    def test_cv_and_resume_suffixes_are_not_part_of_the_name(self):
        self.assertEqual(model.find_name([], "Chheng Sokhov_CV.pdf"), "Chheng Sokhov")
        self.assertEqual(model.find_name([], "CV_CHEN KONG.pdf"), "Chen Kong")
        self.assertEqual(model.find_name([], "76.Chan_Sokrith.pdf"), "Chan Sokrith")
        self.assertEqual(model.find_name([], "100.SRIN LUNDY.pdf"), "Srin Lundy")


class SectionBoundaries(unittest.TestCase):
    TEXT = """Work Experience
2015-2020 | Production Worker
Operated packing machines and quality checks.
Education
2010-2012 Royal University of Phnom Penh
Bachelor of Science
"""

    def test_a_heading_below_a_job_is_the_next_section(self):
        profile = model.parse_profile(self.TEXT, "jane.pdf")
        titles = [item.title for item in profile.experiences]
        self.assertIn("Production Worker", titles)
        self.assertEqual(len(profile.experiences), 1)
        self.assertEqual(profile.years_total, 5)

    def test_an_employer_above_the_dates_is_not_a_job_title(self):
        text = "Work Experience\nHyundai Steel\n2015-2020\nOperated press machines.\n"
        profile = model.parse_profile(text, "kim.pdf")
        self.assertNotIn("Hyundai Steel", [item.title for item in profile.experiences])

    def test_a_school_name_beyond_a_content_line_does_not_mark_a_job_as_study(self):
        # Two-column CVs bunch headings; a school name 4 lines up must not win.
        text = (
            "Role: Automotive Bolt Manufacturer.\n"
            "Duties: Operated machinery to manufacture bolts and fasteners.\n"
            "fasteners.\n"
            "2022 - 2026: Part-Time Garment Industry Specialist\n"
            "Supported garment operations.\n"
            "Phnom Secondary School.\n"
        )
        profile = model.parse_profile(text, "sovan.pdf")
        self.assertIn("Part-Time Garment Industry Specialist", [e.title for e in profile.experiences])
        self.assertEqual(profile.years_total, 4)

    def test_an_applied_for_line_is_never_a_title_even_from_the_fallback(self):
        text = "2015-2020\nPosition applied for: Welder\nAssembled parts on the line.\n"
        profile = model.parse_profile(text, "x.pdf")
        self.assertNotIn("Position applied for: Welder", [e.title for e in profile.experiences])

    def test_a_trade_title_without_a_manager_word_is_kept(self):
        text = "Steel Fixer - Construction Company, South Korea\n2015-2020\n"
        profile = model.parse_profile(text, "pan.pdf")
        self.assertEqual(profile.experiences[0].title, "Steel Fixer - Construction Company, South Korea")
        self.assertEqual(profile.years_total, 5)

    def test_a_numeric_file_name_still_labels_the_cv(self):
        self.assertEqual(model.find_name([], "29.pdf"), "29")


class TradeVocabulary(unittest.TestCase):
    def test_mechanical_is_not_automotive(self):
        self.assertNotIn("automotive", model.training_in("Mechanical Fitter Course"))
        self.assertIn("automotive", model.training_in("Certificate in Automotive Repair"))

    def test_excellence_is_not_excel(self):
        self.assertEqual(model.training_in("Excellence in Mathematics Award"), [])
        self.assertIn("computer", model.training_in("Microsoft Excel"))

    def test_plurals_and_inflections_still_match(self):
        self.assertIn("hvac", model.families_in("Air-Conditioner Installation Technician"))
        self.assertIn("qc", model.families_in("checked defects on the line"))
        self.assertIn("automotive", model.families_in("serviced two vehicles"))
        self.assertIn("computer", model.training_in("Computer Skills"))

    def test_an_officer_title_is_admin_but_office_does_not_match_officer(self):
        self.assertIn("admin", model.families_in("Credit Officer"))
        self.assertIn("admin", model.families_in("Administrative Officer"))
        self.assertIn("admin", model.families_in("office work"))
        self.assertIn("security", model.families_in("Safety Officer"))

    def test_welding_still_matches_welder_and_welding(self):
        self.assertIn("welding", model.training_in("Certificate in Welding"))
        self.assertIn("welding", model.families_in("Shipbuilding Welder"))


class RoleScoring(unittest.TestCase):
    def test_certificate_without_the_job_title_is_good(self):
        profile = profile_with(
            [("Cashier", "handled money", "2015", "2025")],
            certificates=["Certificate in Welding"],
        )
        result = model.score_pair(profile, job("Welder"))
        self.assertEqual(result.role_points, 55)
        self.assertEqual(result.fit, "Good")
        self.assertIn("certificate", result.role_label.lower())

    def test_two_trades_in_one_advert_are_both_tried(self):
        profile = profile_with([("Warehouse Supervisor", "stock counts", "2015", "2025")])
        result = model.score_pair(profile, job("Workshop & Warehouse Manager"))
        self.assertEqual(result.role_points, 60)
        self.assertEqual(result.family, "Warehouse & logistics")

    def test_fit_ordering_beats_a_bigger_percentage(self):
        strong = model.Match({}, 60, "Strong", 60, 0, "", 5, [], [], "Driving", 2)
        partial = model.Match({}, 70, "Partial", 35, 20, "", 5, [], [], "Driving", 0)
        self.assertEqual(sorted([partial, strong], key=model._order)[0].fit, "Strong")

    def test_an_age_limit_is_not_a_years_requirement(self):
        self.assertEqual(model.required_years(job("Driver", "Age: 18 - 45 years old")), 0)
        self.assertEqual(model.required_years(job("Driver", "Age: 18-45 years old")), 0)
        self.assertEqual(model.required_years(job("Driver", "18+ years old")), 0)
        self.assertEqual(model.required_years(job("Driver", "No experience required")), 0)

    def test_a_real_requirement_is_read(self):
        self.assertEqual(model.required_years(job("Driver", "Minimum 3 years experience")), 3)
        self.assertEqual(model.required_years(job("Driver", "3+ years of experience")), 3)
        self.assertEqual(model.required_years(job("Driver", "Minimum 2 years")), 2)
        self.assertEqual(model.required_years(job("Driver", "At least 3-year experience in sales")), 3)
        self.assertEqual(model.required_years(job("Driver", "Minimum 3 years experiences")), 3)
        self.assertEqual(model.required_years(job("Driver", "1-2 years in sales")), 1)

    def test_spelled_numbers_and_apostrophes_are_read(self):
        self.assertEqual(model.required_years(job("Driver", "At least three years")), 3)
        self.assertEqual(model.required_years(job("Driver", "At least one year")), 1)
        self.assertEqual(model.required_years(job("Driver", "5 years\u2019 experience")), 5)
        self.assertEqual(model.required_years(job("Driver", "Experience: 2 years")), 2)

    def test_a_range_uses_its_lower_bound(self):
        self.assertEqual(model.required_years(job("Driver", "Minimum 5-8 years")), 5)
        self.assertEqual(model.required_years(job("Driver", "10-15 years of experience")), 10)

    def test_a_wish_to_learn_a_language_is_not_training(self):
        profile = profile_with(
            [("Shipbuilding Welder", "FCAW welding", "2015", "2025")],
            certificates=["Korean Language Level 2"],
        )
        result = model.score_pair(
            profile, job("SHIPBUILDING WELDER", "Willing to learn basic Korean.")
        )
        self.assertEqual(result.training_points, 0)

    def test_top_is_capped_and_duplicates_collapse(self):
        profile = profile_with([("Production Worker", "assembly line", "2015", "2025")])
        jobs = [job(f"Production Worker {index}", company=f"C{index}") for index in range(9)]
        jobs.append(job("Production Worker 0", company="C0"))
        ranked = model.rank_matches(profile, jobs, top=5)
        self.assertEqual(len(ranked), 5)
        self.assertEqual(len({f"{i.job['title']}|{i.job['company']}" for i in ranked}), 5)
        self.assertLessEqual(len(model.rank_matches(profile, jobs, top=99)), 9)


class WorkbookSafety(unittest.TestCase):
    def test_control_characters_are_removed(self):
        self.assertEqual(model.safe_cell("School\x0cName"), "School Name")

    def test_a_leading_equals_is_not_a_live_formula(self):
        self.assertTrue(model.safe_cell("=cmd|'/c calc'!A1").startswith("'="))
        self.assertTrue(model.safe_cell("@SUM(A1)").startswith("'@"))

    def test_numbers_are_not_quoted(self):
        self.assertEqual(model.cell_value(42), 42)
        self.assertEqual(model.cell_value(0.81), 0.81)

    def test_sheet_names_respect_excel_limits(self):
        used: set[str] = set()
        long_name = "A" * 40 + "/[bad]:*?\\name"
        title = model.safe_title(long_name, used)
        self.assertLessEqual(len(title), 31)
        self.assertFalse(set(title) & set('[]:*?/\\'))
        self.assertEqual(model.safe_title(title, used), title[: 31 - len(" (2)")] + " (2)")

    def test_khmer_sheet_name_is_kept(self):
        self.assertEqual(model.safe_title("ក្រៀម ចាន់ធា", set()), "ក្រៀម ចាន់ធា")


class Discovery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "Hout Sokleng").mkdir()
        (self.root / "Thai Komphaknika").mkdir()
        (self.root / "Empty folder").mkdir()
        for name in ("a.pdf", "b.pdf"):
            (self.root / "Hout Sokleng" / name).write_bytes(b"%PDF-1.4")
        (self.root / "Thai Komphaknika" / "c.pdf").write_bytes(b"%PDF-1.4")

    def tearDown(self):
        self.tmp.cleanup()

    def test_one_group_per_volunteer_folder(self):
        groups = model.discover(self.root)
        self.assertEqual([group.label for group in groups], ["Hout Sokleng", "Thai Komphaknika"])
        self.assertEqual(len(groups[0].pdfs), 2)

    def test_per_cv_gives_one_group_per_pdf(self):
        groups = model.discover(self.root, per_cv=True)
        self.assertEqual(len(groups), 3)
        self.assertTrue(all(len(group.pdfs) == 1 for group in groups))

    def test_loose_pdfs_in_a_flat_folder_are_one_group(self):
        flat = self.root / "flat"
        flat.mkdir()
        (flat / "x.pdf").write_bytes(b"%PDF-1.4")
        groups = model.discover(flat)
        self.assertEqual([group.label for group in groups], ["flat"])

    def test_empty_folder_finds_nothing(self):
        empty = self.root / "nothing"
        empty.mkdir()
        self.assertEqual(model.discover(empty), [])


class WorkbookOutput(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "out.xlsx"
        self.profile = profile_with(
            [("Shipbuilding Welder", "FCAW welding", "2015", "2025")],
            certificates=["Certificate in Welding"],
            name="=Weird\x0cName",
        )
        self.profile.position = "Shipbuilding Welder"
        self.groups = [
            model.Group(
                label="Srin Lundy",
                profiles=[self.profile],
                matches=[(self.profile, [model.score_pair(self.profile, job("Welder"))])],
            ),
            model.Group(label="Thai Komphaknika", profiles=[], matches=[]),
        ]

    def tearDown(self):
        self.tmp.cleanup()

    def test_one_sheet_per_volunteer_plus_the_audit_sheets(self):
        titles = model.build_workbook_all(self.groups, [], self.out)
        book = load_workbook(self.out)
        self.assertEqual(titles[:2], ["Srin Lundy", "Thai Komphaknika"])
        self.assertEqual(
            book.sheetnames,
            ["Srin Lundy", "Thai Komphaknika", "Profiles", "Unreadable", "How it scores"],
        )

    def test_volunteer_sheet_carries_the_match_table(self):
        model.build_workbook_all(self.groups, [], self.out)
        sheet = load_workbook(self.out)["Srin Lundy"]
        self.assertEqual(sheet.cell(row=5, column=1).value, "CV")
        self.assertEqual(sheet.cell(row=5, column=6).value, "FIT")
        self.assertEqual(sheet.cell(row=6, column=6).value, "Strong")
        self.assertEqual(sheet.cell(row=1, column=1).value, "Srin Lundy")
        self.assertTrue(str(sheet.cell(row=2, column=1).value).startswith("Position applied for"))

    def test_readable_cv_with_no_match_still_gets_a_row(self):
        empty = profile_with([("Cashier", "handled money", "2015", "2025")], name="Nora")
        groups = [model.Group(label="Nora", profiles=[empty], matches=[(empty, [])])]
        model.build_workbook_all(groups, [], self.out)
        sheet = load_workbook(self.out)["Nora"]
        self.assertEqual(sheet.cell(row=6, column=6).value, "No evidence")
        self.assertIn("no matching position", str(sheet.cell(row=6, column=3).value))

    def test_a_volunteer_with_no_readable_cv_still_tells_the_story(self):
        bad = model.Profile(source="/tmp/Sok Dara.pdf", name="Sok Dara",
                            warnings=["no usable text (scanned image?)"])
        groups = [model.Group(label="Sok Dara", pdfs=[Path("/tmp/Sok Dara.pdf")],
                              profiles=[], matches=[], unreadable=[bad])]
        model.build_workbook_all(groups, [bad], self.out)
        sheet = load_workbook(self.out)["Sok Dara"]
        self.assertIn("1 CV", str(sheet.cell(row=2, column=1).value))
        self.assertIn("unreadable", str(sheet.cell(row=3, column=1).value))

    def test_control_character_in_a_sheet_name_does_not_kill_the_save(self):
        groups = [model.Group(label="Bad\x01Name", pdfs=[], profiles=[], matches=[])]
        model.build_workbook_all(groups, [], self.out)
        self.assertIn("Bad Name", load_workbook(self.out).sheetnames)

    def test_unreadable_sheet_exists_even_when_empty(self):
        model.build_workbook_all(self.groups, [], self.out)
        sheet = load_workbook(self.out)["Unreadable"]
        self.assertEqual(sheet.cell(row=2, column=1).value, "— none —")

    def test_control_character_in_a_name_does_not_kill_the_save(self):
        model.build_workbook_all(self.groups, [], self.out)
        self.assertTrue(self.out.exists())

    def test_summary_sheet_goes_first_when_asked(self):
        titles = model.build_workbook_all(self.groups, [], self.out, summary=True)
        self.assertEqual(titles[0], "Summary")
        book = load_workbook(self.out)
        self.assertEqual(book.sheetnames[0], "Summary")
        self.assertEqual(book["Summary"].cell(row=2, column=1).value, "Srin Lundy")


class Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "Srin Lundy").mkdir()
        (self.root / "Srin Lundy" / "cv.pdf").write_bytes(b"%PDF-1.4")
        self.jobs = self.root / "jobs.json"
        self.jobs.write_text(json.dumps([job("Welder")]), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_main(self, *extra):
        return model.main([str(self.root), "--jobs", str(self.jobs), "--out", str(self.root / "r"), *extra])

    def test_top_must_be_positive(self):
        self.assertEqual(self.run_main("--top", "0"), 2)
        self.assertEqual(self.run_main("--top", "-1"), 2)

    def test_missing_folder_exits_2(self):
        self.assertEqual(model.main([str(self.root / "nope"), "--jobs", str(self.jobs)]), 2)

    def test_malformed_catalogue_exits_2(self):
        self.jobs.write_text("{not json", encoding="utf-8")
        self.assertEqual(self.run_main(), 2)

    def test_a_folder_with_no_pdfs_exits_2(self):
        empty = self.root / "empty"
        empty.mkdir()
        self.assertEqual(model.main([str(empty), "--jobs", str(self.jobs)]), 2)


if __name__ == "__main__":
    unittest.main()
