import {
  BriefcaseBusiness,
  CalendarDays,
  FileText,
  GraduationCap,
  Languages as LanguagesIcon,
  Mail,
  MapPin,
  Phone,
  Sparkles,
  UserRound,
  UsersRound,
} from "lucide-react";
import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";
import { api } from "../api";
import { CharcoalCV } from "./CharcoalCV";
import { RailCV } from "./RailCV";
import {
  approvedEnglish,
  clean,
  compact,
  courseLine,
  hasText,
  referenceLine,
  sentenceList,
} from "../cv-format";
import type {
  Candidate,
  Certificate,
  Education,
  Experience,
  Reference,
  TemplateId,
} from "../types";
import {
  ASIDE_PHOTO_TEMPLATES,
  CIRCULAR_PHOTO_TEMPLATES,
  POSITION_LABEL_TEMPLATES,
} from "../templates";

const A4_WIDTH = 794;
const A4_HEIGHT = 1123;

type CVBlock =
  | { section: "Work experience"; key: string; kind: "experience"; item: Experience; size: number }
  | { section: "Education"; key: string; kind: "education"; item: Education; size: number }
  | { section: "Short courses"; key: string; kind: "certificate"; item: Certificate; size: number }
  | {
      section: "Soft skills";
      key: string;
      kind: "skills";
      items: string[];
      note?: string;
      size: number;
    }
  | { section: "About me"; key: string; kind: "profile"; text: string; size: number }
  | {
      section: "Languages";
      key: string;
      kind: "language";
      item: { id: string; name: string; proficiency: string };
      size: number;
    }
  | { section: "References"; key: string; kind: "reference"; item: Reference; size: number };

const estimateText = (value: string, lineLength = 76) =>
  Math.max(1, Math.ceil(value.length / lineLength));

/**
 * How much block content one sheet holds, in the estimate units `CVBlock.size`
 * uses. The first page gives up room to the header rule; later pages do not.
 *
 * These were calibrated against a rendered A4 sheet: the earlier 825/950 made
 * the paginator split a CV that visibly fitted, which printed a second sheet
 * holding one course row. `.cv-paper` clips its overflow, so the numbers must
 * stay slightly conservative — every value was checked against a long CV that
 * must NOT be clipped.
 */
const FIRST_PAGE_CAPACITY = 950;
const NEXT_PAGE_CAPACITY = 1080;

function paginate(blocks: CVBlock[], density = 1, firstPageCost = 0) {
  if (!blocks.length) return [[]] as CVBlock[][];
  const pages: CVBlock[][] = [[]];
  let used = 0;
  let capacity = Math.max(320, FIRST_PAGE_CAPACITY - firstPageCost) / density;

  blocks.forEach((block) => {
    const current = pages[pages.length - 1];
    const headingCost = current.some((item) => item.section === block.section) ? 0 : 34;
    const cost = block.size + headingCost;
    if (current.length && used + cost > capacity) {
      pages.push([block]);
      used = block.size + 34;
      capacity = NEXT_PAGE_CAPACITY / density;
    } else {
      current.push(block);
      used += cost;
    }
  });
  return pages;
}

function safeBirthDate(value: string) {
  if (!value) return "";
  // The sheet writes 08.07.1987, which is day-first; `new Date` would read it as
  // month-first (7 August). Year-first and written months keep their meaning.
  const numeric = value.trim().match(/^(\d{1,4})[./-](\d{1,2})[./-](\d{1,4})$/);
  if (numeric) {
    const [first, second, third] = numeric.slice(1).map(Number);
    const yearFirst = first > 31;
    const year = yearFirst ? first : third;
    const month = second;
    const day = yearFirst ? third : first;
    // Reject anything that is not a real calendar date: without this, month 13
    // rolls into next January and prints a date nobody wrote.
    if (year < 1000 || month < 1 || month > 12 || day < 1 || day > 31) return value;
    const parsed = new Date(year, month - 1, day);
    if (
      parsed.getFullYear() === year &&
      parsed.getMonth() === month - 1 &&
      parsed.getDate() === day
    ) {
      return parsed.toLocaleDateString("en-GB", {
        day: "numeric",
        month: "long",
        year: "numeric",
      });
    }
    return value;
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
}

export function PhotoPlaceholder({ name }: { name: string }) {
  return (
    <div className="photo-placeholder">
      <UserRound />
      <span>
        {name
          ? name
              .split(" ")
              .map((part) => part[0])
              .join("")
              .slice(0, 2)
          : ""}
      </span>
    </div>
  );
}

const SECTION_ICONS: Record<string, ReactNode> = {
  Contact: <Phone />,
  Languages: <LanguagesIcon />,
  References: <UsersRound />,
  "Work experience": <BriefcaseBusiness />,
  Education: <GraduationCap />,
  "Short courses": <FileText />,
  "Soft skills": <Sparkles />,
  "About me": <UserRound />,
  Certificates: <FileText />,
};

function CVSection({
  title,
  continued,
  withIcon,
  children,
}: {
  title: string;
  continued?: boolean;
  /** Navy Circle draws a round badge beside the section title. */
  withIcon?: boolean;
  children: ReactNode;
}) {
  // A slug class lets a template style one section (the navy timeline only
  // belongs on Work experience, for example) without counting children.
  const slug = title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/(^-|-$)/g, "");
  return (
    <section className={`cv-section cv-section-${slug}`}>
      <h3>
        {withIcon && <i className="cv-sec-icon">{SECTION_ICONS[title] ?? <UserRound />}</i>}
        <span className="cv-sec-title">{title}</span>
        {continued && <span className="cv-cont">Continued</span>}
      </h3>
      {children}
    </section>
  );
}

/**
 * Modern Blue prints the employer on its own "Company:" line, the way the HRCC
 * reference CVs do, so the role line stays one line even with a long employer
 * name. Every other template keeps the compact "role, company, place" heading.
 */
function renderBlock(block: CVBlock, template: TemplateId) {
  if (block.kind === "profile") {
    return (
      <div className="cv-item cv-item-profile" key={block.key}>
        <p className="cv-inline">{block.text}</p>
      </div>
    );
  }

  if (block.kind === "experience") {
    const experience = block.item;
    const start = clean(experience.start);
    const end = experience.current ? "Present" : clean(experience.end);
    const date = start && end ? `${start}–${end}` : start || end;
    const title = clean(experience.titleEn) || clean(experience.titleKm);
    const company = clean(experience.company);
    const location = clean(experience.location);
    const splitOrg = template === "modern" && Boolean(title) && Boolean(company);
    const role = compact([title, splitOrg ? "" : company, location]).join(", ");
    const bullets = approvedEnglish(experience)
      .split("\n")
      .map((line) => line.replace(/^[-•]\s*/, "").trim())
      .filter(Boolean);
    return (
      <div className="cv-item" key={block.key}>
        {(date || role) && (
          <h4>
            {date && <span className="cv-date">{date} | </span>}
            {role && <b>{role}</b>}
          </h4>
        )}
        {splitOrg && (
          <p className="cv-org">
            <b>Company:</b> {company}
          </p>
        )}
        {bullets.length > 0 && (
          <ul>
            {bullets.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        )}
      </div>
    );
  }

  if (block.kind === "education") {
    const education = block.item;
    const start = clean(education.start);
    const end = clean(education.end);
    const date = start && end && start !== end ? `${start}–${end}` : start || end;
    const school = clean(education.institution);
    const program = clean(education.field) || clean(education.level);
    const detail = clean(education.description);
    const head = compact([school, program]).join(" — ");
    // The school name must never disappear: when the note repeats it, print the
    // note; otherwise keep the school first and add the note after it.
    const sentence = detail
      ? school && detail.toLowerCase().includes(school.toLowerCase())
        ? detail
        : compact([head, detail]).join(". ")
      : head || "School";
    return (
      <div className="cv-item" key={block.key}>
        <p className="cv-inline">
          {date && <b>{date}: </b>}
          {sentence}
        </p>
      </div>
    );
  }

  if (block.kind === "certificate") {
    const certificate = block.item;
    return (
      <div className="cv-item cv-course" key={block.key}>
        <b className="cv-course-name">{courseLine(certificate)}</b>
        {clean(certificate.date) && (
          <span className="cv-course-year">{clean(certificate.date)}</span>
        )}
      </div>
    );
  }

  if (block.kind === "language") {
    return (
      <div className="cv-item cv-main-language" key={block.key}>
        {clean(block.item.name) && <h4>{clean(block.item.name)}</h4>}
        {clean(block.item.proficiency) && <p>{clean(block.item.proficiency)}</p>}
      </div>
    );
  }

  if (block.kind === "reference") {
    const details = referenceLine(block.item);
    return (
      <div className="cv-item" key={block.key}>
        {clean(block.item.name) && <h4>{clean(block.item.name)}</h4>}
        {details && <p>{details}</p>}
        {clean(block.item.phone) && <p>{clean(block.item.phone)}</p>}
        {clean(block.item.email) && <p>{clean(block.item.email)}</p>}
      </div>
    );
  }

  return (
    <div className="skill-block" key={block.key}>
      <p className="skill-copy">{sentenceList(block.items)}</p>
      {block.note && <p className="skill-note">{block.note}</p>}
    </div>
  );
}

export function CVPreview({
  candidate,
  template = candidate.template,
  scale = 1,
  fitWidth = false,
  fontScale = 1,
  spacing = 1,
  includePhoto = true,
  includeReferences = true,
  includeTraining = true,
  onMediaLoading,
}: {
  candidate: Candidate;
  template?: TemplateId;
  scale?: number;
  fitWidth?: boolean;
  fontScale?: number;
  spacing?: number;
  includePhoto?: boolean;
  includeReferences?: boolean;
  includeTraining?: boolean;
  /** Reports whether certificate images are still being fetched. */
  onMediaLoading?: (loading: boolean) => void;
}) {
  const stageRef = useRef<HTMLDivElement>(null);
  const [fittedScale, setFittedScale] = useState(scale);

  useEffect(() => {
    if (!fitWidth || !stageRef.current) return;
    const update = (width: number) =>
      setFittedScale(Math.max(0.2, Math.min(1, (width - 40) / A4_WIDTH)));
    update(stageRef.current.clientWidth);
    const observer = new ResizeObserver((entries) => update(entries[0].contentRect.width));
    observer.observe(stageRef.current);
    return () => observer.disconnect();
  }, [fitWidth]);

  const experiences = candidate.experiences.filter((item) =>
    hasText(
      item.titleEn,
      item.titleKm,
      item.company,
      item.location,
      item.start,
      item.end,
      approvedEnglish(item),
    ),
  );
  const education = candidate.education.filter((item) =>
    hasText(item.institution, item.level, item.field, item.start, item.end, item.description),
  );
  // Two independent lists: a certificate may print a Short courses line, an image
  // page, or both. A row with only a date has no course to name, so it is not a
  // course line anywhere: preview, print view and PPTX agree on that.
  const courses = includeTraining
    ? candidate.certificates.filter((item) => hasText(item.name, item.organization))
    : [];
  const certificates = includeTraining
    ? candidate.certificates.filter((item) => hasText(item.preview, item.fileName, item.fileId))
    : [];
  const skills = candidate.skillsEn.map(clean).filter(Boolean);
  const languages = candidate.languages.filter((item) => hasText(item.name, item.proficiency));
  const references = includeReferences
    ? candidate.references.filter((item) =>
        hasText(item.name, item.relationship, item.organization, item.phone, item.email),
      )
    : [];
  const sidebarLanguages = languages.slice(0, 4);
  const overflowLanguages = languages.slice(4);
  const sidebarReferences = references.slice(0, 3);
  const overflowReferences = references.slice(3);
  const birthDate = safeBirthDate(candidate.birthDate);
  const contactRows = compact([
    clean(candidate.phone) && {
      icon: <Phone />,
      value: clean(candidate.phone),
      sub: candidate.phoneTelegram ? "Telegram" : "",
    },
    clean(candidate.email) && { icon: <Mail />, value: clean(candidate.email), sub: "" },
    birthDate && { icon: <CalendarDays />, value: birthDate, sub: "" },
    (clean(candidate.addressEn) || clean(candidate.addressKm)) && {
      icon: <MapPin />,
      value: clean(candidate.addressEn) || clean(candidate.addressKm),
      sub: "",
    },
  ]);
  const showAside =
    contactRows.length > 0 || sidebarLanguages.length > 0 || sidebarReferences.length > 0;

  const blocks = useMemo<CVBlock[]>(() => {
    const result: CVBlock[] = [];
    const profile =
      candidate.profileEnabled === false
        ? ""
        : clean(candidate.profileEn) || clean(candidate.profileKm);
    if (profile) {
      result.push({
        section: "About me",
        key: "profile",
        kind: "profile",
        text: profile,
        size: 16 + estimateText(profile) * 16,
      });
    }
    experiences.forEach((item) => {
      const bullets = item.descriptionEn.split("\n").filter((line) => line.trim());
      const textLines = bullets.reduce((total, line) => total + estimateText(line), 0);
      result.push({
        section: "Work experience",
        key: item.id,
        kind: "experience",
        item,
        size: 24 + textLines * 16 + (clean(item.location) ? 12 : 0),
      });
    });
    education.forEach((item) =>
      result.push({
        section: "Education",
        key: item.id,
        kind: "education",
        item,
        size:
          16 +
          estimateText(clean(item.institution)) * 12 +
          estimateText(clean(item.description)) * 12,
      }),
    );
    courses.forEach((item) =>
      result.push({
        section: "Short courses",
        key: item.id,
        kind: "certificate",
        item,
        size: 15 + estimateText(courseLine(item)) * 12 + (clean(item.date) ? 12 : 0),
      }),
    );
    if (skills.length) {
      const note = clean(candidate.skillsNoteEn ?? "");
      result.push({
        section: "Soft skills",
        key: "skills",
        kind: "skills",
        items: skills,
        note: note || undefined,
        size: 15 + estimateText(skills.join(", ")) * 13 + (note ? 14 + estimateText(note) * 16 : 0),
      });
    }
    overflowLanguages.forEach((item) =>
      result.push({
        section: "Languages",
        key: item.id,
        kind: "language",
        item,
        size: 38,
      }),
    );
    overflowReferences.forEach((item) =>
      result.push({
        section: "References",
        key: item.id,
        kind: "reference",
        item,
        size:
          42 +
          estimateText(
            compact([referenceLine(item), clean(item.phone), clean(item.email)]).join(" "),
          ) *
            12,
      }),
    );
    return result;
  }, [
    candidate.profileEn,
    candidate.profileKm,
    candidate.profileEnabled,
    candidate.skillsNoteEn,
    experiences,
    education,
    courses,
    skills,
    overflowLanguages,
    overflowReferences,
  ]);

  // The paginator works on estimates, and an estimate that is too generous
  // clips silently (`.cv-paper` and the continuation body both hide overflow).
  // Each render is measured; if a page's content is taller than its box the
  // same blocks are re-paginated a little tighter, up to a hard stop.
  const layoutKey = useMemo(
    () =>
      `${candidate.id}|${template}|${fontScale}|${spacing}|${blocks.length}|${blocks.reduce(
        (sum, b) => sum + b.size,
        0,
      )}`,
    [candidate.id, template, fontScale, spacing, blocks],
  );
  const [tightening, setTightening] = useState({ key: layoutKey, value: 1 });
  const densityBump = tightening.key === layoutKey ? tightening.value : 1;

  // HRCC Form Sheet stacks the sidebar above the main column, so its height is
  // part of page 1's budget. Everything else keeps the sidebar in its own
  // column and pays nothing. The height is measured, not guessed.
  const asideRef = useRef<HTMLElement | null>(null);
  const [asideCost, setAsideCost] = useState(0);
  const stackedAside = template === "sheet";

  useLayoutEffect(() => {
    if (!stackedAside) {
      setAsideCost((current) => (current === 0 ? current : 0));
      return;
    }
    const element = asideRef.current;
    if (!element) return;
    const height = element.offsetHeight;
    setAsideCost((current) => (Math.abs(current - height) > 2 ? height : current));
  });

  const pages = useMemo(
    () =>
      paginate(
        blocks,
        Math.max(0.8, fontScale * spacing) * densityBump,
        stackedAside ? asideCost : 0,
      ),
    [blocks, fontScale, spacing, densityBump, stackedAside, asideCost],
  );
  useLayoutEffect(() => {
    const stage = stageRef.current;
    if (!stage) return;
    const cropped = [...stage.querySelectorAll(".cv-paper")].some((paper) => {
      if (paper.classList.contains("cv-certificate-page")) return false;
      const paperBox = paper.getBoundingClientRect();
      if (paperBox.height === 0) return false; // hidden copy: nothing to measure
      const footer = paper.querySelector("footer");
      const limit = footer ? footer.getBoundingClientRect().top : paperBox.bottom;

      return [...paper.querySelectorAll("main")].some((main) => {
        // A fixed-height body (`.cv-continuation-content`) never grows, so its
        // own box always ends at the footer: ask the box whether it is holding
        // back content instead of measuring the box.
        if (main.scrollHeight > main.clientHeight + 2) return true;
        // Everything else is in flow; compare the deepest child, not `main`,
        // which stretches to the grid row and would report a tall sidebar as
        // an overflow.
        const last = main.lastElementChild;
        return Boolean(last && last.getBoundingClientRect().bottom > limit + 2);
      });
    });
    if (cropped && densityBump < 1.5) {
      setTightening({ key: layoutKey, value: Number((densityBump + 0.06).toFixed(2)) });
    }
  }, [pages, densityBump, layoutKey]);

  const resolvedScale = fitWidth ? fittedScale : scale;

  // Certificate pages: six images per A4 sheet, 2 × 3. Files stored on the
  // server are auth-protected, so they are fetched as data URLs like the photo.
  // The cache lives in a ref so toggling certificates off and on, or re-rendering
  // a template preview, never re-downloads the same file.
  const remoteCache = useRef<Record<string, string>>({});
  const [remoteCertImages, setRemoteCertImages] = useState<Record<string, string>>({});
  // Keyed by file, not by certificate: replacing a certificate keeps its id and
  // only changes the file, so an id-keyed cache would keep showing the old one.
  const certCacheKey = (item: Certificate) => `${item.id}:${item.fileId ?? ""}`;
  const certificateKey = certificates
    .map((item) => `${item.id}:${item.fileId ?? ""}:${item.preview ? "local" : "remote"}`)
    .join("|");
  useEffect(() => {
    if (!includeTraining) {
      onMediaLoading?.(false);
      return;
    }
    const missing = candidate.certificates.filter(
      (item) =>
        item.fileId &&
        !item.preview &&
        item.fileType !== "application/pdf" &&
        !remoteCache.current[certCacheKey(item)],
    );
    if (!missing.length) {
      onMediaLoading?.(false);
      return;
    }
    let alive = true;
    onMediaLoading?.(true);
    void (async () => {
      const loaded = await Promise.all(
        missing.map(
          async (item) =>
            [certCacheKey(item), await api.fileDataUrl(candidate.id, item.fileId!)] as const,
        ),
      );
      for (const [key, url] of loaded) if (url) remoteCache.current[key] = url;
      if (!alive) return;
      // Drop entries for files that no longer belong to this CV.
      const valid = new Set(
        candidate.certificates.filter((item) => item.fileId).map((item) => certCacheKey(item)),
      );
      for (const key of Object.keys(remoteCache.current)) {
        if (!valid.has(key)) delete remoteCache.current[key];
      }
      setRemoteCertImages({ ...remoteCache.current });
      onMediaLoading?.(false);
    })();
    return () => {
      alive = false;
    };
    // `certificateKey` captures every file id; `candidate.id` scopes the fetch.
  }, [candidate.id, certificateKey, includeTraining]);

  const certificatePages = useMemo(() => {
    const groups: Certificate[][] = [];
    for (let index = 0; index < certificates.length; index += 4) {
      groups.push(certificates.slice(index, index + 4));
    }
    return groups;
  }, [certificates]);
  const pageBase = template === "muth" || template === "charcoal" ? 1 : pages.length;
  const totalPages = pageBase + certificatePages.length;

  const renderMain = (pageBlocks: CVBlock[], pageIndex: number) => {
    const sections = [...new Set(pageBlocks.map((block) => block.section))];
    return sections.map((section) => {
      const sectionBlocks = pageBlocks.filter((block) => block.section === section);
      const continued =
        pageIndex > 0 &&
        pages.slice(0, pageIndex).some((page) => page.some((b) => b.section === section));
      return (
        <CVSection
          title={section}
          continued={continued}
          withIcon={template === "navy"}
          key={`${pageIndex}-${section}`}
        >
          {sectionBlocks.map((block) => renderBlock(block, template))}
        </CVSection>
      );
    });
  };

  const renderCertificates = (base: number) =>
    certificatePages.map((group, pageIndex) => {
      const pageNumber = base + pageIndex + 1;
      const total = base + certificatePages.length;
      return (
        <div
          className="cv-page-slot"
          key={`certificates-${pageIndex}`}
          style={
            {
              width: A4_WIDTH * resolvedScale,
              height: A4_HEIGHT * resolvedScale,
            } as CSSProperties
          }
        >
          <article
            className={`cv-paper cv-${template} cv-certificate-page`}
            style={
              {
                "--preview-scale": resolvedScale,
                "--font-scale": fontScale,
                "--section-space": spacing,
              } as CSSProperties
            }
          >
            {candidate.isDemo && (
              <div className="cv-demo-label">DEMO · FICTIONAL DATA · NOT A REAL CANDIDATE</div>
            )}
            <CVSection title="Certificates" withIcon={template === "navy"}>
              <div className="cv-certificate-grid">
                {group.map((certificate) => {
                  const image =
                    certificate.preview ??
                    remoteCertImages[`${certificate.id}:${certificate.fileId ?? ""}`];
                  const isPdf = certificate.fileType === "application/pdf";
                  return (
                    <figure key={certificate.id}>
                      {image && !isPdf ? (
                        <img src={image} alt={certificate.fileName ?? "Certificate"} />
                      ) : (
                        <div className="cv-certificate-file">
                          <FileText />
                          <b>{certificate.fileName ?? "Document"}</b>
                          <span>
                            {certificate.fileType === "application/pdf"
                              ? "PDF · open the original to read it"
                              : "Image preview unavailable"}
                          </span>
                        </div>
                      )}
                    </figure>
                  );
                })}
              </div>
            </CVSection>
            <footer>
              <b>{total > 1 ? `Page ${pageNumber} of ${total}` : ""}</b>
            </footer>
          </article>
          <span className="cv-page-indicator">
            A4 · Page {pageNumber} of {total}
          </span>
        </div>
      );
    });

  if (template === "muth" || template === "charcoal") {
    const CustomSheet = template === "charcoal" ? CharcoalCV : RailCV;
    return (
      <div className="cv-stage" ref={stageRef}>
        <div
          className="cv-page-slot"
          style={
            {
              width: A4_WIDTH * resolvedScale,
              height: A4_HEIGHT * resolvedScale,
            } as CSSProperties
          }
        >
          <CustomSheet
            candidate={candidate}
            scale={resolvedScale}
            fontScale={fontScale}
            spacing={spacing}
            includePhoto={includePhoto}
            includeReferences={includeReferences}
            includeTraining={includeTraining}
          />
          <span className="cv-page-indicator">A4 · Page 1 of {1 + certificatePages.length}</span>
        </div>
        {renderCertificates(1)}
      </div>
    );
  }

  return (
    <div className="cv-stage" ref={stageRef}>
      {pages.map((pageBlocks, pageIndex) => (
        <div
          className="cv-page-slot"
          key={pageIndex}
          style={
            {
              width: A4_WIDTH * resolvedScale,
              height: A4_HEIGHT * resolvedScale,
            } as CSSProperties
          }
        >
          <article
            className={`cv-paper cv-${template} ${pageIndex > 0 ? "cv-continuation-page" : ""}`}
            style={
              {
                "--preview-scale": resolvedScale,
                "--font-scale": fontScale,
                "--section-space": spacing,
              } as CSSProperties
            }
          >
            {candidate.isDemo && (
              <div className="cv-demo-label">DEMO · FICTIONAL DATA · NOT A REAL CANDIDATE</div>
            )}
            {pageIndex === 0 ? (
              <>
                <header className="cv-head">
                  {includePhoto &&
                    (!ASIDE_PHOTO_TEMPLATES.has(template) || !showAside) &&
                    candidate.photo &&
                    candidate.photoCropConfirmed !== false && (
                      <div
                        className={`cv-photo ${
                          CIRCULAR_PHOTO_TEMPLATES.has(template) ? "cv-photo-circle" : ""
                        }`}
                      >
                        <img
                          src={candidate.photo}
                          alt=""
                          style={{
                            objectPosition: `${candidate.photoPositionX ?? 50}% ${candidate.photoPosition}%`,
                            transform: `scale(${candidate.photoZoom ?? 1})`,
                          }}
                        />
                      </div>
                    )}
                  <div>
                    <h1>{clean(candidate.nameEn) || clean(candidate.nameKm) || "Candidate"}</h1>
                    {(clean(candidate.positionEn) || clean(candidate.positionKm)) && (
                      <p>
                        {POSITION_LABEL_TEMPLATES.has(template) && (
                          <span className="cv-position-label">Position applied for: </span>
                        )}
                        <b>{clean(candidate.positionEn) || clean(candidate.positionKm)}</b>
                      </p>
                    )}
                  </div>
                </header>
                <div className={`cv-columns ${showAside ? "" : "cv-no-sidebar"}`}>
                  {showAside && (
                    <aside ref={asideRef}>
                      {includePhoto &&
                        ASIDE_PHOTO_TEMPLATES.has(template) &&
                        candidate.photo &&
                        candidate.photoCropConfirmed !== false && (
                          <div
                            className={`cv-photo cv-photo-aside ${
                              CIRCULAR_PHOTO_TEMPLATES.has(template) ? "cv-photo-circle" : ""
                            }`}
                          >
                            <img
                              src={candidate.photo}
                              alt=""
                              style={{
                                objectPosition: `${candidate.photoPositionX ?? 50}% ${candidate.photoPosition}%`,
                                transform: `scale(${candidate.photoZoom ?? 1})`,
                              }}
                            />
                          </div>
                        )}
                      {contactRows.length > 0 && (
                        <CVSection title="Contact" withIcon={template === "navy"}>
                          <div className="cv-contact">
                            {contactRows.map((row) => (
                              <p key={row.value}>
                                {row.icon}
                                <span>
                                  {row.value}
                                  {row.sub && (
                                    <>
                                      <br />
                                      <em className="cv-caption">({row.sub})</em>
                                    </>
                                  )}
                                </span>
                              </p>
                            ))}
                          </div>
                        </CVSection>
                      )}
                      {sidebarLanguages.length > 0 && (
                        <CVSection title="Languages" withIcon={template === "navy"}>
                          <div className="language-list">
                            {sidebarLanguages.map((language) => (
                              <p key={language.id}>
                                {clean(language.name) && <b>{clean(language.name)}</b>}
                                {clean(language.proficiency) && (
                                  <span>{clean(language.proficiency)}</span>
                                )}
                              </p>
                            ))}
                          </div>
                        </CVSection>
                      )}
                      {sidebarReferences.length > 0 && (
                        <CVSection title="References" withIcon={template === "navy"}>
                          <div className="cv-reference-list">
                            {sidebarReferences.map((reference) => (
                              <div className="cv-ref" key={reference.id}>
                                {clean(reference.name) && <b>{clean(reference.name)}</b>}
                                {referenceLine(reference) && (
                                  <span>{referenceLine(reference)}</span>
                                )}
                                {clean(reference.phone) && <span>{clean(reference.phone)}</span>}
                                {clean(reference.email) && <span>{clean(reference.email)}</span>}
                              </div>
                            ))}
                          </div>
                        </CVSection>
                      )}
                    </aside>
                  )}
                  <main>{renderMain(pageBlocks, pageIndex)}</main>
                </div>
              </>
            ) : (
              <>
                <header className="cv-continuation-head">
                  <div>
                    <h2>{clean(candidate.nameEn) || clean(candidate.nameKm) || "Candidate"}</h2>
                    {(clean(candidate.positionEn) || clean(candidate.positionKm)) && (
                      <p>{clean(candidate.positionEn) || clean(candidate.positionKm)}</p>
                    )}
                  </div>
                  <span>CV continuation</span>
                </header>
                <main className="cv-continuation-content">{renderMain(pageBlocks, pageIndex)}</main>
              </>
            )}
            <footer>
              <b>{totalPages > 1 ? `Page ${pageIndex + 1} of ${totalPages}` : ""}</b>
            </footer>
          </article>
          <span className="cv-page-indicator">
            A4 · Page {pageIndex + 1} of {totalPages}
          </span>
        </div>
      ))}
      {renderCertificates(pageBase)}
    </div>
  );
}
