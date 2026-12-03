"""Curated splits for employer documents that describe several positions at once.

The catalog importer turns one document into one listing: the title becomes the
document heading and the body becomes the summary. Two documents in the
datasheet folder list four to five separate roles under numbered headings, so
every role collapsed into a single row that is titled after the heading and can
neither be found by trade name nor matched on its own.

The split is curated, not parsed. A numbered list inside a summary may be
requirements rather than roles, so a human decides which documents describe
several positions and what each child listing says. The importer only applies
the decision, which keeps a re-import from inventing roles or dropping them.
"""

from __future__ import annotations

from typing import Any, Iterable

_REQUIREMENT_KEYS = (
    "skills",
    "experience",
    "education",
    "languages",
    "education_fields",
    "duty_keywords",
)

# Parent listing id -> the positions that document really advertises.
# Every child inherits the parent's company, location, work type, salary and
# source file, and replaces only what describes the role itself.
ROLE_SPLITS: dict[str, tuple[dict[str, Any], ...]] = {
    "ds-cc6491898a64": (
        {
            "slug": "welder",
            "title": "Welder",
            "summary": (
                "Weld steel and metal components for rebar and construction products.\n"
                "Operate welding equipment on construction sites or in a manufacturing plant.\n"
                "Experience welding general machinery, gas piping, or ship hulls is an advantage.\n"
                "Applicants who want to learn welding are considered."
            ),
            "requirements": {
                "skills": ["Welding"],
                "duty_keywords": ["Welding", "Metal Fabrication"],
            },
        },
        {
            "slug": "machinist-machine-operator",
            "title": "Machinist / Machine Operator",
            "summary": (
                "Manufacture products using machinery, including injection molding machines.\n"
                "Fabricate machine parts and keep production equipment running.\n"
                "Experience in machinery fabrication is an advantage.\n"
                "Applicants who want to learn machinery fabrication are considered."
            ),
            "requirements": {
                "skills": ["Machine Operation"],
                "duty_keywords": ["Machining", "Injection Molding", "Machinery Fabrication"],
            },
        },
        {
            "slug": "general-laborer",
            "title": "General Laborer",
            "summary": (
                "General labour inside a manufacturing plant.\n"
                "Load, move, and prepare materials for production and site work.\n"
                "No previous experience is required."
            ),
            "requirements": {
                "skills": [],
                "duty_keywords": ["General Labor", "Material Handling"],
            },
        },
        {
            "slug": "construction-worker",
            "title": "Construction Worker",
            "summary": (
                "Rebar, formwork, and concrete work on construction sites.\n"
                "Experience in any of the three trades is welcome.\n"
                "Applicants who want to learn the trade are considered."
            ),
            "requirements": {
                "skills": [],
                "duty_keywords": ["Rebar", "Formwork", "Concrete Work"],
            },
        },
        {
            "slug": "manager-supervisor",
            "title": "Manager / Supervisor",
            "summary": (
                "Supervise machinery and electrical systems and oversee their operation.\n"
                "Manage production staff and day-to-day plant supervision.\n"
                "Requires an understanding of machinery and electrical systems plus strong "
                "personnel management skills."
            ),
            "requirements": {
                "skills": ["Leadership"],
                "duty_keywords": ["Personnel Management", "Machinery Oversight"],
            },
        },
    ),
    "ds-ffeed7be21e6": (
        {
            "slug": "korean-khmer-interpreter",
            "title": "Korean-Khmer Interpreter (Manager Level)",
            "category": "HR & Administration",
            "summary": (
                "Interpret between Korean management and Khmer staff in meetings, training "
                "sessions, and daily operations.\n"
                "Translate production, quality, technical, and administrative documents.\n"
                "Support recruitment, labour relations, and coordination with government "
                "agencies, customers, and suppliers.\n"
                "Requires a bachelor's degree and fluency in Korean, Khmer, and English."
            ),
            "requirements": {
                "skills": ["Interpretation", "Translation"],
                "duty_keywords": ["Interpretation", "Document Translation"],
                "education": ["Bachelor's Degree"],
                "languages": ["Korean", "Khmer", "English"],
                "education_fields": ["Administration"],
            },
        },
        {
            "slug": "accounting-manager",
            "title": "Accounting Manager",
            "category": "IT, CSE & Finance",
            "summary": (
                "Manage the accounting and financial operations of the company.\n"
                "Prepare monthly, quarterly, and annual financial reports and coordinate tax "
                "filings, audits, and statutory reporting.\n"
                "Monitor budgets, cash flow, and financial controls, and support cost analysis "
                "for wire-harness manufacturing.\n"
                "Requires a bachelor's degree in Accounting or Finance; manufacturing "
                "accounting experience is preferred."
            ),
            "requirements": {
                "skills": ["Accounting", "Tax", "Financial Reporting"],
                "duty_keywords": ["Tax Filing", "Budgeting", "Financial Reporting"],
                "education": ["Bachelor's Degree"],
                "languages": ["Khmer", "English"],
                "education_fields": ["Accounting", "Finance"],
            },
        },
        {
            "slug": "hr-administration-manager",
            "title": "HR & Administration Manager",
            "category": "HR & Administration",
            "summary": (
                "Manage recruitment, onboarding, and employee relations.\n"
                "Develop HR policies, oversee payroll, attendance, leave records, and "
                "personnel administration.\n"
                "Ensure compliance with Cambodian labour law and company regulations.\n"
                "Requires a bachelor's degree in Human Resources or Business Administration."
            ),
            "requirements": {
                "skills": ["Human Resources", "Payroll", "Recruitment"],
                "duty_keywords": ["Recruitment", "Payroll", "Labor Law"],
                "education": ["Bachelor's Degree"],
                "languages": ["Khmer", "English"],
                "education_fields": ["Human Resources", "Business Administration"],
            },
        },
        {
            "slug": "technical-manager-machine-maintenance",
            "title": "Technical Manager (Machine Installation & Maintenance)",
            "category": "Engineering, Construction & Technical",
            "summary": (
                "Manage installation, maintenance, and repair of wire-harness production "
                "machinery and equipment.\n"
                "Lead preventive and corrective maintenance programs and troubleshoot "
                "equipment failures to minimise downtime.\n"
                "Supervise maintenance technicians and support line setup and commissioning.\n"
                "Requires a bachelor's degree in Mechanical Engineering, Electrical "
                "Engineering, or Mechatronics."
            ),
            "requirements": {
                "skills": ["Mechanical", "Electrical", "Maintenance"],
                "duty_keywords": [
                    "Machine Installation",
                    "Preventive Maintenance",
                    "Troubleshooting",
                ],
                "education": ["Bachelor's Degree"],
                "languages": ["Khmer", "English"],
                "education_fields": [
                    "Mechanical Engineering",
                    "Electrical Engineering",
                    "Mechatronics",
                ],
            },
        },
    ),
    # CACPM - "MEP Team Job Requirement": three trades on one sheet.
    "ds-2958fcabd0fa": (
        {
            "slug": "mep-site-engineer",
            "title": "MEP Site Engineer",
            "summary": (
                "Manage mechanical, electrical, and plumbing work on site: timelines, "
                "budgets, and quality control.\n"
                "Read and produce drawings in AutoCAD and coordinate ELV, electrical, and "
                "mechanical systems with clients, engineers, and workers.\n"
                "Check work against local and international building codes.\n"
                "Requires a bachelor's degree or certificate in mechanical or electrical "
                "engineering, 2-3 years of construction or site management experience, and "
                "a driving licence. English is an advantage."
            ),
            "requirements": {
                "skills": ["AutoCAD", "Project Management", "Electrical", "Mechanical"],
                "duty_keywords": ["Site Management", "MEP Systems", "Quality Control"],
                "education": ["Bachelor's Degree"],
                "experience": ["2+ Years' Experience"],
                "languages": ["Khmer", "English"],
                "education_fields": ["Mechanical Engineering", "Electrical Engineering"],
            },
        },
        {
            "slug": "mep-skilled-worker",
            "title": "MEP Skilled Worker",
            "summary": (
                "Install, maintain, and repair mechanical, electrical, and plumbing systems "
                "on construction sites.\n"
                "Read technical drawings, blueprints, and schematics, and keep maintenance "
                "logs.\n"
                "Requires a high school diploma or technical certificate (HVAC or building "
                "maintenance is a plus), 2+ years with MEP systems, and good physical "
                "condition for work at heights and heavy lifting."
            ),
            "requirements": {
                "skills": ["Maintenance", "Troubleshooting", "Technical Drawings"],
                "duty_keywords": ["MEP Systems", "Preventive Maintenance", "Blueprints"],
                "education": ["High School / Vocational"],
                "experience": ["2+ Years' Experience"],
                "languages": ["Khmer"],
            },
        },
        {
            "slug": "mep-site-worker-helper",
            "title": "MEP Site Worker (Helper)",
            "summary": (
                "Assist technicians with electrical, mechanical, and plumbing tasks on site.\n"
                "Carry tools and materials, prepare work areas, and follow the site "
                "engineer's instructions.\n"
                "Requires a high school diploma, some technical experience or a certificate "
                "in a related field, and the ability to work under pressure."
            ),
            "requirements": {
                "skills": ["Teamwork"],
                "duty_keywords": ["Material Handling", "Site Support"],
                "education": ["High School / Vocational"],
                "experience": ["1-2 Years' Experience"],
                "languages": ["Khmer"],
            },
        },
    ),
    # Roadstar KH Auto - four technician trades on one sheet.
    "ds-314c0b787fa6": (
        {
            "slug": "general-service-technician",
            "title": "General Service Technician",
            "summary": (
                "Service and repair petrol, diesel, and ICE vehicles.\n"
                "Run diagnostics, carry out scheduled maintenance, and report faults to the "
                "workshop supervisor."
            ),
            "requirements": {
                "skills": ["Vehicle Repair", "Troubleshooting"],
                "duty_keywords": ["Vehicle Service", "Diagnostics"],
                "education": ["High School / Vocational"],
                "languages": ["Khmer"],
            },
        },
        {
            "slug": "ev-battery-specialist-technician",
            "title": "EV Battery Specialist Technician",
            "summary": (
                "Diagnose, repair, and troubleshoot electric-vehicle battery packs.\n"
                "Test cells and battery management systems, and document every repair."
            ),
            "requirements": {
                "skills": ["Battery Systems", "Electrical", "Troubleshooting"],
                "duty_keywords": ["Battery Diagnosis", "EV Repair"],
                "education": ["High School / Vocational"],
                "languages": ["Khmer"],
            },
        },
        {
            "slug": "auto-body-paint-technician",
            "title": "Auto Body Paint Technician",
            "summary": (
                "Prepare, paint, and refinish vehicle bodywork to a professional standard.\n"
                "Match colours, sand and mask panels, and keep the paint booth clean."
            ),
            "requirements": {
                "skills": ["Painting", "Attention to Detail"],
                "duty_keywords": ["Vehicle Painting", "Refinishing"],
                "education": ["High School / Vocational"],
                "languages": ["Khmer"],
            },
        },
        {
            "slug": "vehicle-body-repair-technician",
            "title": "Vehicle Body Repair Technician",
            "summary": (
                "Repair dents, deformation, and accident damage on vehicle bodies.\n"
                "Straighten panels, replace damaged parts, and restore the body to shape."
            ),
            "requirements": {
                "skills": ["Vehicle Repair", "Metalwork"],
                "duty_keywords": ["Body Repair", "Panel Beating"],
                "education": ["High School / Vocational"],
                "languages": ["Khmer"],
            },
        },
    ),
    # Gold Zone Media - three roles with their own salary bands on one sheet.
    "ds-549fdf2863a9": (
        {
            "slug": "business-development-executive",
            "title": "Business Development Executive (English & Chinese)",
            "summary": (
                "Find and introduce vendors for the company to work with.\n"
                "Prepare proposals and contracts, follow up on delivery, and manage the "
                "payment process.\n"
                "Maintain vendor relationships.\n"
                "Requires experience meeting clients face to face, strong communication "
                "skills, and English and Chinese."
            ),
            "requirements": {
                "skills": ["Business Development", "Negotiation", "Communication"],
                "duty_keywords": ["Vendor Sourcing", "Contracts", "Client Meetings"],
                "education": ["Bachelor's Degree"],
                "experience": ["1-2 Years' Experience"],
                "languages": ["English", "Chinese", "Khmer"],
            },
            "salary": "450 - 700 USD/month",
        },
        {
            "slug": "managing-director-assistant",
            "title": "Managing Director Assistant",
            "summary": (
                "Support the Managing Director with daily administrative and operational "
                "work.\n"
                "Coordinate internal and external communication, prepare reports, "
                "presentations, and minutes, and arrange schedules, meetings, and travel.\n"
                "Handle confidential documents with discretion.\n"
                "Requires a bachelor's degree, at least 2 years as an executive assistant, "
                "Microsoft Office skills, and strong organisational and coordination "
                "ability. Chinese plus Lao or English is an advantage."
            ),
            "requirements": {
                "skills": ["Organization", "Microsoft Office", "Communication"],
                "duty_keywords": ["Executive Support", "Scheduling", "Report Writing"],
                "education": ["Bachelor's Degree"],
                "experience": ["2 Years' Experience"],
                "languages": ["Khmer", "English", "Chinese"],
            },
        },
        {
            "slug": "sales-and-marketing-executive",
            "title": "Sales and Marketing Executive",
            "summary": (
                "Develop new clients and meet the company's sales targets.\n"
                "Support supervisors on sales tasks, expand the client base, and maintain "
                "long-term relationships through follow-ups and visits.\n"
                "Maintain client and supplier records and coordinate communication between "
                "them."
            ),
            "requirements": {
                "skills": ["Sales", "Marketing", "Customer Relationship"],
                "duty_keywords": ["Client Acquisition", "Sales Targets", "Client Visits"],
                "education": ["Bachelor's Degree"],
                "languages": ["Khmer", "English"],
            },
        },
    ),
    # UNG RITHY GROUP - two overseas placements, Japan and Singapore.
    "ds-c022193729ac": (
        {
            "slug": "construction-agriculture-japan",
            "title": "Construction & Agriculture Worker (Japan)",
            "summary": (
                "Construction and agriculture work on placement in Japan, in Saitama and "
                "Kumamoto prefectures.\n"
                "Open to both men and women aged 18-35 who can read Khmer.\n"
                "Pay is 1,092-1,196 yen per day, with health, social, and other insurance "
                "provided under Japanese law."
            ),
            "requirements": {
                "skills": [],
                "duty_keywords": ["Construction", "Agriculture"],
                "languages": ["Khmer", "Japanese"],
            },
            "location": "Saitama and Kumamoto, Japan",
            "salary": "1,092 - 1,196 yen/day",
            "benefits": (
                "Health, social, and other insurance per Japanese law."
            ),
            "work_type": "",
        },
        {
            "slug": "wedding-car-wall-plastering-singapore",
            "title": "Wedding-Car Fabrication & Wall Plastering Worker (Singapore)",
            "summary": (
                "Build and decorate wedding cars and plaster walls on placement in "
                "Singapore.\n"
                "Open to men aged 20-42; tattoos are accepted, and applicants only need to "
                "read Khmer.\n"
                "Construction experience is preferred, especially in wedding-car fabrication "
                "or wall plastering.\n"
                "Pay is 28 Singapore dollars per day plus 700-800 USD per month for at least "
                "two hours of overtime a day."
            ),
            "requirements": {
                "skills": [],
                "duty_keywords": ["Wall Plastering", "Vehicle Fabrication"],
                "languages": ["Khmer"],
            },
            "location": "Singapore",
            "salary": "28 SGD/day (about 700 - 800 USD/month)",
            "benefits": (
                "Dormitory, utilities, and transport provided; meals at the worker's own "
                "cost; insurance per Singapore law."
            ),
            "work_type": "",
        },
    ),
    # VET Express - the monthly hiring sheet lists 22 lines; these eight have no
    # job description of their own anywhere in the folder.
    "ds-afb107451e0f": (
        {
            "slug": "hostess-ticketing",
            "title": "Hostess / Ticketing Officer",
            "summary": (
                "Welcome passengers and handle ticketing at the VET AIR BUS counter in "
                "Phnom Penh (Khuong Nuong branch).\n"
                "Five positions open."
            ),
            "requirements": {
                "skills": ["Customer Service", "Communication"],
                "duty_keywords": ["Ticketing", "Passenger Service"],
                "languages": ["Khmer", "English"],
            },
            "category": "Sales, Business & Customer Service",
            "location": "Phnom Penh (Khuong Nuong branch)",
        },
        {
            "slug": "marketing-officer",
            "title": "Marketing Officer (Logistics)",
            "summary": (
                "Run marketing activities for the logistics business unit from the Phnom "
                "Penh head office."
            ),
            "requirements": {
                "skills": ["Marketing", "Communication"],
                "duty_keywords": ["Marketing Campaigns", "Logistics"],
                "languages": ["Khmer", "English"],
            },
            "category": "Marketing, Media & Design",
            "location": "Phnom Penh (head office)",
        },
        {
            "slug": "training-supervisor",
            "title": "Training Supervisor",
            "summary": (
                "Plan and run staff training for the Training and Development unit at the "
                "Phnom Penh head office."
            ),
            "requirements": {
                "skills": ["Training", "Leadership"],
                "duty_keywords": ["Staff Training", "Training Programs"],
                "languages": ["Khmer", "English"],
            },
            "category": "HR & Administration",
            "location": "Phnom Penh (head office)",
        },
        {
            "slug": "operations-supervisor-agriculture",
            "title": "Operations Supervisor (Agriculture)",
            "summary": (
                "Supervise day-to-day operations for VET Agriculture at the Phnom Penh head "
                "office."
            ),
            "requirements": {
                "skills": ["Leadership", "Operations"],
                "duty_keywords": ["Operations Supervision", "Agriculture"],
                "languages": ["Khmer", "English"],
            },
            "category": "Logistics, Warehouse & Driver",
            "location": "Phnom Penh (head office)",
        },
        {
            "slug": "operations-manager-cool-heavy-truck",
            "title": "Operations Manager (Cool & Heavy Truck)",
            "summary": (
                "Manage the cool-chain and heavy-truck fleet from the Phnom Penh branch."
            ),
            "requirements": {
                "skills": ["Leadership", "Fleet Management"],
                "duty_keywords": ["Fleet Operations", "Cold Chain"],
                "languages": ["Khmer", "English"],
            },
            "category": "Logistics, Warehouse & Driver",
            "location": "Phnom Penh branch",
        },
        {
            "slug": "it-support",
            "title": "IT Support",
            "summary": (
                "Provide IT support for VET Energy: hardware, software, and network "
                "troubleshooting for staff."
            ),
            "requirements": {
                "skills": ["IT Support", "Troubleshooting"],
                "duty_keywords": ["IT Support", "Network Troubleshooting"],
                "languages": ["Khmer", "English"],
            },
            "category": "IT, CSE & Finance",
            "location": "Phnom Penh (head office)",
        },
        {
            "slug": "accounting-officer",
            "title": "Accounting Officer",
            "summary": (
                "Handle day-to-day accounting for VET Energy: records, invoices, and "
                "monthly reports."
            ),
            "requirements": {
                "skills": ["Accounting", "Excel"],
                "duty_keywords": ["Bookkeeping", "Monthly Reporting"],
                "education": ["Bachelor's Degree"],
                "education_fields": ["Accounting"],
                "languages": ["Khmer", "English"],
            },
            "category": "IT, CSE & Finance",
            "location": "Phnom Penh (head office)",
        },
        {
            "slug": "night-shift-driver",
            "title": "Night-Shift Driver",
            "summary": (
                "Drive cool and heavy trucks on the night shift for the Phnom Penh branch.\n"
                "Two positions open."
            ),
            "requirements": {
                "skills": ["Driving"],
                "duty_keywords": ["Truck Driving", "Night Shift"],
                "languages": ["Khmer"],
            },
            "category": "Logistics, Warehouse & Driver",
            "location": "Phnom Penh branch",
        },
    ),
}


# ---------------------------------------------------------------------------
# GGear Group's hiring plan: one image advertising 33 positions / 39 headcount
# across three department groups (Retail & Corporate, MEP & Elevator, Trading).
# A row called "Hiring Plan Summary (33 Positions / 39 Headcount)" cannot be
# found by trade name and matches nothing, so every position without its own job
# description becomes its own listing. The sheet gives no duty text, so a child
# states the department, the branch, and the headcount it was hired for.
# ---------------------------------------------------------------------------

GEAR_HIRING_PLAN: tuple[tuple[str, str, str, int], ...] = (
    # title, department, place, headcount
    ("E-commerce Manager", "Retail & Corporate", "Phnom Penh", 1),
    ("Retail Promotion & Planning Manager", "Retail & Corporate", "Phnom Penh", 1),
    ("Retail Training Manager", "Retail & Corporate", "Phnom Penh", 1),
    ("Brandshop Leader", "Retail & Corporate", "Tboung Khmum", 1),
    ("Retail Sourcing Manager", "Retail & Corporate", "Phnom Penh", 1),
    ("Supplier Coordinator", "Retail & Corporate", "Phnom Penh", 1),
    ("Retail Technician", "Retail & Corporate", "Chbar Ampov, Phnom Penh", 1),
    ("Delivery Officer", "Retail & Corporate", "Chbar Ampov, Phnom Penh", 1),
    ("Branch Manager", "Retail & Corporate", "Sihanouk Ville", 1),
    ("Stock Controller", "Retail & Corporate", "Toul Kork, Phnom Penh", 1),
    ("Service Coordinator", "Retail & Corporate", "Phnom Penh", 1),
    ("Corporate Sales Manager", "Retail & Corporate", "Phnom Penh", 1),
    ("Sales Consultant", "Retail & Corporate", "Tboung Khmum", 1),
    ("AC Technician", "Retail & Corporate", "Siem Reap", 1),
    ("MEP Sales Director", "MEP & Elevator", "Phnom Penh", 1),
    ("ID Sales Supervisor", "MEP & Elevator", "Phnom Penh", 1),
    ("Service Sales Manager", "MEP & Elevator", "Phnom Penh", 1),
    ("Project Sales Supervisor", "MEP & Elevator", "Phnom Penh", 1),
    ("MEP Project Director", "MEP & Elevator", "Phnom Penh", 1),
    ("Sales Engineer", "MEP & Elevator", "Phnom Penh", 1),
    ("Electrical Design Engineer", "MEP & Elevator", "Phnom Penh", 2),
    ("MVAC Design Engineer", "MEP & Elevator", "Phnom Penh", 2),
    ("PLFF Design Engineer", "MEP & Elevator", "Phnom Penh", 2),
    ("Senior MVAC Design Engineer", "MEP & Elevator", "Phnom Penh", 3),
    ("Senior MEP Project Coordinator", "MEP & Elevator", "Phnom Penh", 1),
    ("Pre-Sales Engineer", "MEP & Elevator", "Phnom Penh", 1),
    ("ID Sales Manager", "MEP & Elevator", "Phnom Penh", 1),
    ("Area Sales Manager", "Trading", "Sihanouk Ville", 1),
    ("Sales Executive", "Trading", "Phnom Penh, Kratie, Prey Veng, Svay Rieng, Takeo", 6),
)

# These positions already have their own job description in the folder, imported
# with a document code for a title (or as a version). The hiring plan must not
# add a second row for them; the existing row is retitled by LISTING_OVERRIDES.
# Position on the plan -> the title its own job description now carries. The
# pair is written out so the skip and the retitle cannot drift apart.
_ALREADY_DESCRIBED: dict[str, str] = {
    "Area Sales Manager": "Area Sales Manager",
    "Branch Manager": "Branch Manager (Retail)",
    "Electrical Design Engineer": "Electrical Design Engineer",
    "ID Sales Manager": "ID Sales Manager",
    "ID Sales Supervisor": "ID Sales Supervisor",
    "MVAC Design Engineer": "MVAC Design Engineer",
    "PLFF Design Engineer": "Plumbing & Fire Fighting (PLFF) Design Engineer",
    "Retail Promotion & Planning Manager": "Retail Promotion & Planning Manager",
    "Retail Training Manager": "Retail Training & Merchandising Manager",
    "Sales Executive": "Sales Executive",
    "Senior MVAC Design Engineer": "Senior MVAC Design Engineer",
}

_DEPARTMENT_CATEGORY = {
    "Retail & Corporate": "Sales, Business & Customer Service",
    "MEP & Elevator": "Engineering, Construction & Technical",
    "Trading": "Sales, Business & Customer Service",
}


def _hiring_plan(
    entries: tuple[tuple[str, str, str, int], ...],
) -> tuple[dict[str, Any], ...]:
    """One role per advertised position, with the department and branch it is for."""
    roles: list[dict[str, Any]] = []
    for title, department, place, headcount in entries:
        if title in _ALREADY_DESCRIBED:
            continue
        slug = "".join(
            character if character.isalnum() else "-" for character in title.lower()
        )
        slug = "-".join(part for part in slug.split("-") if part)
        openings = (
            "1 position open" if headcount == 1 else f"{headcount} positions open"
        )
        roles.append(
            {
                "slug": slug,
                "title": title,
                "category": _DEPARTMENT_CATEGORY[department],
                "location": place,
                "headcount": headcount,
                "summary": (
                    f"GGear Group is recruiting for its {department} department"
                    f"{f' ({place})' if place else ''}.\n"
                    f"{openings}.\n"
                    "Apply through the KhmerCV team to be put forward for this "
                    "position."
                ),
                "requirements": {
                    "skills": [],
                    "duty_keywords": [department],
                    "languages": ["Khmer", "English"],
                },
            }
        )
    return tuple(roles)


ROLE_SPLITS["ds-a3ced1dbec04"] = _hiring_plan(GEAR_HIRING_PLAN)

# VnP Investment - "Job Descriptions Combined" holds two real estate roles.
ROLE_SPLITS["ds-84c155ed2fe8"] = (
    {
        "slug": "real-estate-officer",
        "title": "Real Estate Officer",
        "category": "Sales, Business & Customer Service",
        "summary": (
            "Support property sales, leasing, marketing, market research, and property "
            "inspections so the company gets the most from its real estate assets.\n"
            "Research the market and collect comparable prices, prepare photos, listings, "
            "and promotional material, arrange property visits, and follow up with "
            "customers and agencies.\n"
            "Inspect property condition and report maintenance, security, or occupancy "
            "issues, and keep property records and activity reports.\n"
            "Requires a bachelor's degree (or currently studying) in business "
            "administration, marketing, finance, or real estate; fresh graduates are "
            "encouraged to apply."
        ),
        "requirements": {
            "skills": ["Sales", "Marketing", "Communication", "Microsoft Office"],
            "duty_keywords": ["Market Research", "Property Inspections", "Listings"],
            "education": ["Bachelor's Degree"],
            "experience": ["0-1 Years' Experience"],
            "languages": ["Khmer", "English"],
            "education_fields": [
                "Business Administration",
                "Marketing",
                "Finance",
                "Real Estate",
            ],
        },
    },
    {
        "slug": "senior-real-estate-officer",
        "title": "Senior Real Estate Officer",
        "category": "Sales, Business & Customer Service",
        "summary": (
            "Lead real estate sales and marketing, evaluate investment opportunities, "
            "and support property management.\n"
            "Identify and appraise investment opportunities, analyse the market and "
            "pricing, and set sales, leasing, and marketing strategies.\n"
            "Negotiate with buyers, tenants, and partners within approved terms, monitor "
            "property condition and occupancy, and build relationships with agencies and "
            "customers.\n"
            "Prepare investment recommendations, business proposals, and management "
            "reports.\n"
            "Requires a bachelor's degree in business administration, finance, or real "
            "estate and at least two years in real estate or property management."
        ),
        "requirements": {
            "skills": ["Negotiation", "Market Analysis", "Microsoft Office"],
            "duty_keywords": [
                "Investment Appraisal",
                "Property Management",
                "Business Proposals",
            ],
            "education": ["Bachelor's Degree"],
            "experience": ["2 Years' Experience"],
            "languages": ["Khmer", "English"],
            "education_fields": ["Business Administration", "Finance", "Real Estate"],
        },
    },
)


# Listings that are one real position but were titled after the document, or
# carry no body at all. Curated by hand: the document says what the role is.
LISTING_OVERRIDES: dict[str, dict[str, Any]] = {
    # Imported with no body at all: the extraction returned nothing, so the row
    # was a title with no text to read or match on. Written from the source
    # document, which is in the folder.
    "ds-109a87ac9194": {
        "salary": "1,000 - 1,300 USD/month",
        "summary": (
            "Prepare monthly sales, stock, and gross-profit reports, and cost analysis "
            "by sales head and associate.\n"
            "Verify daily sales invoices and sales agreements, and check customer "
            "rebates, product schemes, and selling prices each quarter.\n"
            "Run accounts receivable and credit control: weekly credit reports, credit "
            "exposure, and overdue balances.\n"
            "Compute and process monthly staff and customer incentive payments."
        ),
    },
    # Its file name contains the word "khmer", so the garbled-Khmer guard treated
    # it as a Khmer document and refused to store it. The text is English.
    "ds-60919e00f1c4": {
        "company": "Khmer Alldrim",
        "title": "Retail Store & Souvenir Shop Staff",
        "summary": (
            "Retail store and souvenir shop in Phnom Penh hiring shop staff.\n"
            "Serve walk-in customers, present and sell the shop's products, handle "
            "payment, and keep the shop floor tidy."
        ),
    },
    "ds-eaff70b52282": {
        "summary": (
            "Marketing Manager for Saisons Brother Holding in Phnom Penh, reporting to "
            "the Chief Marketing Officer on a permanent contract."
        ),
    },
    "ds-5f8211661cc1": {
        "title": "Regional Admin Manager",
        "summary": (
            "Lead and supervise the administrative operation of one region, reporting to "
            "the head of administration at head office.\n"
            "Set daily, monthly, and annual administration plans, assign work, and review "
            "the performance of administration staff.\n"
            "Lead and develop the administration team, and resolve day-to-day "
            "administration problems.\n"
            "Manage office facilities, equipment, stationery, and company assets."
        ),
    },
    "ds-cd18728f109a": {
        "title": "Regional HR Manager",
        "summary": (
            "Lead human resources for one region, reporting to the Head of HR and the "
            "Head of Training.\n"
            "Roll out HR policy and make sure it is applied in the region.\n"
            "Track attendance, staff movements, and probation, and enforce HR policy and "
            "labour regulations.\n"
            "Recruit new staff, complete the paperwork, and report to the HR department "
            "at head office."
        ),
    },
    # GGear Group: imported with the document's own code as the title. The body
    # and requirements are right, so only the title is corrected - and the
    # hiring plan skips these positions instead of adding a second row.
    "ds-de5610a52f5a": {"title": "ID Sales Manager"},
    "ds-5da16590419b": {"title": "ID Sales Supervisor"},
    "ds-5d4cc9176c29": {"title": "Retail Promotion & Planning Manager"},
    "ds-cef1c684cf44": {"title": "Retail Training & Merchandising Manager"},
    "ds-d4b6e53b92ce": {"title": "Electrical Design Engineer"},
    "ds-d63add4a8b2e": {"title": "Area Sales Manager"},
    "ds-93286c1b4de2": {"title": "Branch Manager (Retail)"},
    "ds-c6a43deb44ab": {"title": "Sales Executive"},
    "ds-7a093b02d254": {"title": "MVAC Design Engineer"},
    "ds-528893f9b0f1": {"title": "Senior MVAC Design Engineer"},
    "ds-590ff56d4165": {"title": "Plumbing & Fire Fighting (PLFF) Design Engineer"},
    "ds-039bbeb152f2": {"title": "Senior Project Sales Executive"},
    # The file name became the job title.
    "ds-d26a69a022c5": {"title": "Professional Photo & Video Editor"},
    # "JD-001" is a document number; the role is the hotel's chief engineer.
    "ds-fa423236ddb6": {"title": "Chief Manager - Engineering (SMR Hotel)"},
    # Recruitment agency sheet: interns and skilled workers placed in Japan
    # across six industries. One listing is correct; the Khmer file-name title
    # and the empty body were not.
    "ds-bd45049abc49": {
        "title": "Intern & Skilled Worker (Japan Placement)",
        "summary": (
            "AXEL ASIA recruits interns and skilled workers from Cambodia for placement "
            "with employers in Japan.\n"
            "Sectors recruited for: agriculture (farming and livestock), manufacturing "
            "(food processing, industrial parts, sewing and garments), food manufacturing "
            "(milling, meat and seafood, packing, confectionery), elderly care (care work "
            "and daily-living support), construction (general and skilled trades), and "
            "hotels and cleaning (hotel housekeeping, hotel service, building cleaning).\n"
            "Applicants are placed according to the sector they choose."
        ),
        "category": "HR & Administration",
        "requirements": {
            "skills": [],
            "experience": [],
            "education": [],
            "languages": ["Khmer", "Japanese"],
            "education_fields": [],
            "duty_keywords": ["Overseas Placement", "Japan"],
            "inferred_note": "",
        },
    },
}


def _requirements(role: dict[str, Any]) -> dict[str, Any]:
    """Build a complete requirements block from what the role itself declares.

    Nothing is inherited from the parent: its requirement chips describe the
    whole sheet (``Management``, ``Electrical``) and would be wrong for every
    child except the one they were written for.
    """
    supplied = role.get("requirements") or {}
    built: dict[str, Any] = {
        key: list(supplied.get(key) or []) for key in _REQUIREMENT_KEYS
    }
    if not built["languages"]:
        built["languages"] = ["English"]
    built["inferred_note"] = ""
    return built


def split_listing(record: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the child listings for one document, or an empty list if it is one role."""
    parent_id = str(record.get("id") or "").strip()
    roles = ROLE_SPLITS.get(parent_id)
    if not roles:
        return []
    children: list[dict[str, Any]] = []
    for role in roles:
        child = dict(record)
        child["id"] = f"{parent_id}-{role['slug']}"
        child["title"] = role["title"]
        child["summary"] = role["summary"]
        child["responsibilities"] = ""
        # A role may hold its own location, pay, or contract: the sheet often
        # advertises two placements with different terms, and a child that
        # inherits the combined value describes neither.
        for field in (
            "company",
            "category",
            "location",
            "work_type",
            "salary",
            "benefits",
            "headcount",
        ):
            if field in role:
                child[field] = role[field]
        child["category"] = child.get("category") or record.get("category") or ""
        child["requirements"] = _requirements(role)
        child["split_from"] = parent_id
        children.append(child)
    return children


def _build_child(
    template: dict[str, Any], parent_id: str, role: dict[str, Any]
) -> dict[str, Any]:
    """Build a child from a sibling that is already in the catalog."""
    child = dict(template)
    child["id"] = f"{parent_id}-{role['slug']}"
    child["title"] = role["title"]
    child["summary"] = role["summary"]
    child["responsibilities"] = ""
    for field in (
        "company",
        "category",
        "location",
        "work_type",
        "salary",
        "benefits",
        "headcount",
    ):
        if field in role:
            child[field] = role[field]
    child["category"] = child.get("category") or ""
    child["requirements"] = _requirements(role)
    child["split_from"] = parent_id
    return child


def apply_role_splits(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Replace every multi-position document with its child listings.

    Once the parent has left the catalog there is no record left to read, so a
    role added to (or re-slugged in) an already split document is built from a
    sibling listing instead. Without that, the curation could never grow: the new
    role would simply never appear, and dropping a slug would retire a position
    nothing could bring back.
    """
    result: list[dict[str, Any]] = []
    for record in records:
        children = split_listing(record)
        result.extend(children or [record])

    present = {str(record.get("id") or "") for record in result}
    for parent_id, roles in ROLE_SPLITS.items():
        siblings = [
            record for record in result if record.get("split_from") == parent_id
        ]
        if not siblings:
            continue
        for role in roles:
            child_id = f"{parent_id}-{role['slug']}"
            if child_id in present:
                continue
            result.append(_build_child(siblings[0], parent_id, role))
            present.add(child_id)
    return result


def multi_role_sheets(records: Iterable[dict[str, Any]]) -> list[tuple[str, str, int]]:
    """Report listings whose summary still looks like several positions on one sheet.

    Detection only: a numbered list in a summary can be duties instead of roles,
    so this feeds the curation list above and never rewrites a listing itself.
    """
    import re

    heading = re.compile(r"^\s*\d\.\s+(?:Position\s*:\s*)?\S")
    found: list[tuple[str, str, int]] = []
    for record in records:
        if record.get("split_from"):
            continue
        lines = [line.strip() for line in str(record.get("summary") or "").splitlines()]
        headings = [line for line in lines if heading.match(line) and len(line) < 90]
        if len(headings) >= 2:
            found.append(
                (
                    str(record.get("id") or ""),
                    str(record.get("title") or ""),
                    len(headings),
                )
            )
    return found


# ---------------------------------------------------------------------------
# Positions that exist in the employer folders and in production, but never
# reached the bundled catalog. Their ids are the rows production already holds,
# so seeding corrects the title and body in place instead of adding a second row.
# ---------------------------------------------------------------------------

def _listing(
    listing_id: str,
    company: str,
    title: str,
    category: str,
    summary: str,
    requirements: dict[str, Any],
    *,
    location: str = "",
    salary: str = "",
    source_file: str = "",
    work_type: str = "",
) -> dict[str, Any]:
    built: dict[str, Any] = {
        key: list(requirements.get(key) or []) for key in _REQUIREMENT_KEYS
    }
    if not built["languages"]:
        built["languages"] = ["English"]
    built["inferred_note"] = ""
    return {
        "id": listing_id,
        "company": company,
        "title": title,
        "location": location,
        "work_type": work_type,
        "salary": salary,
        "benefits": "",
        "category": category,
        "summary": summary,
        "responsibilities": "",
        "source_file": source_file,
        "requirements": built,
        "curated_added": True,
    }


VERYWORDS = "VW&C Co., LTD (VERYWORDS)"
VERYWORDS_SOURCE = (
    "VW&C Co., LTD (VERYWORDS)/VERYWORDS_JD_Sales & Marketing Manager, "
    "Sales Executive, Electrical Engineer, Mechanical Engineer.pdf"
)

# Employers whose documents live in the fair's shared "3.3 Job Description"
# Drive folder rather than the local JD folder.
STARTS = "Starts Cambodia Corporation"
CAMBODIA_SECURITIES = "Cambodia Securities Plc."
MONGKOL = "MONGKOL HR CO., LTD."
MONGKOL_SOURCE = "MONGKOL HR CO., LTD./JD_Company_MONGKOL HR CO., LTD..pdf"
SOK_CHAMNOL = "SOK CHAMNOL CO., LTD."
SOK_CHAMNOL_SOURCE = (
    "SOK CHAMNOL CO., LTD./JD_House Keeping, Public Area Attendants, "
    "Construction_SOK CHAMNOL CO., LTD..pdf"
)
KYUNGSHIN = "Kyungshin (Cambodia) Corp"
PRIME_MF = "Prime MF Microfinace Plc,"
ZINUS = "ZINUS Cambodia"
CHERY = "Chery Cambodia"
S_AND_V = "S&V Cambodia Jobs"

EXTRA_LISTINGS: tuple[dict[str, Any], ...] = (
    _listing(
        "ds-3c566823c6ce",
        VERYWORDS,
        "Sales & Marketing Manager",
        "Sales, Business & Customer Service",
        "Lead the sales plan for electric motorbikes, battery-swap subscriptions, and "
        "fleet accounts.\nManage B2B customers such as delivery fleets and dealers, plus "
        "B2G and B2C customers.\nRun marketing campaigns on social media and at events, "
        "and lead, train, and set targets for the sales team.\nRequires 3+ years in sales "
        "or marketing with 2+ years managing a team, good English, and strong negotiation "
        "and reporting skills.",
        {
            "skills": ["Sales", "Marketing", "Leadership", "Negotiation"],
            "duty_keywords": ["Sales Planning", "Marketing Campaigns", "Team Management"],
            "languages": ["English"],
        },
        location="Phnom Penh, Cambodia",
        source_file=VERYWORDS_SOURCE,
    ),
    _listing(
        "ds-eecfe7f1bc7f",
        VERYWORDS,
        "Sales Executive",
        "Sales, Business & Customer Service",
        "Find new customers and close sales to meet monthly targets.\nExplain products, "
        "battery swapping, and payment options, arrange test rides, and follow up with "
        "customers after the sale.\nReport sales and leads daily.\nRequires 1-2 years in "
        "sales or customer service; fresh graduates are welcome. Good English.",
        {
            "skills": ["Sales", "Customer Service", "Negotiation"],
            "duty_keywords": ["Lead Generation", "Customer Follow-up"],
            "languages": ["English"],
        },
        location="Phnom Penh, Cambodia",
        source_file=VERYWORDS_SOURCE,
    ),
    _listing(
        "ds-d3fcd518c3ce",
        VERYWORDS,
        "Electrical Engineer",
        "Engineering, Construction & Technical",
        "Repair electric motorbike electrical systems, controllers, and wiring.\nTest and "
        "maintain lithium battery packs and battery management systems.\nMaintain battery "
        "swap cabinets and factory electrical equipment, and enforce battery and electrical "
        "safety rules.\nRequires a degree in Electrical or Electronic Engineering, the "
        "ability to read schematics and use test tools, and good English; 1+ years of "
        "electrical maintenance or EV experience is a plus and fresh graduates are welcome.",
        {
            "skills": ["Electrical", "Maintenance", "Troubleshooting"],
            "duty_keywords": ["Electrical Maintenance", "Battery Systems"],
            "education": ["Bachelor's Degree"],
            "education_fields": ["Electrical Engineering", "Electronic Engineering"],
            "languages": ["English"],
        },
        location="Phnom Penh, Cambodia",
        source_file=VERYWORDS_SOURCE,
    ),
    _listing(
        "ds-028326ad2edd",
        VERYWORDS,
        "Mechanical Engineer",
        "Engineering, Construction & Technical",
        "Repair motorbike brakes, suspension, frames, and drivetrain.\nPlan preventive "
        "maintenance for customer and fleet vehicles, maintain factory machines and tools, "
        "and manage spare parts and service records.\nRequires a degree in Mechanical or "
        "Automotive Engineering and good English; 1+ years of motorcycle or equipment "
        "maintenance is welcome and fresh graduates are considered.",
        {
            "skills": ["Mechanical", "Maintenance", "Troubleshooting"],
            "duty_keywords": ["Preventive Maintenance", "Vehicle Repair"],
            "education": ["Bachelor's Degree"],
            "education_fields": ["Mechanical Engineering", "Automotive Engineering"],
            "languages": ["English"],
        },
        location="Phnom Penh, Cambodia",
        source_file=VERYWORDS_SOURCE,
    ),
    _listing(
        "ds-51a04cf32b79",
        PRIME_MF,
        "Credit Officer",
        "IT, CSE & Finance",
        "Find potential clients for the company's loan products in an assigned area.\n"
        "Analyze borrowers' business plans and cash flow, assess collateral at market "
        "price, and explain credit policy before the loan documents are processed.\n"
        "Follow up repayment closely and report daily to the Chief Credit Officer.\n"
        "Requires a BBA in management, finance, banking, or accounting, at least one year "
        "in microfinance or banking operations, and good Khmer and English.",
        {
            "skills": ["Customer Service", "Communication", "Report Writing"],
            "duty_keywords": ["Loan Processing", "Credit Analysis", "Field Visits"],
            "education": ["Bachelor's Degree"],
            "education_fields": ["Finance", "Banking", "Accounting", "Management"],
            "languages": ["Khmer", "English"],
        },
        source_file="Prime MF Microfinace Plc,/SCO CO - Lao Veasna.pdf",
    ),
    _listing(
        "ds-59ef33105c46",
        PRIME_MF,
        "Chief Credit Officer",
        "IT, CSE & Finance",
        "Guide and train credit officers on loan policy, borrower assessment, and security "
        "requirements.\nReview loan documents for accuracy before they go to higher "
        "management, approve loans within authority, and monitor borrowers and mortgaged "
        "property at least every six months.\nReview loan reports and take part in "
        "educating applicants about repayment.\nRequires a BBA in management, finance, "
        "banking, or accounting and at least one year in microfinance or banking.",
        {
            "skills": ["Leadership", "Credit Analysis", "Training"],
            "duty_keywords": ["Loan Approval", "Credit Policy", "Team Supervision"],
            "education": ["Bachelor's Degree"],
            "education_fields": ["Finance", "Banking"],
            "languages": ["Khmer", "English"],
        },
        source_file="Prime MF Microfinace Plc,/CCO - Lao Veasna.pdf",
    ),
    _listing(
        "ds-9a369793655b",
        CHERY,
        "Senior & Sales Consultant",
        "Sales, Business & Customer Service",
        "Greet customers, explain vehicle features and benefits, overcome objections, and "
        "guide them through a purchase.\nBuild customer relationships and provide excellent "
        "service through the whole buying experience.\nRequires product knowledge, strong "
        "communication, and the ability to close deals.",
        {
            "skills": ["Sales", "Customer Service", "Communication"],
            "duty_keywords": ["Vehicle Sales", "Customer Relationship"],
            "languages": ["Khmer", "English", "Chinese"],
        },
        location="Phnom Penh, Cambodia",
        source_file=(
            "Chery Cambodia/Senior & Sales Consultant_Job Description - Pech Sophavin.pdf"
        ),
    ),
    _listing(
        "ds-4529f0ba29cf",
        S_AND_V,
        "Property Consultant (Real Estate)",
        "Sales, Business & Customer Service",
        "Sell and market real estate to buyers and investors.\nBuild a client pipeline, "
        "present properties, and follow each deal through to closing.\nRequires a "
        "bachelor's degree and at least two years in sales or marketing, strong "
        "communication and organizational skills, and good written and spoken English. "
        "Chinese, Japanese, or Korean is an advantage.",
        {
            "skills": ["Sales", "Marketing", "Negotiation", "Organization"],
            "duty_keywords": ["Property Sales", "Client Relationship"],
            "education": ["Bachelor's Degree"],
            "languages": ["English"],
        },
        source_file="S&V Cambodia Jobs/Property Consultant_Real Estate.pdf",
    ),
    _listing(
        "ds-cb0f9c08f751",
        S_AND_V,
        "Customer Service Senior / Manager - Logistics",
        "Logistics, Warehouse & Driver",
        "Own freight-forwarding customer service: find new customers, present the "
        "company's services, and answer service questions.\nHandle cross-border and "
        "in-transit land-sea and land-air shipments with the operations team.\n"
        "Requires a bachelor's degree, three years in freight-forwarding services, "
        "knowledge of customs regulations and transport routes, and monthly reporting to "
        "the department head and country manager. English is required; Thai is an advantage.",
        {
            "skills": ["Customer Service", "Logistics", "Freight Forwarding"],
            "duty_keywords": [
                "Freight Forwarding",
                "Customs Regulations",
                "Monthly Reporting",
            ],
            "education": ["Bachelor's Degree"],
            "languages": ["English", "Thai"],
        },
        source_file="S&V Cambodia Jobs/Customer Service Sr.or Manager_Logistic.pdf",
    ),
    _listing(
        "4njqwcw",
        ZINUS,
        "Inventory Controller",
        "Logistics, Warehouse & Driver",
        "Manage and monitor raw materials, work in progress, and finished-goods inventory "
        "so records stay accurate and production never runs short or overstocked.\nIssue "
        "materials, track consumption, reconcile stock counts, and investigate "
        "discrepancies.\nPrepare inventory reports, flag slow-moving and obsolete stock, and "
        "run inventory controls, audits, and 5S.\nRequires a bachelor's degree in supply "
        "chain, logistics, or business administration, 2-3 years of inventory control in "
        "manufacturing, ERP experience such as SAP or Oracle, and basic English.",
        {
            "skills": [
                "Inventory Control",
                "ERP",
                "Attention to Detail",
                "Problem-Solving",
            ],
            "duty_keywords": [
                "Stock Counting",
                "Inventory Reconciliation",
                "Material Planning",
            ],
            "education": ["Bachelor's Degree"],
            "education_fields": [
                "Supply Chain",
                "Logistics",
                "Business Administration",
            ],
            "languages": ["English"],
        },
        salary="Negotiable",
    ),
) + (
    # Five employers from the fair's "3.3 Job Description" folder had no listing
    # at all: 24 positions the Job Matching list could never show. Each row is
    # transcribed from that employer's own document; nothing is inferred. The
    # folder lives in the HRCC Job Fair Drive, not in the local JD folder, so
    # source_file records the document path inside it.
    _listing(
        "ds-3406164f8d4e",
        STARTS,
        "BIM Design Engineer",
        "Engineering, Construction & Technical",
        "Build and maintain BIM models and design drawings for construction projects.\n"
        "Fresh graduates in a related field are welcome; internship experience is "
        "required.\n"
        "Requires AutoCAD, SketchUp and MS Office, with good English.",
        {
            "skills": ["AutoCAD", "SketchUp", "MS Office", "BIM"],
            "duty_keywords": ["BIM Modeling", "Design Drawings"],
            "education_fields": ["Civil Engineering", "Architecture"],
            "languages": ["English"],
        },
        salary="Negotiable",
        source_file=f"{STARTS}/BIM Design Engineer.jpg",
    ),
    _listing(
        "ds-1b4de0a4b52e",
        STARTS,
        "Car Loan Collection Officer",
        "IT, CSE & Finance",
        "Follow up with customers who have overdue car loans and visit them to collect "
        "overdue payments.\n"
        "Support vehicle repossession activities, monitor collection performance, and "
        "prepare collection reports.\n"
        "Loan collection at a bank or MFI, or auto-loan and leasing experience, is "
        "preferred. Requires good communication and negotiation, willingness to work in "
        "the field, and preferably a driving licence.",
        {
            "skills": ["Negotiation", "Communication", "Report Writing"],
            "duty_keywords": ["Loan Collection", "Field Visits", "Repossession"],
            "languages": ["Khmer", "English"],
        },
        location="Toul Tompong, Phnom Penh",
        salary="USD 400 - 500",
        source_file=f"{STARTS}/Car Loan Collection Officer.jpg",
    ),
    _listing(
        "ds-4f08c5951dcd",
        STARTS,
        "Class Teacher",
        "Hospitality, F&B & Services",
        "Support daily care and safety, lifestyle habits, and a safe environment to "
        "Japanese standards in a nursery and childcare school.\n"
        "Teach basic English, arts, music and group play, and deliver basic Japanese "
        "language and culture; prepare teaching materials and class documents.\n"
        "Requires a bachelor's degree in education or early childhood education, "
        "experience in early-childhood teaching, good English and Khmer (Japanese is a "
        "plus), MS Office, and a caring, patient manner.",
        {
            "skills": ["Teaching", "Childcare", "MS Office", "Communication"],
            "duty_keywords": ["Lesson Planning", "Child Supervision"],
            "education": ["Bachelor's Degree"],
            "education_fields": ["Education", "Early Childhood Education"],
            "languages": ["Khmer", "English", "Japanese"],
        },
        location="Near Aeon 3, Phnom Penh",
        salary="USD 400 - 700",
        source_file=f"{STARTS}/Class Teacher.jpg",
    ),
    _listing(
        "ds-1081ae976783",
        STARTS,
        "HVAC Engineering Manager",
        "Engineering, Construction & Technical",
        "Lead HVAC engineering projects including RAC, PAC and VRF systems.\n"
        "Handle system design, cooling-load calculations and equipment selection, "
        "conduct site assessments, and coordinate installation, testing and "
        "commissioning.\n"
        "Manage the engineering team and work with clients and contractors. Requires a "
        "bachelor's degree in Mechanical or HVAC Engineering, 7-10 years of HVAC "
        "experience including 5 in a senior or management role, HVAC design and AutoCAD "
        "knowledge, and excellent English; Panasonic or international-brand experience "
        "is an advantage.",
        {
            "skills": ["HVAC Design", "AutoCAD", "Leadership", "Project Management"],
            "duty_keywords": ["Cooling Load Calculation", "Commissioning", "Team Management"],
            "education": ["Bachelor's Degree"],
            "education_fields": ["Mechanical Engineering", "HVAC Engineering"],
            "languages": ["English"],
        },
        location="Boeng Salang, Phnom Penh",
        salary="USD 1,500 - 3,000",
        source_file=f"{STARTS}/HVAC Engineering Manager.jpg",
    ),
    _listing(
        "ds-bc094f8ef41d",
        STARTS,
        "Legal & Asset Recovery Officer",
        "IT, CSE & Finance",
        "Handle legal debt recovery cases and manage property and vehicle sale cases.\n"
        "Coordinate with lawyers and courts, handle Alternative Dispute Resolution "
        "(ADR) cases, and follow up on debt-recovery progress.\n"
        "Experience at a law firm, or in debt recovery at a bank or financial "
        "institution, is preferred. Requires good communication and coordination, "
        "willingness to visit customers, and preferably a driving licence.",
        {
            "skills": ["Legal Research", "Negotiation", "Coordination"],
            "duty_keywords": ["Debt Recovery", "Dispute Resolution", "Asset Sale"],
            "languages": ["Khmer", "English"],
        },
        location="Toul Tompong, Phnom Penh",
        salary="USD 400 - 500",
        source_file=f"{STARTS}/Legal & Asset Recovery Officer.jpg",
    ),
    _listing(
        "ds-fb5ab31fcda5",
        STARTS,
        "Manager, Sales Logistic",
        "Sales, Business & Customer Service",
        "Drive sales growth and expand the customer base by developing sales plans and "
        "identifying new market opportunities.\n"
        "Manage forecasting and budgeting, lead and train the sales team, and build "
        "long-term relationships with customers and partners.\n"
        "Monitor competitors and market trends, and work with other departments on "
        "process and policy compliance. Requires at least 4-7 years of proven sales "
        "experience, preferably in logistics.",
        {
            "skills": ["Sales Planning", "Leadership", "Forecasting", "Negotiation"],
            "duty_keywords": ["Sales Strategy", "Team Management", "Market Intelligence"],
            "languages": ["Khmer", "English"],
        },
        location="Khan Chamkarmon, Phnom Penh",
        salary="USD 1,000 - 2,000",
        source_file=f"{STARTS}/Manager, Sales Logistics.jpg",
    ),
    _listing(
        "ds-474783234a5a",
        STARTS,
        "Production Engineer",
        "Engineering, Construction & Technical",
        "Check the production plan and resolve issues within the scope of work, and "
        "manage the manpower the plan needs.\n"
        "Check materials, machines, tools and equipment, and keep production-line "
        "quality to company and buyer standards.\n"
        "Maintain a safe working environment and food sanitation in the factory. "
        "Requires a bachelor's degree in management, engineering or a related field, at "
        "least one year in food manufacturing or a production line, food-safety and "
        "quality knowledge, business-level English, and willingness to work night shift "
        "when necessary.",
        {
            "skills": ["Production Planning", "Quality Control", "Problem-Solving"],
            "duty_keywords": ["Production Plan", "Food Safety", "Manpower Planning"],
            "education": ["Bachelor's Degree"],
            "education_fields": ["Management", "Engineering"],
            "languages": ["English"],
        },
        location="Porsenchey, Phnom Penh",
        salary="USD 300 - 400",
        source_file=f"{STARTS}/Production Engineer.jpg",
    ),
    _listing(
        "ds-4e9efce687da",
        STARTS,
        "QA/QC Controller, Auditor (Chinese Speaker)",
        "Engineering, Construction & Technical",
        "Run garment quality control and inspection: conduct on-site factory "
        "inspections, drive quality improvement, and oversee mass-production "
        "standards.\n"
        "Investigate the root causes of fabric and sewing defects and design "
        "countermeasures, and report productivity and quality data to the head office "
        "in Japan.\n"
        "Requires at least 4 years in QC inspection, audit or quality management with "
        "garment manufacturing, and business-level English and Chinese.",
        {
            "skills": ["Quality Control", "Auditing", "Defect Analysis", "Reporting"],
            "duty_keywords": ["Factory Inspection", "Root Cause Analysis", "Quality Reporting"],
            "languages": ["English", "Chinese"],
        },
        location="Khan Chamkarmon, Phnom Penh",
        salary="USD 1,200 - 2,000",
        source_file=f"{STARTS}/QA.QC Controller (Chinese Speaker).jpg",
    ),
    _listing(
        "ds-1c52de82b19e",
        STARTS,
        "Restaurant Service Staff",
        "Hospitality, F&B & Services",
        "Welcome and serve customers, take orders, and serve food and drinks.\n"
        "Keep the dining area clean and support daily restaurant operations with good "
        "customer service.\n"
        "Requires a high-school diploma or equivalent, good communication and customer "
        "service skills, a friendly and responsible manner, teamwork, and willingness "
        "to work shifts, weekends and holidays. Previous restaurant experience is an "
        "advantage and fresh graduates are welcome.",
        {
            "skills": ["Customer Service", "Communication", "Teamwork"],
            "duty_keywords": ["Food Service", "Order Taking", "Dining Area Cleanliness"],
            "languages": ["Khmer", "English"],
        },
        location="BKK 1, Phnom Penh",
        salary="USD 300 - 350",
        source_file=f"{STARTS}/Restaurant Service Staff.jpg",
    ),
    _listing(
        "ds-8b0f7c60977a",
        STARTS,
        "Sales AC Engineer",
        "Sales, Business & Customer Service",
        "Build and keep good relationships with dealers, contractors and owners, and "
        "communicate, negotiate and follow up with customers.\n"
        "Prepare tender quotations for the manager's approval, carry out site planning "
        "and progress inspections, and manage equipment delivery and payment "
        "collection.\n"
        "Requires a bachelor's degree in mechanical engineering or a related field, at "
        "least one year in a related industry, good English communication, and strong "
        "negotiation skills.",
        {
            "skills": ["Sales", "Negotiation", "AutoCAD", "Communication"],
            "duty_keywords": ["Quotation", "Site Inspection", "Payment Collection"],
            "education": ["Bachelor's Degree"],
            "education_fields": ["Mechanical Engineering"],
            "languages": ["English"],
        },
        location="Khan Toulkork, Phnom Penh",
        salary="USD 300 - 600",
        source_file=f"{STARTS}/Sales AC Engineer.jpg",
    ),
    _listing(
        "ds-ee76037be4f4",
        STARTS,
        "Sales Loan Officer",
        "Sales, Business & Customer Service",
        "Find and develop new business partners and promote partnership loan "
        "products.\n"
        "Conduct sales activities and research market opportunities.\n"
        "Corporate sales, or sales at a bank or financial institution, is preferred. "
        "Requires good communication and negotiation, the ability to develop business "
        "relationships, willingness to visit customers and partners, and preferably a "
        "driving licence.",
        {
            "skills": ["Sales", "Negotiation", "Market Research"],
            "duty_keywords": ["Business Development", "Loan Products", "Field Visits"],
            "languages": ["Khmer", "English"],
        },
        location="Toul Tompong, Phnom Penh",
        salary="USD 400 - 500",
        source_file=f"{STARTS}/Sales Loan Officer.jpg",
    ),
    _listing(
        "ds-77d38ff29363",
        STARTS,
        "Sales Logistics",
        "Logistics, Warehouse & Driver",
        "Find new customers and promote the company's logistics services.\n"
        "Maintain relationships with existing clients, coordinate with internal teams "
        "to support customers and solve problems, and prepare quotations, proposals and "
        "sales reports.\n"
        "Meet sales targets and follow company policy. Requires a bachelor's degree in "
        "any field, good MS Office skills and basic sales and logistics or "
        "freight-forwarding knowledge; fresh graduates are welcome, and good English "
        "with Chinese is a plus.",
        {
            "skills": ["Sales", "MS Office", "Communication"],
            "duty_keywords": ["Logistics Services", "Quotation", "Sales Reporting"],
            "education": ["Bachelor's Degree"],
            "languages": ["English", "Chinese"],
        },
        location="Khan Chamkarmon, Phnom Penh",
        salary="USD 400 - 650",
        source_file=f"{STARTS}/Sales Logistics.jpg",
    ),
    _listing(
        "ds-2215def78d1c",
        STARTS,
        "Technical Intern Loan Collection",
        "IT, CSE & Finance",
        "Collect payments from Technical Intern Loan customers and follow up with "
        "customers who have rescheduled their payments.\n"
        "Improve overdue-loan collection performance and monitor collection progress.\n"
        "Previous loan-collection experience and team-leader or supervisory experience "
        "are preferred, along with good communication and negotiation, willingness to "
        "work in the field, and preferably a driving licence.",
        {
            "skills": ["Negotiation", "Communication", "Reporting"],
            "duty_keywords": ["Loan Collection", "Payment Follow-up", "Field Visits"],
            "languages": ["Khmer", "English"],
        },
        location="Toul Tompong, Phnom Penh",
        salary="USD 400 - 500",
        source_file=f"{STARTS}/Technical Intern Loan Collection.jpg",
    ),
    _listing(
        "ds-4702dcd838bb",
        CAMBODIA_SECURITIES,
        "Accounting Officer",
        "IT, CSE & Finance",
        "Handle daily accounting transactions and maintain records in QuickBooks, and "
        "prepare and review daily, monthly and annual financial reports.\n"
        "Assist with budgeting, financial planning and performance analysis, and "
        "monitor cash flow, expenses and operational costs.\n"
        "Support tax compliance, SERC reporting, ACAR and CSX requirements, assist with "
        "external audits and annual financial statements, and monitor internal "
        "financial controls. Requires a bachelor's degree in accounting, finance or a "
        "related field, QuickBooks and MS Excel, and an understanding of tax "
        "regulations and accounting principles; accounting and financial reporting "
        "experience is an advantage.",
        {
            "skills": ["QuickBooks", "MS Excel", "Financial Reporting", "Tax Compliance"],
            "duty_keywords": ["Bookkeeping", "Financial Statements", "Budgeting"],
            "education": ["Bachelor's Degree"],
            "education_fields": ["Accounting", "Finance"],
            "languages": ["Khmer", "English"],
        },
        location="Khan Boeung Keng Kang, Phnom Penh",
        source_file=f"{CAMBODIA_SECURITIES}/Accounting Officer",
    ),
    _listing(
        "ds-f85e666bb243",
        MONGKOL,
        "Agricultural Worker (Overseas)",
        "Other",
        "Work in an overseas agricultural placement arranged by MONGKOL HR.\n"
        "Open to applicants aged 18-35 with any education level who are healthy, "
        "patient and hard-working.\n"
        "Requires willingness to live and work abroad, to adapt to the workplace "
        "culture and company rules, to work with a team, and to hold valid personal "
        "documents and a passport.",
        {
            "skills": [],
            "duty_keywords": ["Farm Work", "Manual Labor"],
            "languages": ["Khmer"],
        },
        location="Overseas",
        source_file=MONGKOL_SOURCE,
    ),
    _listing(
        "ds-90ce3d53c302",
        MONGKOL,
        "Construction Worker (Overseas)",
        "Engineering, Construction & Technical",
        "Work in an overseas construction placement arranged by MONGKOL HR.\n"
        "Open to applicants aged 18-35 with any education level who are healthy, "
        "patient and hard-working.\n"
        "Requires willingness to live and work abroad, to adapt to the workplace "
        "culture and company rules, to work with a team, and to hold valid personal "
        "documents and a passport.",
        {
            "skills": [],
            "duty_keywords": ["Construction Work", "Manual Labor"],
            "languages": ["Khmer"],
        },
        location="Overseas",
        source_file=MONGKOL_SOURCE,
    ),
    _listing(
        "ds-f78003c54976",
        MONGKOL,
        "Food Processing Worker (Overseas)",
        "Other",
        "Work in an overseas food-processing placement arranged by MONGKOL HR.\n"
        "Open to applicants aged 18-35 with any education level who are healthy, "
        "patient and hard-working.\n"
        "Requires willingness to live and work abroad, to adapt to the workplace "
        "culture and company rules, to work with a team, and to hold valid personal "
        "documents and a passport.",
        {
            "skills": [],
            "duty_keywords": ["Food Processing", "Production Line"],
            "languages": ["Khmer"],
        },
        location="Overseas",
        source_file=MONGKOL_SOURCE,
    ),
    _listing(
        "ds-8921f659facb",
        MONGKOL,
        "Restaurant Worker (Overseas)",
        "Hospitality, F&B & Services",
        "Work in an overseas restaurant placement arranged by MONGKOL HR.\n"
        "Open to applicants aged 18-35 with any education level who are healthy, "
        "patient and hard-working.\n"
        "Requires willingness to live and work abroad, to adapt to the workplace "
        "culture and company rules, to work with a team, and to hold valid personal "
        "documents and a passport.",
        {
            "skills": [],
            "duty_keywords": ["Restaurant Service", "Kitchen Work"],
            "languages": ["Khmer"],
        },
        location="Overseas",
        source_file=MONGKOL_SOURCE,
    ),
    _listing(
        "ds-078ca852fcae",
        MONGKOL,
        "Elderly Care Worker (Overseas)",
        "Hospitality, F&B & Services",
        "Work in an overseas elderly-care placement arranged by MONGKOL HR.\n"
        "Open to applicants aged 18-35 with any education level who are healthy, "
        "patient and hard-working.\n"
        "Requires willingness to live and work abroad, to adapt to the workplace "
        "culture and company rules, to work with a team, and to hold valid personal "
        "documents and a passport.",
        {
            "skills": ["Caregiving"],
            "duty_keywords": ["Elderly Care", "Personal Care"],
            "languages": ["Khmer"],
        },
        location="Overseas",
        source_file=MONGKOL_SOURCE,
    ),
    _listing(
        "ds-79cf675f0517",
        MONGKOL,
        "Hotel Worker (Overseas)",
        "Hospitality, F&B & Services",
        "Work in an overseas hotel placement arranged by MONGKOL HR.\n"
        "Open to applicants aged 18-35 with any education level who are healthy, "
        "patient and hard-working.\n"
        "Requires willingness to live and work abroad, to adapt to the workplace "
        "culture and company rules, to work with a team, and to hold valid personal "
        "documents and a passport.",
        {
            "skills": [],
            "duty_keywords": ["Hotel Service", "Housekeeping"],
            "languages": ["Khmer"],
        },
        location="Overseas",
        source_file=MONGKOL_SOURCE,
    ),
    _listing(
        "ds-672bfaec4347",
        SOK_CHAMNOL,
        "Housekeeping",
        "Hospitality, F&B & Services",
        "Clean and maintain guest rooms, bathrooms and assigned areas to the hotel's "
        "standards.\n"
        "Change bed linen, make beds, replace towels, replenish guest amenities, and "
        "dust, vacuum, sweep, mop and sanitise furniture, floors and surfaces.\n"
        "Check rooms for cleanliness, maintenance issues and missing items, report "
        "damage and lost-and-found items, and follow hygiene, safety and "
        "chemical-handling procedures. A high-school diploma is preferred; previous "
        "hotel housekeeping experience is an advantage.",
        {
            "skills": ["Housekeeping", "Attention to Detail", "Customer Service"],
            "duty_keywords": ["Room Cleaning", "Linen Change", "Guest Amenities"],
            "languages": ["Khmer", "English"],
        },
        source_file=SOK_CHAMNOL_SOURCE,
    ),
    _listing(
        "ds-dd39617424a3",
        SOK_CHAMNOL,
        "Public Area Attendant",
        "Hospitality, F&B & Services",
        "Clean and maintain public areas including the lobby, corridors, elevators, "
        "staircases and restrooms.\n"
        "Sweep, mop, vacuum, dust and polish floors, furniture and fixtures, sanitise "
        "public restrooms and replenish supplies, and keep outdoor entrances and public "
        "spaces presentable.\n"
        "Collect and dispose of waste, report maintenance issues and safety hazards, "
        "and follow safety and chemical-handling procedures. A high-school diploma is "
        "preferred; cleaning or hospitality experience is an advantage, and the role "
        "requires standing, walking and lifting.",
        {
            "skills": ["Cleaning", "Attention to Detail", "Customer Service"],
            "duty_keywords": ["Public Area Cleaning", "Restroom Maintenance", "Waste Disposal"],
            "languages": ["Khmer", "English"],
        },
        source_file=SOK_CHAMNOL_SOURCE,
    ),
    _listing(
        "ds-1152ddd51da2",
        SOK_CHAMNOL,
        "Construction Worker",
        "Engineering, Construction & Technical",
        "Perform general construction work including site preparation, cleaning and "
        "material handling.\n"
        "Assist with masonry, concrete, plastering, painting and installation, and "
        "assist skilled workers, carpenters, electricians and plumbers.\n"
        "Load, unload and organise materials, follow drawings and work schedules, "
        "operate basic tools safely, and follow workplace safety rules and PPE. Basic "
        "education is preferred; construction-site experience and basic knowledge of "
        "materials and tools are an advantage.",
        {
            "skills": ["Construction", "Material Handling", "Safety Compliance"],
            "duty_keywords": ["Site Preparation", "Concrete Work", "Masonry"],
            "languages": ["Khmer"],
        },
        source_file=SOK_CHAMNOL_SOURCE,
    ),
    _listing(
        "ds-a0c6f619c47a",
        KYUNGSHIN,
        "Korean Translator",
        "HR & Administration",
        "Translate between Korean and Khmer for workers and Korean staff at a factory "
        "in Kandal, and help them communicate on basic day-to-day matters. Two positions "
        "are open.\n"
        "Requires a high-school diploma or above, good Korean (a certificate is an "
        "advantage), MS Office skills, and an age below 28.\n"
        "More than one year of experience is preferred but not required, and factory "
        "experience is an advantage.",
        {
            "skills": ["Korean", "Translation", "MS Office", "Communication"],
            "duty_keywords": ["Interpretation", "Document Translation"],
            "education": ["High School"],
            "languages": ["Korean", "Khmer"],
        },
        location="Khsach Kandal, Kandal Province",
        source_file=f"{KYUNGSHIN}/Recruit Korean translator.docx",
    ),
)


# Rows production still carries from a re-import that collapsed a multi-position
# document into one row titled after the file. Each maps to the listings that
# already describe those roles, so a row is only hidden once its replacement is
# really in the catalog.
STALE_LISTINGS: dict[str, tuple[str, ...]] = {
    "ds-29ef017d9e7b": (
        "ds-dd2eb73006d4",
        "ds-f685410d197d",
        "ds-84aaa00d62cf",
        "ds-9b30e242a7c9",
        "ds-27d533c90fe1",
        "ds-ea8e0ac43be4",
        "ds-ea6a65fb2115",
        "ds-d18375392d9d",
    ),
    "ds-7d6499a00d95": (
        "ds-a967772eb32c",
        "ds-da77df6e9144",
        "ds-48e66de045d6",
        "ds-00fb1eeff4db",
        "ds-7af94ea28661",
    ),
    "ds-ee3b9438f3ba": ("ds-2d8a091f4ae8", "ds-68d8d1a5aaab", "ds-e52f03594647"),
    "ds-28d5e8e80525": ("ds-761f4205c81f", "ds-b04524314eb2", "ds-8e124bdebbd7"),
    "ds-292d621ba7bb": ("ds-03096b021b23", "ds-14035c9fa160"),
    "ds-f8881a771859": ("ds-03096b021b23", "ds-14035c9fa160"),
    "ds-0b647397daa2": (
        "ds-c022193729ac-construction-agriculture-japan",
        "ds-c022193729ac-wedding-car-wall-plastering-singapore",
    ),
    "ds-49dc7bd154f1": (
        "ds-c022193729ac-construction-agriculture-japan",
        "ds-c022193729ac-wedding-car-wall-plastering-singapore",
    ),
    # The same four VW&C jobs were imported twice: once as "VERYWORDS" from a
    # truncated file name, once under the employer's real name. The replacements
    # are the corrected rows, so the duplicates stop showing as separate jobs.
    "ds-0042f7af49ae": ("ds-3c566823c6ce",),
    "ds-003162b27bdc": ("ds-eecfe7f1bc7f",),
    "ds-5af92746c358": ("ds-d3fcd518c3ce",),
    "ds-2003acb73ced": ("ds-028326ad2edd",),
}


def apply_overrides(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rewrite the single-position listings that were titled after their document."""
    result: list[dict[str, Any]] = []
    for record in records:
        patch = LISTING_OVERRIDES.get(str(record.get("id") or ""))
        if patch:
            record = {**record, **patch}
        result.append(record)
    return result


def add_curated_listings(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Add the curated positions the bundled catalog was missing.

    Existing ids are refreshed in place, so production rows take the corrected
    title and body instead of gaining a duplicate.
    """
    result = list(records)
    present = {str(record.get("id") or "") for record in result}
    for record in EXTRA_LISTINGS:
        if record["id"] in present:
            result = [record if item.get("id") == record["id"] else item for item in result]
        else:
            result.append(dict(record))
    return result


_ROLE_FIELDS = (
    "title",
    "summary",
    "category",
    "location",
    "work_type",
    "salary",
    "benefits",
    "headcount",
)


def refresh_curated_children(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Re-apply the curated text to children that are already in the catalog.

    Once a parent is gone, ``apply_role_splits`` cannot rebuild its children, so
    editing a role's summary would otherwise never reach the file - the split
    would look applied while the catalog kept the old wording.
    """
    declared = {
        f"{parent_id}-{role['slug']}": (parent_id, role)
        for parent_id, roles in ROLE_SPLITS.items()
        for role in roles
    }
    result: list[dict[str, Any]] = []
    for record in records:
        listing_id = str(record.get("id") or "")
        hit = declared.get(listing_id)
        if hit:
            parent_id, role = hit
            record = {
                **record,
                **{key: role[key] for key in _ROLE_FIELDS if key in role},
            }
            record["id"] = listing_id
            record["requirements"] = _requirements(role)
            record["split_from"] = parent_id
        result.append(record)
    return result


def declared_child_ids() -> set[str]:
    """Every child listing the curation currently declares."""
    return {
        f"{parent_id}-{role['slug']}"
        for parent_id, roles in ROLE_SPLITS.items()
        for role in roles
    }


def drop_orphan_children(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove a split child whose role was deleted or renamed from the curation.

    Without this, retracting a role leaves a live listing nobody curates any
    more: present in the database, absent from the catalog, archived by nobody.
    """
    declared = declared_child_ids()
    return [
        record
        for record in records
        if not record.get("split_from") or str(record.get("id")) in declared
    ]


def curate_catalog(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The full curation pass: split, retitle, add missing roles, drop stale rows.

    A stale row leaves the catalog only once every listing that replaces it is
    present, so a role is never visible nowhere.
    """
    curated = drop_orphan_children(
        refresh_curated_children(
            apply_overrides(add_curated_listings(apply_role_splits(records)))
        )
    )
    hidden = set(stale_listing_ids(curated))
    return [record for record in curated if record.get("id") not in hidden]


def stale_listing_ids(records: Iterable[dict[str, Any]]) -> list[str]:
    """Stale rows whose replacement listings are all present in the catalog."""
    present = {str(record.get("id") or "").strip() for record in records}
    return [
        stale_id
        for stale_id, replacements in STALE_LISTINGS.items()
        if replacements and all(item in present for item in replacements)
    ]
