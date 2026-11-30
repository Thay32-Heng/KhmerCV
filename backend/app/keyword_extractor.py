"""Bilingual (Khmer + English) job keyword and requirement extractor."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_KHMER_DIGITS = str.maketrans("០១២៣៤៥៦៧៨៩–—", "0123456789--")


def normalize_digits_and_dashes(text: str) -> str:
    """Convert Khmer numerals (០-៩) and Unicode dashes to ASCII equivalents."""
    return (text or "").translate(_KHMER_DIGITS)


# (canonical label, regex patterns across English and Khmer)
_EDUCATION_LEVEL_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "Master's Degree",
        (
            r"\bmaster(?:'s)?\b",
            r"\bmba\b",
            r"សញ្ញាបត្រជាន់ខ្ពស់",
            r"អនុបណ្ឌិត",
            r"បរិញ្ញាបត្រជាន់ខ្ពស់",
        ),
    ),
    (
        "Bachelor's Degree",
        (
            r"\bbachelor(?:'s)?\b",
            r"\bbba\b",
            r"\bbsc?\b",
            r"\buniversity(?:-level)?\b",
            r"\bdegree\b",
            r"បរិញ្ញាបត្រ(?!រង)",
            r"មហាវិទ្យាល័យ",
            r"សាកលវិទ្យាល័យ",
        ),
    ),
    (
        "Associate Degree / Diploma",
        (
            r"\bassociate\b",
            r"\bdiploma\b",
            r"\bd3\b",
            r"បរិញ្ញាបត្ររង",
        ),
    ),
    (
        "High School / Vocational",
        (
            r"\bhigh school\b",
            r"\bgrade\s*1[012]\b",
            r"\bbac\s*ii\b",
            r"\bupper secondary\b",
            r"\bvocational\b",
            r"ទុតិយភូមិ",
            r"បាក់ឌុប",
            r"ថ្នាក់ទី\s*1[012]",
            r"វិជ្ជាជីវៈ",
        ),
    ),
    (
        "Secondary School",
        (
            r"\bsecondary school\b",
            r"\blower secondary\b",
            r"\bgrade\s*[789]\b",
            r"អនុវិទ្យាល័យ",
            r"បឋមភូមិ",
            r"ថ្នាក់ទី\s*[789]",
        ),
    ),
    (
        "Primary School",
        (
            r"\bprimary school\b",
            r"\belementary\b",
            r"\bgrade\s*[1-6]\b",
            r"បឋមសិក្សា",
            r"ថ្នាក់ទី\s*[1-6]",
        ),
    ),
)

_EDUCATION_FIELD_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Food Science", (r"\bfood science\b", r"វិទ្យាសាស្ត្រអាហារ")),
    ("Food Technology", (r"\bfood technology\b", r"បច្ចេកវិទ្យាអាហារ")),
    ("Agriculture", (r"\bagricultur", r"កសិកម្ម")),
    ("Agronomy", (r"\bagronomy\b", r"ក្សេត្រសាស្ត្រ")),
    ("Biology", (r"\bbiology\b", r"ជីវវិទ្យា")),
    ("Quality Management", (r"\bquality management\b", r"គ្រប់គ្រងគុណភាព")),
    ("Business Administration", (r"\bbusiness administration\b", r"គ្រប់គ្រងពាណិជ្ជកម្ម", r"រដ្ឋបាលពាណិជ្ជកម្ម")),
    ("Operations", (r"\boperations\b", r"ប្រតិបត្តិការ")),
    ("Supply Chain", (r"\bsupply chain\b", r"ខ្សែសង្វាក់ផ្គត់ផ្គង់")),
    ("Logistics", (r"\blogistic", r"ភស្តុភារ")),
    ("Accounting", (r"\baccounting\b", r"គណនេយ្យ")),
    ("Finance", (r"\bfinance\b", r"\bfinancial\b", r"ហិរញ្ញវត្ថុ")),
    ("Banking", (r"\bbanking\b", r"ធនាគារ")),
    ("Management", (r"\bmanagement\b", r"គ្រប់គ្រង")),
    ("Marketing", (r"\bmarketing\b", r"ទីផ្សារ")),
    ("Sales", (r"\bsales\b", r"លក់")),
    ("Human Resources", (r"\bhuman resource", r"ធនធានមនុស្ស")),
    ("IT / Computer Science", (r"\binformation technology\b", r"\bcomputer science\b", r"ព័ត៌មានវិទ្យា")),
    ("Engineering", (r"\bengineering\b", r"វិស្វកម្ម")),
    ("Architecture", (r"\barchitect", r"ស្ថាបត្យកម្ម")),
    ("Hospitality & Tourism", (r"\bhospitality\b", r"\btourism\b", r"បដិសណ្ឋារកិច្ច", r"ទេសចរណ៍")),
    ("Economics", (r"\beconomics\b", r"សេដ្ឋកិច្ច")),
    ("Law", (r"\blaw\b", r"នីតិសាស្ត្រ", r"ច្បាប់")),
)

_LANGUAGE_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Khmer", (r"\bkhmer\b", r"ខ្មែរ")),
    ("English", (r"\benglish\b", r"អង់គ្លេស")),
    ("Chinese", (r"\bchinese\b", r"\bmandarin\b", r"ចិន")),
    ("Korean", (r"\bkorean\b", r"កូរ៉េ")),
    ("Japanese", (r"\bjapanese\b", r"ជប៉ុន")),
    ("Thai", (r"\bthai\b", r"ថៃ")),
    ("Vietnamese", (r"\bvietnamese\b", r"វៀតណាម")),
    ("French", (r"\bfrench\b", r"បារាំង")),
)

# Short 1-4 word English skill chips matched from either English or Khmer phrases.
_SKILL_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Excel", (r"\bexcel\b", r"អ៊ិចសែល")),
    ("Word", (r"\bms\s*word\b", r"\bmicrosoft\s*word\b", r"\bword\b")),
    ("PowerPoint", (r"\bpowerpoint\b",)),
    ("Microsoft Office", (r"\bmicrosoft office\b", r"\bms office\b", r"\boffice suite\b")),
    ("Spreadsheets", (r"\bspreadsheet",)),
    ("GAP", (r"\bgap\b",)),
    ("GMP", (r"\bgmp\b",)),
    ("HACCP", (r"\bhaccp\b",)),
    ("ISO", (r"\biso\b",)),
    ("FIFO", (r"\bfifo\b", r"ចូលមុន\s*ចេញមុន")),
    ("FEFO", (r"\bfefo\b",)),
    ("5S", (r"\b5s\b",)),
    ("Kaizen", (r"\bkaizen\b",)),
    ("Lean Manufacturing", (r"\blean manufacturing\b",)),
    ("ERP", (r"\berp\b", r"\bmrp\b")),
    ("CMS", (r"\bcms\b",)),
    ("AutoCAD", (r"\bautocad\b", r"\bauto cad\b")),
    ("QuickBooks", (r"\bquickbooks\b",)),
    ("Food Safety", (r"\bfood safety\b", r"សុវត្ថិភាពអាហារ")),
    ("Food Hygiene", (r"\bfood hygiene\b", r"\bhygiene\b", r"អនាម័យ")),
    ("Quality Control", (r"\bquality control\b", r"\bqc\b", r"ត្រួតពិនិត្យគុណភាព")),
    ("Quality Assurance", (r"\bquality assurance\b", r"\bqa\b")),
    ("Fresh Produce", (r"\bfresh produce\b", r"បន្លែស្រស់", r"ផលិតផលកសិកម្ម")),
    ("Pesticide Management", (r"ថ្នាំសម្លាប់សត្វល្អិត", r"\bpesticide")),
    ("Report Writing", (r"\breport\s*writing\b", r"\bkpi reporting\b", r"រៀបចំរបាយការណ៍", r"របាយការណ៍")),
    ("Documentation", (r"\bdocumentation\b", r"\bdocumenting\b", r"ឯកសារ")),
    ("Operations Coordination", (r"\boperations coordination\b", r"\bcoordinate\b", r"សម្របសម្រួល")),
    ("Service Delivery", (r"\bservice delivery\b", r"\bservice quality\b")),
    ("Administrative Support", (r"\badministrative support\b", r"រដ្ឋបាល")),
    ("Scheduling", (r"\bscheduling\b", r"\broster", r"កាលវិភាគ")),
    ("SOP Compliance", (r"\bsop", r"នីតិវិធី")),
    ("Safety Checks", (r"\bsafety check", r"\bsafety compliance\b", r"សុវត្ថិភាព")),
    ("Fault Tracking", (r"\bfault", r"\bincident")),
    ("Complaint Handling", (r"\bcomplaint", r"បណ្ដឹងអតិថិជន")),
    ("SLA Management", (r"\bsla",)),
    ("KPI Reporting", (r"\bkpi\b",)),
    ("Communication", (r"\bcommunication\b", r"\bcommunicate\b", r"ទំនាក់ទំនង")),
    ("Collaboration", (r"\bcollaborat", r"\bcross[- ]functional\b", r"\bacross teams\b", r"\bsupport teams\b", r"សហការ")),
    ("Teamwork", (r"\bteamwork\b", r"\bteam player\b", r"\bteam\b", r"សហការជាក្រុម", r"ធ្វើការជាក្រុម")),
    ("Team Leader", (r"\bteam leader\b", r"\bteam lead\b", r"ប្រធានក្រុម")),
    ("Leadership", (r"\bleadership\b", r"\bsupervis", r"ដឹកនាំ")),
    ("Problem-Solving", (r"\bproblem[- ]solving\b", r"\btroubleshoot", r"ដោះស្រាយបញ្ហា")),
    ("Customer Service", (r"\bcustomer service\b", r"\bcustomer support\b", r"\bcustomer feedback\b", r"សេវាអតិថិជន")),
    ("Data Entry", (r"\bdata entry\b", r"បញ្ចូលទិន្នន័យ")),
    ("Organization", (r"\borganization\b", r"\borganizing\b", r"\borganize\b", r"មានរបៀបរៀបរយ")),
    ("Time Management", (r"\btime management\b", r"\bdeadline", r"\bon time\b", r"\bturnaround\b", r"គ្រប់គ្រងពេលវេលា")),
    ("Attention to Detail", (r"\battention to detail\b", r"\baccuracy\b", r"\baccurate\b", r"\bdata quality\b")),
    ("Adaptability", (r"\badaptab", r"\bflexib", r"បត់បែន")),
    ("Accountability", (r"\baccountab", r"\bresponsib", r"\bfollow[- ]up\b", r"\bfollow through\b", r"ទទួលខុសត្រូវ")),
    ("Interpersonal Skills", (r"\binterpersonal\b", r"ទំនាក់ទំនងល្អ")),
    ("Coaching & Training", (r"\bcoaching\b", r"\bmentoring\b", r"\brefresher training\b", r"បណ្តុះបណ្តាល")),
    ("Conflict Resolution", (r"\bconflict resolution\b", r"\bde[- ]escalat")),
    ("Inventory Management", (r"\binventory\b", r"\bstock control\b", r"គ្រប់គ្រងស្តុក")),
    ("Warehouse", (r"\bwarehouse\b", r"ឃ្លាំង")),
    ("Logistics", (r"\blogistic", r"ដឹកជញ្ជូន")),
    ("Procurement", (r"\bprocurement\b", r"\bpurchasing\b")),
    ("Sales", (r"\bsales\b", r"លក់")),
    ("Negotiation", (r"\bnegotiat", r"ចរចា")),
    ("Marketing", (r"\bmarketing\b", r"ទីផ្សារ")),
    ("Social Media", (r"\bsocial media\b", r"\bfacebook\b", r"\btiktok\b")),
    ("Graphic Design", (r"\bgraphic design\b", r"\bphotoshop\b", r"\billustrator\b", r"\bcanva\b")),
    ("Accounting", (r"\baccounting\b", r"\baccount payable\b", r"\baccount receivable\b", r"គណនេយ្យ")),
    ("Tax", (r"\btax\b", r"ពន្ធ")),
    ("Financial Analysis", (r"\bfinancial analysis\b", r"វិភាគហិរញ្ញវត្ថុ")),
    ("Driving", (r"\bdriving\b", r"\bdriver", r"បើកបរ")),
    ("Electrical", (r"\belectrical\b", r"អគ្គិសនី")),
    ("Mechanical", (r"\bmechanical\b", r"មេកានិក")),
    ("IT Support", (r"\bit support\b", r"\bhelpdesk\b")),
    ("Project Management", (r"\bproject management\b", r"គ្រប់គ្រងគម្រោង")),
)

# Short task/responsibility chips extracted from Duty & Responsibility for CV matching.
_DUTY_KEYWORD_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Supplier Audits", (r"ត្រួតពិនិត្យគុណភាពអ្នកផ្គត់ផ្គង់", r"\bsupplier\b.*\baudit")),
    ("Receiving Inspection", (r"ត្រួតពិនិត្យ.*ពេលទទួលចូល", r"\breceiving\b.*\binspect")),
    ("Packaging & Labeling", (r"ការវេចខ្ចប់", r"\bpackag", r"\blabel")),
    ("Cold Chain Monitoring", (r"សីតុណ្ហភាព", r"\btemperature\b", r"\bcold chain\b")),
    ("FIFO/FEFO Control", (r"fifo", r"fefo", r"ចូលមុន\s*ចេញមុន")),
    ("Pre-Dispatch Checks", (r"មុនពេលដឹកជញ្ជូន", r"\bdispatch\b")),
    ("Daily QC Reporting", (r"របាយការណ៍ត្រួតពិនិត្យគុណភាព", r"\bqc report")),
    ("Station Readiness", (r"\bstation readiness\b",)),
    ("KPI Data Collection", (r"\bkpi data\b", r"\bkpi summaries\b")),
    ("Performance Verification", (r"\bperformance figures\b",)),
    ("SOP Audits", (r"\bsop deviations\b", r"\bnon-conformities\b")),
    ("Corrective Actions", (r"\bcorrective actions?\b",)),
    ("Roster & Attendance", (r"\bduty rosters?\b", r"\battendance tracking\b")),
    ("Refresher Training", (r"\brefresher training\b",)),
    ("Incident Logging", (r"\bfaults and incidents\b", r"\bfault logs?\b")),
    ("Technician Dispatch", (r"\btechnician dispatch\b",)),
    ("Partner Coordination", (r"\bfranchise partners\b", r"\bpartner site\b")),
    ("Compliance Records", (r"\bcompliance reviews\b", r"\bsigned operational checklists\b")),
    ("Inventory Reconciliation", (r"\binventory reconciliations?\b", r"\bstock counts?\b")),
    ("Production Planning", (r"\bproduction plans?\b", r"\bproduction targets?\b")),
    ("Customer Follow-Up", (r"\bcustomer feedback\b", r"\bcomplaint closures?\b", r"បណ្ដឹងអតិថិជន")),
    ("Cash Collection", (r"\bcash[- ]on[- ]delivery\b", r"\bcod\b", r"\bcash handling\b")),
    ("Staff Supervision", (r"\bsupervise\b", r"\blead and supervise\b", r"បែងចែកការងារ")),
    ("Client Acquisition", (r"ស្វែងរកពាណិជ្ជករ", r"\bnew clients?\b", r"\bsales leads?\b")),
)


@dataclass
class ExtractedKeywords:
    skills: list[str] = field(default_factory=list)
    experience: list[str] = field(default_factory=list)
    education: list[str] = field(default_factory=list)
    languages: list[str] = field(default_factory=list)
    education_fields: list[str] = field(default_factory=list)
    duty_keywords: list[str] = field(default_factory=list)
    inferred_note: str = ""

    def as_requirements_dict(self) -> dict:
        return {
            "skills": self.skills,
            "experience": self.experience,
            "education": self.education,
            "languages": self.languages,
            "education_fields": self.education_fields,
            "duty_keywords": self.duty_keywords,
            "inferred_note": self.inferred_note,
        }


def _match_rules(text: str, rules: tuple[tuple[str, tuple[str, ...]], ...], limit: int) -> list[str]:
    found: list[str] = []
    for label, patterns in rules:
        for pat in patterns:
            if re.search(pat, text, re.I):
                if label not in found:
                    found.append(label)
                break
        if len(found) >= limit:
            break
    return found


def _extract_experience(text: str) -> list[str]:
    norm = normalize_digits_and_dashes(text)
    results: list[str] = []

    # English durations: "1-2 years", "Minimum 1 year", "2+ years of experience"
    for m in re.finditer(
        r"(?:minimum\s+|at\s+least\s+)?(\d{1,2}\s*(?:-\s*\d{1,2}|\+)?)\s*years?\b",
        norm,
        re.I,
    ):
        val = re.sub(r"\s+", "", m.group(1))
        label = f"{val} Year's Experience" if val == "1" else f"{val} Years' Experience"
        if label not in results:
            results.append(label)

    # Khmer durations: "1-2 ឆ្នាំ", "យ៉ាងតិច ១ ឆ្នាំ", "បទពិសោធន៍ 2 ឆ្នាំ"
    for m in re.finditer(
        r"(?:យ៉ាងតិច\s*|បទពិសោធន៍[^\d\n]{0,20})?(\d{1,2}\s*(?:-\s*\d{1,2}|\+)?)\s*ឆ្នាំ",
        norm,
    ):
        val = re.sub(r"\s+", "", m.group(1))
        label = f"{val} Year's Experience" if val == "1" else f"{val} Years' Experience"
        if label not in results:
            results.append(label)

    return results[:4]


def extract_job_keywords(
    *,
    title: str = "",
    qualifications: str = "",
    responsibilities: str = "",
    benefits: str = "",
    category: str = "",
) -> ExtractedKeywords:
    """Extract structured English keyword chips from Khmer, English, or bilingual job posts."""
    qual_text = normalize_digits_and_dashes(qualifications)
    duty_text = normalize_digits_and_dashes(responsibilities)
    full_text = "\n".join(x for x in (title, qual_text, duty_text, benefits) if x)

    has_qual = bool(qual_text.strip())
    edu_source = qual_text if has_qual else duty_text

    education = _match_rules(edu_source, _EDUCATION_LEVEL_RULES, limit=3)
    education_fields = _match_rules(full_text, _EDUCATION_FIELD_RULES, limit=6)
    experience = _extract_experience(qual_text if has_qual else full_text)
    languages = _match_rules(full_text, _LANGUAGE_RULES, limit=5)
    skills = _match_rules(full_text, _SKILL_RULES, limit=24)
    duty_keywords = _match_rules(duty_text, _DUTY_KEYWORD_RULES, limit=12)

    inferred_note = ""
    if not has_qual:
        inferred_note = "Education and experience inferred from duties (no Qualification & Requirements section)."
        if not education:
            education = ["High School / Vocational"]
        if not experience and category and category != "Other":
            experience = [category]
    else:
        if not education:
            # Check full text in case degree was mentioned in title/summary
            education = _match_rules(full_text, _EDUCATION_LEVEL_RULES, limit=2)
        if not experience and category and category != "Other":
            experience = [category]

    if re.search(r"[\u1780-\u17ff]", full_text) and "Khmer" not in languages:
        languages.insert(0, "Khmer")
    if not languages and re.search(r"[A-Za-z]{4,}", full_text):
        languages.append("English")

    return ExtractedKeywords(
        skills=skills,
        experience=experience,
        education=education,
        languages=languages,
        education_fields=education_fields,
        duty_keywords=duty_keywords,
        inferred_note=inferred_note,
    )
