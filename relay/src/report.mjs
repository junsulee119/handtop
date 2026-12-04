const AREA_NAMES = {
  display: "Display", controls: "Controls", sound: "Sound", wifi: "Wi-Fi", bluetooth: "Bluetooth",
  video: "Video", sleep: "Sleep", update: "Update", apps: "Apps", other: "Other",
};
const AREAS = new Set(Object.keys(AREA_NAMES));
const LEVEL_MARKS = { error: "E", warning: "W", info: " " };
const TIME = /^[0-2][0-9]:[0-5][0-9]:[0-5][0-9]$/;
const GROUP = /^[A-Za-z0-9@._:()/+-]{1,64}$/;
const SOURCES = new Set(["journal", "kernel", "handtop", "session"]);
const MODEL = /^[a-z0-9-]{1,32}$/;
const UUID4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const UTC_DATE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00)$/;
const UNSAFE_STRING = /[\p{Cc}\p{Cs}]/u;
const UNSAFE_TEXT = /[\u0000-\u0009\u000b-\u001f\u007f-\u009f\p{Cs}]/u;
const DEVICE_FIELDS = [
  ["Model", "model"], ["RAM", "ram"], ["Panel", "variant"],
  ["Platform", "platform"], ["Handtop", "handtop"], ["Image", "image"],
];
const REPORT_KEYS = new Set([
  "format", "report_id", "created", "kind", "area", "title", "text", "device", "failed_units", "events",
]);
const DEVICE_KEYS = new Set(DEVICE_FIELDS.map(([, key]) => key));
const EVENT_KEYS = new Set(["source", "line"]);
const EVENT_KEYS_2 = new Set(["source", "line", "boot", "time", "level", "group"]);

export const MAX_BODY_BYTES = 32 * 1024;

function hasOnlyKeys(value, keys) {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    && Object.keys(value).every((key) => keys.has(key));
}

function validString(value, max = Infinity, invalid = UNSAFE_STRING) {
  return typeof value === "string" && !invalid.test(value)
    && (value.length <= max || [...value].length <= max);
}

function validDate(value) {
  if (!validString(value) || !UTC_DATE.test(value)) return false;
  const date = new Date(value);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 19) === value.slice(0, 19);
}

export function validate(report) {
  // Format 2: the area is an optional tag, and events carry their boot, time, level and group.
  const version2 = report?.format === 2;
  if (!hasOnlyKeys(report, REPORT_KEYS) || (report.format !== 1 && !version2)
      || !validString(report.report_id) || !UUID4.test(report.report_id)
      || !validDate(report.created) || !["problem", "suggestion"].includes(report.kind)
      || !(AREAS.has(report.area) || (version2 && report.area === null))
      || !validString(report.title, 120) || !report.title
      || (report.text !== undefined && !validString(report.text, 4000, UNSAFE_TEXT))) {
    return false;
  }

  const { device, events, failed_units: failedUnits } = report;
  if (!hasOnlyKeys(device, DEVICE_KEYS)
      || !DEVICE_FIELDS.every(([, key]) => device[key] === null || validString(device[key]))
      || (device.model !== null && !MODEL.test(device.model))) {
    return false;
  }

  if (report.kind === "suggestion") {
    return [events, failedUnits].every((field) => field === undefined
      || (Array.isArray(field) && field.length === 0));
  }
  return Array.isArray(failedUnits) && failedUnits.every((unit) => validString(unit))
    && Array.isArray(events) && events.length <= 200
    && events.every((event) => hasOnlyKeys(event, version2 ? EVENT_KEYS_2 : EVENT_KEYS)
      && SOURCES.has(event.source) && validString(event.line, 300)
      && (!version2 || ((event.boot === 0 || event.boot === -1)
        && Object.hasOwn(LEVEL_MARKS, event.level)
        && (event.time === null || (typeof event.time === "string" && TIME.test(event.time)))
        && (event.group === null || (typeof event.group === "string" && GROUP.test(event.group))))));
}

export async function readReport(request) {
  const declaredSize = request.headers.get("Content-Length");
  if (declaredSize && /^\d+$/.test(declaredSize) && Number(declaredSize) > MAX_BODY_BYTES) {
    return { status: 413, error: "Report exceeds 32 KB." };
  }
  const contentType = request.headers.get("Content-Type")?.split(";", 1)[0].trim().toLowerCase();
  if (contentType !== "application/json" || !request.body) {
    return { status: 400, error: "Expected an application/json report." };
  }

  const bytes = new Uint8Array(MAX_BODY_BYTES);
  const reader = request.body.getReader();
  let size = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      if (size + value.byteLength > MAX_BODY_BYTES) {
        void reader.cancel().catch(() => {});
        return { status: 413, error: "Report exceeds 32 KB." };
      }
      bytes.set(value, size);
      size += value.byteLength;
    }
    const report = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes.subarray(0, size)));
    if (validate(report)) return { report };
  } catch {
    // Decoder and parser messages can contain the submitted text.
  } finally {
    reader.releaseLock();
  }
  return { status: 400, error: "Invalid report format." };
}

function escapeText(value) {
  return value.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")
    .replace(/@(?=[\p{L}\p{Nd}_-])/gu, "@\u200b");
}

// A unit name as an inline code span, its fence longer than any backtick run inside it.
function unitItem(unit) {
  let length = 1;
  for (const run of unit.matchAll(/\x60+/g)) length = Math.max(length, run[0].length + 1);
  const fence = "\x60".repeat(length);
  const padded = /^[\x60 ]|[\x60 ]$/.test(unit) ? " " + unit + " " : unit;
  return "- " + fence + padded + fence;
}

export function reportFooter(id) {
  return "<sub>Sent from the Handtop reporter · report " + id + "</sub>";
}

// Format 2 events as plain text: a heading per boot, then "time mark group: line"; a line from the same
// group as the one above is indented under it instead of repeating the group (render.py event_text).
export function eventText(events) {
  const lines = [];
  let boot = null;
  let group = null;
  for (const event of events) {
    if (event.boot !== boot) {
      boot = event.boot;
      group = null;
      lines.push(boot === -1 ? "--- previous boot ---" : "--- this boot ---");
    }
    const name = event.group ?? event.source;
    const head = name === group ? " ".repeat(name.length + 1) : name + ":";
    group = name;
    lines.push((event.time ?? "--:--:--") + " " + LEVEL_MARKS[event.level] + " " + head + " " + event.line);
  }
  return lines.join("\n");
}

function eventsBlock(text, summary) {
  let fenceLength = 3;
  for (const backticks of text.matchAll(/\x60+/g)) {
    fenceLength = Math.max(fenceLength, backticks[0].length + 1);
  }
  const fence = "\x60".repeat(fenceLength);
  return "<details><summary>" + summary + "</summary>\n\n"
    + fence + "text\n" + (text ? text + "\n" : "") + fence + "\n\n</details>";
}

export function render(report, modelList) {
  const models = new Set(modelList.split(",").map((model) => model.trim()).filter((model) => MODEL.test(model)));
  const { area, device, events, failed_units: failedUnits } = report;
  const problem = report.kind === "problem";
  const version2 = report.format === 2;
  const knownModel = models.has(device.model);
  const labels = [problem ? "bug" : "enhancement"];
  if (area) labels.push("area:" + area);
  if (knownModel) labels.push("device:" + device.model);
  if (!area || area === "other" || !knownModel) labels.push("needs-triage");

  const table = ["| Field | Value |", "| --- | --- |"];
  for (const [label, key] of DEVICE_FIELDS) {
    table.push("| " + label + " | " + escapeText(device[key] ?? "unknown").replaceAll("|", "\\|") + " |");
  }
  table.push(version2 ? "| Category | " + (area ? AREA_NAMES[area] : "none") + " |" : "| Area | " + area + " |");
  const sections = [escapeText(report.text || "") || "_No description._", table.join("\n")];

  if (problem && version2) {
    if (failedUnits.length) sections.push("### Failed services\n\n" + failedUnits.map(unitItem).join("\n"));
    sections.push(eventsBlock(eventText(events), "Recent events (" + events.length + " lines, times in UTC)"));
  } else if (problem) {
    const units = failedUnits.length ? failedUnits.map(unitItem).join("\n") : "none";
    sections.push("### Failed units\n\n" + units);
    const lines = events.map(({ source, line }) => source + ": " + line).join("\n");
    sections.push(eventsBlock(lines, "Recent events (" + events.length + " lines)"));
  }
  sections.push(reportFooter(report.report_id));
  // GitHub shows titles as plain text: entities or zero-width spaces would appear literally.
  return { title: report.title, body: sections.join("\n\n"), labels };
}
