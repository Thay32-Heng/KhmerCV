const savedAtFormatter = new Intl.DateTimeFormat("en-GB", {
  day: "2-digit",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

const timeFormatter = new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

/** Absolute, unambiguous saved timestamp: "17 Nov 2026, 22:41". */
export function formatSavedAt(value?: string) {
  if (!value) return "not saved yet";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "unknown time";
  return savedAtFormatter.format(date);
}

export function formatSavedTime(value?: string) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return timeFormatter.format(date);
}

/** Short relative label for list rows; the absolute time stays available beside it. */
export function relativeDate(value: string) {
  const diff = Date.now() - new Date(value).getTime();
  if (Number.isNaN(diff) || diff < 0) return "Just now";
  const hours = Math.floor(diff / 3600000);
  if (hours < 1) return "Just now";
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return days === 1 ? "Yesterday" : `${days} days ago`;
}
