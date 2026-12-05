import { SQL } from "../src/store.mjs";

const HOUR = 3600;
const DAY = 24 * HOUR;

// Model D1's serial, all-or-nothing batches. Tests can seed state left by an interrupted Worker.
export class FakeD1 {
  reports = new Map();
  ips = new Map();
  slots = new Map();
  failOnce;
  keepBindings = [];

  prepare(sql) {
    return { bind: (...params) => ({ sql, params }) };
  }

  async batch(statements) {
    const backup = structuredClone([this.reports, this.ips, this.slots]);
    try {
      return statements.map(({ sql, params }) => {
        if (this.failOnce === sql) {
          this.failOnce = undefined;
          throw new Error("Simulated D1 failure");
        }
        this.keepBindings.push(...params);
        return this.run(sql, params);
      });
    } catch (error) {
      [this.reports, this.ips, this.slots] = backup;
      throw error;
    }
  }

  recentIps(ip, now) {
    return [...this.ips.values()].filter((row) => row.ip_hash === ip && row.created > now - HOUR)
      .map((row) => row.created).sort((a, b) => b - a);
  }

  recentIssues(now) {
    return [...this.slots.values()].filter((created) => created > now - DAY).sort((a, b) => b - a);
  }

  run(sql, [first, second, third, fourth, fifth]) {
    const result = (rows = [], changes = 0) => ({ results: structuredClone(rows), meta: { changes } });
    const id = first;
    const row = this.reports.get(id);
    switch (sql) {
      case SQL.pruneIps:
        for (const [key, record] of this.ips) if (record.created <= first) this.ips.delete(key);
        break;
      case SQL.pruneIssues:
        for (const [key, created] of this.slots) if (created <= first) this.slots.delete(key);
        break;
      case SQL.reserve:
        if (!row && this.recentIps(fifth, second).length < 5 && this.recentIssues(second).length < 100) {
          this.reports.set(id, {
            report_id: id, created: second, lease: third, lease_until: fourth, posting_at: null,
            issue_number: null, issue_url: null,
          });
        }
        break;
      case SQL.chargeIp:
        if (row?.lease === fourth) {
          if (this.ips.has(id)) throw new Error("Duplicate IP charge");
          this.ips.set(id, { ip_hash: third, created: second });
        }
        break;
      case SQL.reclaim:
        if (row?.issue_number === null && row.posting_at === null && row.lease_until <= second) {
          Object.assign(row, { lease: third, lease_until: fourth });
        }
        break;
      case SQL.report:
        return result(row ? [row] : []);
      case SQL.ipReset: {
        const date = this.recentIps(first, second)[4];
        return result(date === undefined ? [] : [{ until: date + HOUR }]);
      }
      case SQL.issueReset: {
        const date = this.recentIssues(first)[99];
        return result(date === undefined ? [] : [{ until: date + DAY }]);
      }
      case SQL.beginPost:
        if (row?.issue_number === null && row.posting_at === null && row.lease === third
            && row.lease_until > second && this.recentIssues(second).length < 100) {
          row.posting_at = second;
          row.lease_until = second + 600;
          return result([{ posting_at: second }], 1);
        }
        break;
      case SQL.holdSlot:
        if (row?.issue_number === null && row.posting_at === second && row.lease === third && !this.slots.has(id)) {
          this.slots.set(id, second);
        }
        break;
      case SQL.releaseSlot:
        if (row?.issue_number === null && row.posting_at !== null && row.lease === second) this.slots.delete(id);
        break;
      case SQL.clearPost:
        if (row?.issue_number === null && row.posting_at !== null && row.lease === second) row.posting_at = null;
        break;
      case SQL.saveIssue:
        if (row?.issue_number === null && row.posting_at === second) {
          Object.assign(row, { issue_number: third, issue_url: fourth, lease: null });
          return result([], 1);
        }
        break;
      default:
        throw new Error("Unimplemented D1 statement");
    }
    return result();
  }
}
