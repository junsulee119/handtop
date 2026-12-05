import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { test } from "node:test";

import { render, validate } from "../src/report.mjs";

const MODELS = "rg35xx-h,rg35xx-sp,rg40xx-v,rgcubexx";
const bundled = new URL("./vectors/", import.meta.url);
const shared = new URL("../../src/report/tests/vectors/", import.meta.url);
const fixture = JSON.parse(readFileSync(new URL("normal-problem.json", bundled), "utf8"));

function checkVectors(directory) {
  const names = readdirSync(directory).filter((name) => name.endsWith(".json")).sort();
  assert.ok(names.length, "No report vectors");
  for (const file of names) {
    const base = file.slice(0, -5);
    const read = (name) => readFileSync(new URL(base + name, directory), "utf8")
      .replace(/\r\n/g, "\n").replace(/\n$/, "");
    const report = JSON.parse(read(".json"));
    assert.ok(validate(report), file);
    const issue = render(report, MODELS);
    assert.equal(issue.title, read(".title.txt"), file + " title");
    assert.equal(issue.body, read(".body.md"), file + " body");
    assert.deepEqual(issue.labels, read(".labels.txt").split("\n"), file + " labels");
  }
}

test("the bundled vectors fix the exact issue output", () => checkVectors(bundled));
test("the shared vectors match the relay output", { skip: !existsSync(shared) }, () => checkVectors(shared));

test("validates format, UUID v4, UTC timestamp, kind, area and object shape", () => {
  for (const change of [
    { format: 2 }, { report_id: "uuid" }, { report_id: fixture.report_id.replace("-45eb", "-15eb") },
    { created: "2026-02-31T10:00:00Z" }, { created: "2026-12-03T10:00:00-09:00" },
    { created: 123 }, { kind: "feature" }, { area: null }, { area: "network" },
    { labels: ["arbitrary"] }, { device: {} }, { device: { ...fixture.device, model: "Model_1" } },
    { events: [{ source: "other", line: "event" }] }, { events: [{ source: "journal", line: 1 }] },
    { failed_units: ["a", null] }, { failed_units: "example.service" },
  ]) {
    assert.equal(validate({ ...fixture, ...change }), false, JSON.stringify(change));
  }
  assert.ok(validate({ ...fixture, created: "2024-02-29T10:00:00.25+00:00" }));
  assert.ok(validate({ ...fixture, report_id: fixture.report_id.toUpperCase() }));
  assert.equal(validate(null), false);
  assert.equal(validate([]), false);
});

test("limits count Unicode characters and only allow newlines in text", () => {
  const largest = {
    ...fixture, title: "🧪".repeat(120), text: "🧪".repeat(3999) + "\n",
    events: Array.from({ length: 200 }, () => ({ source: "journal", line: "🧪".repeat(300) })),
  };
  assert.ok(validate(largest));
  for (const change of [
    { title: "" }, { title: largest.title + "a" }, { title: "a\nb" }, { title: "\ud800" },
    { text: largest.text + "a" }, { text: "some\ttext" }, { text: "\u0085" }, { text: "a\rb" },
    { events: [...largest.events, largest.events[0]] },
    { events: [{ source: "journal", line: largest.events[0].line + "a" }] },
    { events: [{ source: "journal", line: "a\nb" }] }, { failed_units: ["with\0null"] },
    { device: { ...fixture.device, ram: "\udfff" } },
  ]) {
    assert.equal(validate({ ...fixture, ...change }), false);
  }
});

test("suggestions have no diagnostics, and unknown devices go to triage", () => {
  const { events, failed_units: failedUnits, ...contents } = fixture;
  const idea = { ...contents, kind: "suggestion", device: { ...fixture.device, model: "not-configured" } };
  assert.ok(validate(idea));
  assert.ok(validate({ ...idea, events: [], failed_units: [] }));
  assert.equal(validate({ ...idea, events }), false);
  assert.equal(validate({ ...idea, failed_units: failedUnits }), false);
  assert.deepEqual(render(idea, MODELS).labels, ["enhancement", "area:wifi", "needs-triage"]);
  assert.deepEqual(render({ ...fixture, area: "other" }, MODELS).labels,
    ["bug", "area:other", "device:rg35xx-h", "needs-triage"]);
  assert.ok(render({ ...fixture, failed_units: [], events: [] }, MODELS).body.includes(
    "### Failed units\n\nnone\n\n<details><summary>Recent events (0 lines)</summary>",
  ));
});

test("format 2: optional category and events with boot, time, level and group", () => {
  const shared = new URL("../../src/report/tests/vectors/v2-problem.json", import.meta.url);
  const report = JSON.parse(readFileSync(shared, "utf8"));
  assert.ok(validate(report));
  assert.ok(validate({ ...report, area: null }));
  const event = report.events[0];
  for (const change of [
    { boot: 1 }, { boot: "0" }, { level: "debug" }, { level: "toString" }, { time: "25:61:00" },
    { time: "1:00:00" }, { group: "has space" }, { group: "" },
  ]) {
    assert.equal(validate({ ...report, events: [{ ...event, ...change }] }), false, JSON.stringify(change));
  }
  const { group, ...withoutGroup } = event;
  assert.ok(group);
  assert.equal(validate({ ...report, events: [withoutGroup] }), false);
  assert.equal(validate({ ...report, format: 1, area: null }), false);
  assert.equal(validate({ ...report, format: 3 }), false);
});
