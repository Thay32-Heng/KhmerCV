import { Plus, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import {
  collectJobHardSkills,
  collectJobSoftSkills,
  DATASHEET_BY_ID,
  normalizeKeyword,
} from "../jobKeywords";
import type {
  JobListing,
  JobRequirements,
  RequirementCategory,
  RequirementPriority,
  RequirementPriorityEntry,
} from "../types";
import { Button, Input, Modal, Select } from "./ui";

type RequirementRow = {
  id: string;
  category: RequirementCategory;
  value: string;
  priority: RequirementPriority;
};

type RequirementGroup = {
  title: string;
  description: string;
  category: RequirementCategory;
  rows: RequirementRow[];
};

const groupsFor = (job: JobListing): RequirementGroup[] => {
  const requirements = job.requirements;
  const softKeys = new Set(collectJobSoftSkills(job).map(normalizeKeyword));
  const hardKeys = new Set(collectJobHardSkills(job).map(normalizeKeyword));
  const duties = requirements.duty_keywords?.length
    ? requirements.duty_keywords
    : (DATASHEET_BY_ID.get(job.id)?.requirements?.duty_keywords ?? []);
  const priorities = new Map(
    (requirements.priorities ?? []).map((item) => [
      `${item.category}:${normalizeKeyword(item.value)}`,
      item.priority,
    ]),
  );
  const makeRows = (
    category: RequirementCategory,
    values: readonly string[],
    kind?: "hard" | "soft",
  ): RequirementRow[] => {
    const seen = new Set<string>();
    return values
      .filter((value) => value.trim())
      .filter((value) => {
        const key = normalizeKeyword(value);
        if (kind === "hard") return hardKeys.has(key) && !softKeys.has(key);
        if (kind === "soft") return softKeys.has(key);
        return true;
      })
      .filter((value) => {
        const key = normalizeKeyword(value);
        if (seen.has(key)) return false;
        seen.add(key);
        return true;
      })
      .map((value, index) => ({
        id: `${category}:${normalizeKeyword(value)}:${index}`,
        category,
        value,
        priority: priorities.get(`${category}:${normalizeKeyword(value)}`) ?? "preferred",
      }));
  };
  return [
    {
      title: "Work roles and experience",
      description: "Relevant roles, tasks, and completed or in-progress training requirements.",
      category: "experience",
      rows: makeRows("experience", requirements.experience),
    },
    {
      title: "Hard skills",
      description: "Technical or job-specific skills; kept inside Work Experience.",
      category: "skills",
      rows: makeRows("skills", collectJobHardSkills(job), "hard"),
    },
    {
      title: "Work duties",
      description: "Group repeated duties into a smaller number of distinct competencies.",
      category: "duty_keywords",
      rows: makeRows("duty_keywords", duties),
    },
    {
      title: "Languages",
      description: "State a proficiency level when the job requires one.",
      category: "languages",
      rows: makeRows("languages", requirements.languages),
    },
    {
      title: "Education",
      description: "Only include a level or field when it is actually relevant to the job.",
      category: "education",
      rows: makeRows("education", requirements.education),
    },
    {
      title: "Soft skills",
      description: "Prefer work examples where available; CV-listed soft skills are self-reported.",
      category: "skills",
      rows: makeRows("skills", collectJobSoftSkills(job), "soft"),
    },
  ];
};

export function JobRequirementReviewDialog({
  job,
  onSave,
  onClose,
}: {
  job: JobListing;
  onSave: (jobId: string, requirements: JobRequirements) => Promise<void>;
  onClose: () => void;
}) {
  const initialGroups = useMemo(() => groupsFor(job), [job]);
  const [groups, setGroups] = useState(initialGroups);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    setGroups(initialGroups);
    setError("");
  }, [initialGroups]);

  const editRow = (groupIndex: number, rowId: string, updates: Partial<RequirementRow>) =>
    setGroups((current) =>
      current.map((group, index) =>
        index === groupIndex
          ? {
              ...group,
              rows: group.rows.map((row) => (row.id === rowId ? { ...row, ...updates } : row)),
            }
          : group,
      ),
    );

  const addRow = (groupIndex: number) =>
    setGroups((current) =>
      current.map((group, index) =>
        index === groupIndex
          ? {
              ...group,
              rows: [
                ...group.rows,
                {
                  id: `${group.category}:new:${crypto.randomUUID()}`,
                  category: group.category,
                  value: "",
                  priority: "preferred",
                },
              ],
            }
          : group,
      ),
    );

  const removeRow = (groupIndex: number, rowId: string) =>
    setGroups((current) =>
      current.map((group, index) =>
        index === groupIndex
          ? { ...group, rows: group.rows.filter((row) => row.id !== rowId) }
          : group,
      ),
    );

  const save = async () => {
    const rows = groups.flatMap((group) => group.rows).filter((row) => row.value.trim());
    if (!rows.length) {
      setError("Keep at least one job-related requirement before approving.");
      return;
    }
    const categories: RequirementCategory[] = [
      "skills",
      "experience",
      "education",
      "languages",
      "duty_keywords",
    ];
    const requirements = Object.fromEntries(
      categories.map((category) => [
        category,
        rows.filter((row) => row.category === category).map((row) => row.value.trim()),
      ]),
    ) as Pick<
      JobRequirements,
      "skills" | "experience" | "education" | "languages" | "duty_keywords"
    >;
    const priorities: RequirementPriorityEntry[] = rows.map((row) => ({
      category: row.category,
      value: row.value.trim(),
      priority: row.priority,
    }));

    setSaving(true);
    setError("");
    try {
      await onSave(job.id, {
        ...requirements,
        education_fields: job.requirements.education_fields ?? [],
        priorities,
      });
      onClose();
    } catch (saveError) {
      setError(saveError instanceof Error ? saveError.message : "Could not save the job profile.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal title="Review job requirements" onClose={onClose} wide>
      <div className="job-requirement-review">
        <p>
          <b>{job.title}</b> · {job.company}
        </p>
        <p className="job-requirement-review-help">
          Remove duplicates, combine similar duties, edit the wording, and mark each item Essential
          or Preferred. Priority highlights gaps; it does not change the four layer weights or
          automatically reject a candidate.
        </p>
        {groups.map((group, groupIndex) => (
          <section className="job-requirement-edit-group" key={group.title}>
            <header>
              <div>
                <h3>{group.title}</h3>
                <p>{group.description}</p>
              </div>
              <Button
                variant="secondary"
                icon={<Plus size={15} />}
                onClick={() => addRow(groupIndex)}
              >
                Add
              </Button>
            </header>
            {group.rows.length === 0 ? (
              <p className="job-requirement-empty">No requirements in this layer yet.</p>
            ) : (
              <div className="job-requirement-edit-list">
                {group.rows.map((row) => (
                  <div className="job-requirement-edit-row" key={row.id}>
                    <Input
                      aria-label={`${group.title} requirement`}
                      value={row.value}
                      onChange={(event) =>
                        editRow(groupIndex, row.id, { value: event.target.value })
                      }
                    />
                    <Select
                      aria-label={`${row.value || group.title} priority`}
                      value={row.priority}
                      onChange={(event) =>
                        editRow(groupIndex, row.id, {
                          priority: event.target.value as RequirementPriority,
                        })
                      }
                    >
                      <option value="essential">Essential</option>
                      <option value="preferred">Preferred</option>
                    </Select>
                    <Button
                      variant="ghost"
                      icon={<Trash2 size={15} />}
                      aria-label={`Remove ${row.value || "requirement"}`}
                      onClick={() => removeRow(groupIndex, row.id)}
                    >
                      Remove
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </section>
        ))}
        {error && (
          <p className="error-text" role="alert">
            {error}
          </p>
        )}
        <div className="job-requirement-review-actions">
          <Button variant="secondary" disabled={saving} onClick={onClose}>
            Cancel
          </Button>
          <Button loading={saving} onClick={save}>
            Approve reviewed profile
          </Button>
        </div>
      </div>
    </Modal>
  );
}
