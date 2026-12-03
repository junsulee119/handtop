const HOUR = 3600;
const DAY = 24 * HOUR;
const LEASE_SECONDS = 10 * 60;
const IP_LIMIT = 5;
const ISSUE_LIMIT = 100;

const ipCount = `SELECT COUNT(*) FROM ip_limits WHERE ip_hash = ?5 AND created > ?2 - ${HOUR}`;
const issueCount = `SELECT COUNT(*) FROM issue_slots WHERE created > ?2 - ${DAY}`;
const hasLease = "report_id = ?1 AND posting_at IS NOT NULL AND issue_number IS NULL AND lease = ?2";

export const SQL = {
  pruneIps: "DELETE FROM ip_limits WHERE created <= ?1",
  pruneIssues: "DELETE FROM issue_slots WHERE created <= ?1",
  reserve: `INSERT INTO reports (report_id, created, lease, lease_until)
    SELECT ?1, ?2, ?3, ?4
    WHERE (${ipCount}) < ${IP_LIMIT} AND (${issueCount}) < ${ISSUE_LIMIT}
    ON CONFLICT (report_id) DO NOTHING`,
  chargeIp: `INSERT INTO ip_limits (report_id, ip_hash, created)
    SELECT report_id, ?3, ?2 FROM reports WHERE report_id = ?1 AND lease = ?4`,
  reclaim: `UPDATE reports SET lease = ?3, lease_until = ?4
    WHERE report_id = ?1 AND lease_until <= ?2 AND posting_at IS NULL AND issue_number IS NULL`,
  report: `SELECT issue_number, issue_url, lease, lease_until, posting_at
    FROM reports WHERE report_id = ?1`,
  ipReset: `SELECT created + ${HOUR} AS until FROM ip_limits
    WHERE ip_hash = ?1 AND created > ?2 - ${HOUR}
    ORDER BY created DESC LIMIT 1 OFFSET ${IP_LIMIT - 1}`,
  issueReset: `SELECT created + ${DAY} AS until FROM issue_slots WHERE created > ?1 - ${DAY}
    ORDER BY created DESC LIMIT 1 OFFSET ${ISSUE_LIMIT - 1}`,
  beginPost: `UPDATE reports SET posting_at = ?2, lease_until = ?2 + ${LEASE_SECONDS}
    WHERE report_id = ?1 AND posting_at IS NULL AND issue_number IS NULL
      AND lease = ?3 AND lease_until > ?2 AND (${issueCount}) < ${ISSUE_LIMIT}
    RETURNING posting_at`,
  holdSlot: `INSERT INTO issue_slots (report_id, created) SELECT report_id, posting_at FROM reports
    WHERE report_id = ?1 AND posting_at = ?2 AND issue_number IS NULL AND lease = ?3
    ON CONFLICT (report_id) DO NOTHING`,
  releaseSlot: `DELETE FROM issue_slots WHERE report_id = ?1
    AND EXISTS (SELECT 1 FROM reports WHERE ${hasLease})`,
  clearPost: `UPDATE reports SET posting_at = NULL WHERE ${hasLease}`,
  saveIssue: `UPDATE reports SET issue_number = ?3, issue_url = ?4, lease = NULL
    WHERE report_id = ?1 AND posting_at = ?2 AND issue_number IS NULL`,
};

export function secondsNow() {
  return Math.floor(Date.now() / 1000);
}

export async function ipDigest(ip, salt) {
  if (!salt) throw new Error("Missing IP salt");
  const encoder = new TextEncoder();
  const key = await crypto.subtle.importKey(
    "raw", encoder.encode(salt), { name: "HMAC", hash: "SHA-256" }, false, ["sign"],
  );
  const digest = await crypto.subtle.sign("HMAC", key, encoder.encode(ip));
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

export async function pruneRates(db) {
  const cutoff = secondsNow() - 2 * DAY;
  return db.batch([
    db.prepare(SQL.pruneIps).bind(cutoff),
    db.prepare(SQL.pruneIssues).bind(cutoff),
  ]);
}

export async function reserve(db, id, ipHash) {
  const now = secondsNow();
  const lease = crypto.randomUUID();
  const until = now + LEASE_SECONDS;
  // Charge the IP only on the initial insert, before allowing an old reservation to be reclaimed.
  const [, , , found] = await db.batch([
    db.prepare(SQL.reserve).bind(id, now, lease, until, ipHash),
    db.prepare(SQL.chargeIp).bind(id, now, ipHash, lease),
    db.prepare(SQL.reclaim).bind(id, now, lease, until),
    db.prepare(SQL.report).bind(id),
  ]);
  const row = found.results[0];
  if (row) return { row, owned: row.lease === lease };

  const [ip, global] = await db.batch([
    db.prepare(SQL.ipReset).bind(ipHash, now),
    db.prepare(SQL.issueReset).bind(now),
  ]);
  return { retryAt: Math.max(ip.results[0]?.until ?? 0, global.results[0]?.until ?? 0) };
}

export async function beginPost(db, id, lease) {
  const now = secondsNow();
  // Concurrent reservations can all pass the first daily check. Hold the slot with the
  // dispatch marker in one transaction so they cannot pass this second check together.
  const [posting, , daily] = await db.batch([
    db.prepare(SQL.beginPost).bind(id, now, lease),
    db.prepare(SQL.holdSlot).bind(id, now, lease),
    db.prepare(SQL.issueReset).bind(now),
  ]);
  return { postingAt: posting.results[0]?.posting_at, retryAt: daily.results[0]?.until };
}

export function rejectPost(db, id, lease) {
  return db.batch([
    db.prepare(SQL.releaseSlot).bind(id, lease),
    db.prepare(SQL.clearPost).bind(id, lease),
  ]);
}

export async function saveIssue(db, id, postingAt, issue) {
  const [update, found] = await db.batch([
    db.prepare(SQL.saveIssue).bind(id, postingAt, issue.number, issue.url),
    db.prepare(SQL.report).bind(id),
  ]);
  const row = found.results[0];
  if (!row?.issue_number) throw new Error("Issue confirmation was not stored");
  return { row, saved: update.meta.changes === 1 };
}
