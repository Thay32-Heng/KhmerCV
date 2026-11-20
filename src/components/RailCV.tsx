import { CalendarDays, Mail, MapPin, Phone } from "lucide-react";
import type { CSSProperties } from "react";
import { approvedEnglish, clean, compact, courseLine, hasText, referenceLine } from "../cv-format";
import type { Candidate } from "../types";

/**
 * "Slate Rail" — a dark-grey rail with an arched portrait, contact, education,
 * soft skills and languages on the left; name, timeline work history, training
 * and references on the right.
 *
 * The layout is a single sheet on purpose: like the printed CV it is modelled
 * on, this template is one page, so the rail sections cannot change column.
 * Templates that need pagination stay on the generic `CVPreview` engine.
 */

const SECTION_GAP = 28;

export function RailCV({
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
  // The "Show About me on the CV" toggle applies here too: the preview must
  // never promise a section the Modern Blue export will drop.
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
    (clean(candidate.addressEn) || clean(candidate.addressKm)) && {
      key: "address",
      icon: <MapPin />,
      value: clean(candidate.addressEn) || clean(candidate.addressKm),
      sub: "",
    },
  ]);

  const education = candidate.education.filter((item) =>
    hasText(item.institution, item.level, item.field, item.start, item.end),
  );
  const skills = candidate.skillsEn.map(clean).filter(Boolean);
  const languages = candidate.languages.filter((item) => hasText(item.name, item.proficiency));

  const experiences = candidate.experiences
    .filter((item) =>
      hasText(item.titleEn, item.titleKm, item.company, item.location, item.start, item.end),
    )
    .map((item) => {
      const start = clean(item.start);
      const end = item.current ? "Present" : clean(item.end);
      const period = start && end ? `${start} - ${end}` : start || end;
      const bullets = approvedEnglish(item)
        .split("\n")
        .map((line) => line.replace(/^[-•]\s*/, "").trim())
        .filter(Boolean);
      return {
        id: item.id,
        company: clean(item.company),
        location: clean(item.location),
        period,
        role: clean(item.titleEn) || clean(item.titleKm),
        bullets,
      };
    })
    .filter((item) => item.company || item.role || item.bullets.length > 0);

  const courses = candidate.certificates
    .filter((item) => includeTraining && hasText(item.name, item.organization))
    .map((item) => ({
      id: item.id,
      date: clean(item.date),
      name: courseLine(item),
    }));

  const references = candidate.references.filter(
    (item) =>
      includeReferences &&
      hasText(item.name, item.relationship, item.organization, item.phone, item.email),
  );

  return (
    <article
      className="cv-paper cv-muth"
      style={
        {
          "--preview-scale": scale,
          "--font-scale": fontScale,
          "--section-space": spacing,
        } as CSSProperties
      }
    >
      {candidate.isDemo && (
        <div className="cv-demo-label">DEMO · FICTIONAL DATA · NOT A REAL CANDIDATE</div>
      )}

      <span className="muth-tab" aria-hidden="true" />
      <aside className="muth-rail">
        {photo && (
          <div className="muth-photo">
            <img
              src={photo}
              alt=""
              style={{
                objectPosition: `${candidate.photoPositionX ?? 50}% ${candidate.photoPosition}%`,
                transform: `scale(${candidate.photoZoom ?? 1})`,
              }}
            />
          </div>
        )}

        <div className="muth-rail-body" style={{ gap: SECTION_GAP * spacing }}>
          {contact.length > 0 && (
            <section>
              <h3>Contact</h3>
              <div className="muth-contact">
                {contact.map((row) => (
                  <p key={row.key}>
                    {row.icon}
                    <span>
                      {row.value}
                      {row.sub && <em>{row.sub}</em>}
                    </span>
                  </p>
                ))}
              </div>
            </section>
          )}

          {education.length > 0 && (
            <section>
              <h3>Education</h3>
              {education.map((item) => {
                const period = compact([clean(item.start), clean(item.end)]).join(" - ");
                const detail = clean(item.field) || clean(item.level);
                return (
                  <div className="muth-edu" key={item.id}>
                    {clean(item.institution) && <b>{clean(item.institution)}</b>}
                    {period && <span>{period}</span>}
                    {detail && <p>{detail}</p>}
                  </div>
                );
              })}
            </section>
          )}

          {skills.length > 0 && (
            <section>
              <h3>Soft skills</h3>
              <ul className="muth-list">
                {skills.map((skill) => (
                  <li key={skill}>{skill}</li>
                ))}
              </ul>
            </section>
          )}

          {languages.length > 0 && (
            <section>
              <h3>Languages</h3>
              <ul className="muth-list">
                {languages.map((item) => (
                  <li key={item.id}>
                    {clean(item.name)}
                    {clean(item.proficiency) ? ` (${clean(item.proficiency)})` : ""}
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </aside>

      <main className="muth-main">
        <header className="muth-head">
          <h1>{name}</h1>
          {position && <p className="muth-position">{position}</p>}
          <i className="muth-flourish" aria-hidden="true" />
        </header>

        {profile && (
          <section className="muth-section">
            <h2>About me</h2>
            <p className="muth-text">{profile}</p>
          </section>
        )}

        {experiences.length > 0 && (
          <section className="muth-section">
            <h2>Work experience</h2>
            <div className="muth-timeline">
              {experiences.map((job) => {
                const org = compact([job.company, job.location]).join(" | ");
                return (
                  <article className="muth-job" key={job.id}>
                    <div className="muth-job-head">
                      <b>{org || job.role}</b>
                      {job.period && <span>{job.period}</span>}
                    </div>
                    {org && job.role && <p className="muth-job-role">{job.role}</p>}
                    {job.bullets.length > 0 && (
                      <ul>
                        {job.bullets.map((line) => (
                          <li key={line}>{line}</li>
                        ))}
                      </ul>
                    )}
                  </article>
                );
              })}
            </div>
          </section>
        )}

        {courses.length > 0 && (
          <section className="muth-section">
            <h2>Training and courses</h2>
            {courses.map((course) => (
              <div className="muth-course" key={course.id}>
                <b>{course.name}</b>
                {course.date && <time>{course.date}</time>}
              </div>
            ))}
          </section>
        )}

        {references.length > 0 && (
          <section className="muth-section">
            <h2>Reference</h2>
            <div className="muth-refs">
              {references.map((item) => (
                <div className="muth-ref" key={item.id}>
                  {clean(item.name) && <b>{clean(item.name)}</b>}
                  {referenceLine(item) && <span>{referenceLine(item)}</span>}
                  {clean(item.phone) && <span>{clean(item.phone)}</span>}
                  {clean(item.email) && <span>{clean(item.email)}</span>}
                </div>
              ))}
            </div>
          </section>
        )}
      </main>
    </article>
  );
}
