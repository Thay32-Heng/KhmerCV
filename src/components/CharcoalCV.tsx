import { CalendarDays, Mail, MapPin, Phone } from "lucide-react";
import type { CSSProperties } from "react";
import { approvedEnglish, clean, compact, courseLine, hasText } from "../cv-format";
import type { Candidate } from "../types";

/**
 * "Charcoal Navy" — dark slate-navy sidebar (#2f3b4c) with a circular portrait,
 * Contact, Work Experience, Education, and Language on the left; uppercase name,
 * Position Applied For, About Me, Skills, and 2-column References on the right.
 */

const SECTION_GAP = 22;

export function CharcoalCV({
  candidate,
  scale = 1,
  fontScale = 1,
  spacing = 1,
  includePhoto = true,
  includeReferences = true,
  includeTraining = true,
}: {
  candidate: Candidate;
  scale?: number;
  fontScale?: number;
  spacing?: number;
  includePhoto?: boolean;
  includeReferences?: boolean;
  includeTraining?: boolean;
}) {
  const name = clean(candidate.nameEn) || clean(candidate.nameKm) || "Candidate";
  const position = clean(candidate.positionEn) || clean(candidate.positionKm);
  const profile =
    candidate.profileEnabled === false
      ? ""
      : clean(candidate.profileEn) || clean(candidate.profileKm);

  const photo =
    includePhoto && candidate.photo && candidate.photoCropConfirmed !== false
      ? candidate.photo
      : "";

  const contact = compact([
    clean(candidate.phone) && {
      key: "phone",
      icon: <Phone />,
      value: clean(candidate.phone),
      sub: candidate.phoneTelegram ? "(Telegram)" : "",
    },
    (clean(candidate.addressEn) || clean(candidate.addressKm)) && {
      key: "address",
      icon: <MapPin />,
      value: clean(candidate.addressEn) || clean(candidate.addressKm),
      sub: "",
    },
    clean(candidate.email) && {
      key: "email",
      icon: <Mail />,
      value: clean(candidate.email),
      sub: "",
    },
    clean(candidate.birthDate) && {
      key: "birth",
      icon: <CalendarDays />,
      value: clean(candidate.birthDate),
      sub: "",
    },
  ]);

  const experienceBullets: string[] = [];
  candidate.experiences
    .filter((item) =>
      hasText(item.titleEn, item.titleKm, item.company, item.location, item.start, item.end) ||
      Boolean(approvedEnglish(item)),
    )
    .forEach((item) => {
      const bullets = approvedEnglish(item)
        .split("\n")
        .map((line) => line.replace(/^[-•]\s*/, "").trim())
        .filter(Boolean);
      if (bullets.length > 0) {
        experienceBullets.push(...bullets);
      } else {
        const start = clean(item.start);
        const end = item.current ? "Present" : clean(item.end);
        const period = start && end ? `${start}-${end}` : start || end;
        const summary = compact([
          clean(item.titleEn) || clean(item.titleKm),
          clean(item.company),
          period ? `(${period})` : "",
        ]).join(" — ");
        if (summary) experienceBullets.push(summary);
      }
    });

  const educationBullets = candidate.education
    .filter((item) => hasText(item.institution, item.level, item.field, item.start, item.end))
    .map((item) => {
      const school = clean(item.institution) || clean(item.level);
      const start = clean(item.start);
      const end = clean(item.end);
      const period = start && end ? `${start}-${end}` : start || end;
      const base = school + (period ? ` (${period})` : "");
      return compact([base, clean(item.field)]).join(" — ");
    })
    .filter(Boolean);

  const languages = candidate.languages.filter((item) => hasText(item.name, item.proficiency));
  const skills = candidate.skillsEn.map(clean).filter(Boolean);
  const rawSkillsNote = (candidate.skillsNoteEn ?? "").trim();
  const isSkillsNoteList = /^\s*[-•*]/m.test(rawSkillsNote);
  const skillsNoteBullets = isSkillsNoteList
    ? rawSkillsNote
        .split(/\r?\n/)
        .map((line) => line.replace(/^\s*[-•*]\s*/, "").trim())
        .filter(Boolean)
    : [];
  const skillsNoteParagraph = !isSkillsNoteList ? clean(rawSkillsNote) : "";
  const courses = candidate.certificates
    .filter((item) => includeTraining && hasText(item.name, item.organization))
    .map((item) => courseLine(item))
    .filter(Boolean);

  const references = candidate.references.filter(
    (item) =>
      includeReferences &&
      hasText(item.name, item.relationship, item.organization, item.phone, item.email),
  );

  return (
    <article
      className="cv-paper cv-charcoal"
      style={
        {
          transform: `scale(${scale})`,
          transformOrigin: "top left",
          "--cv-font-scale": fontScale,
          "--cv-space": spacing,
        } as CSSProperties
      }
    >
      <aside className="charcoal-rail">
        {photo && (
          <div className="charcoal-photo">
            <img src={photo} alt={name} />
          </div>
        )}

        <div className="charcoal-rail-body" style={{ gap: SECTION_GAP * spacing }}>
          {contact.length > 0 && (
            <section className="charcoal-rail-section">
              <h3>Contact</h3>
              <div className="charcoal-contact">
                {contact.map((item) => (
                  <p key={item.key}>
                    {item.icon}
                    <span>
                      {item.value}
                      {item.sub && <em> {item.sub}</em>}
                    </span>
                  </p>
                ))}
              </div>
            </section>
          )}

          {experienceBullets.length > 0 && (
            <section className="charcoal-rail-section">
              <h3>Work Experience</h3>
              <ul className="charcoal-rail-list">
                {experienceBullets.map((line, index) => (
                  <li key={`${index}-${line.slice(0, 16)}`}>{line}</li>
                ))}
              </ul>
            </section>
          )}

          {educationBullets.length > 0 && (
            <section className="charcoal-rail-section">
              <h3>Education</h3>
              <ul className="charcoal-rail-list">
                {educationBullets.map((line, index) => (
                  <li key={`${index}-${line.slice(0, 16)}`}>{line}</li>
                ))}
              </ul>
            </section>
          )}

          {courses.length > 0 && (
            <section className="charcoal-rail-section">
              <h3>Certificates</h3>
              <ul className="charcoal-rail-list">
                {courses.map((course, index) => (
                  <li key={`course-${index}-${course.slice(0, 16)}`}>{course}</li>
                ))}
              </ul>
            </section>
          )}

          {languages.length > 0 && (
            <section className="charcoal-rail-section">
              <h3>Language</h3>
              <div className="charcoal-languages">
                {languages.map((item) => {
                  const langName = clean(item.name);
                  const level = clean(item.proficiency);
                  return (
                    <p key={item.id}>
                      {langName}
                      {level ? ` (${level})` : ""}
                    </p>
                  );
                })}
              </div>
            </section>
          )}
        </div>
      </aside>

      <main className="charcoal-main" style={{ gap: SECTION_GAP * spacing }}>
        <header className="charcoal-head">
          <h1>{name}</h1>
        </header>

        {position && (
          <section className="charcoal-position-block">
            <h2>Position Applied For:</h2>
            <p>{position}</p>
          </section>
        )}

        {profile && (
          <section className="charcoal-section">
            <h2>About Me</h2>
            <p className="charcoal-text">{profile}</p>
          </section>
        )}

        {(skills.length > 0 || skillsNoteBullets.length > 0 || skillsNoteParagraph) && (
          <section className="charcoal-section">
            <h2>Skills</h2>
            {(skills.length > 0 || skillsNoteBullets.length > 0) && (
              <ul className="charcoal-skills">
                {skills.map((skill, index) => (
                  <li key={`${index}-${skill}`}>{skill}</li>
                ))}
                {skillsNoteBullets.map((line, index) => (
                  <li key={`note-${index}-${line.slice(0, 16)}`}>{line}</li>
                ))}
              </ul>
            )}
            {skillsNoteParagraph && (
              <p className="charcoal-text charcoal-skills-note">{skillsNoteParagraph}</p>
            )}
          </section>
        )}

        {references.length > 0 && (
          <section className="charcoal-section">
            <h2>References</h2>
            <div className="charcoal-refs">
              {references.map((item) => {
                const heading = clean(item.relationship) || clean(item.name);
                const sub =
                  clean(item.relationship) && clean(item.name) ? clean(item.name) : "";
                return (
                  <div className="charcoal-ref" key={item.id}>
                    {heading && <b>{heading}</b>}
                    {sub && <span>{sub}</span>}
                    {clean(item.phone) && (
                      <p>
                        <strong>Phone:</strong> {clean(item.phone)}
                      </p>
                    )}
                    {clean(item.email) && <p>{clean(item.email)}</p>}
                  </div>
                );
              })}
            </div>
          </section>
        )}
      </main>
    </article>
  );
}
