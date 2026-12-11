"""Deterministic SQLite business sandbox. No external delivery."""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

NOW = "2026-11-01T12:00:00+00:00"
STATUSES = ("pending", "processing", "completed", "cancelled")
REGIONS = ("east", "west", "north")
CHANNELS = ("ops-demo", "finance-demo")
TRANSITIONS = {"pending": {"processing", "cancelled"}, "processing": {"completed", "cancelled"}}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def parse_time(value):
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        raise ValueError("timezone required")
    return result.astimezone(timezone.utc)


class Store:
    def __init__(self, path: str | Path = ":memory:"):
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS orders(
          id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, created_at TEXT NOT NULL,
          amount_cents INTEGER NOT NULL CHECK(amount_cents>=0), currency TEXT NOT NULL,
          status TEXT NOT NULL, region TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS order_events(
          event_id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id),
          prior_status TEXT NOT NULL, next_status TEXT NOT NULL, actor TEXT NOT NULL, at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS outbox(
          message_id INTEGER PRIMARY KEY, channel TEXT NOT NULL, payload TEXT NOT NULL,
          idempotency_key TEXT UNIQUE NOT NULL, state TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS schedules(
          id TEXT PRIMARY KEY, cadence TEXT NOT NULL, timezone TEXT NOT NULL,
          task_spec TEXT NOT NULL, next_run_at TEXT NOT NULL, enabled INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS schedule_runs(
          schedule_id TEXT REFERENCES schedules(id), scheduled_at TEXT,
          outcome TEXT NOT NULL, PRIMARY KEY(schedule_id, scheduled_at));
        CREATE TABLE IF NOT EXISTS mutations(
          idempotency_key TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, result TEXT NOT NULL);
        """)

    def close(self):
        self.db.close()

    def seed(self):
        """Idempotent initial seed; never reset an existing database."""
        with self.db:
            if self.db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]:
                return
            base = date(2026, 10, 1)
            rows = []
            for i in range(120):
                day = base + timedelta(days=i // 4)
                rows.append((f"O-{101+i}", f"C-{i%17+1:03}", day.isoformat()+"T09:00:00+00:00",
                             1200+(i*137)%19000, "USD", STATUSES[i%4], REGIONS[i%3], 1))
            self.db.executemany("INSERT INTO orders VALUES (?,?,?,?,?,?,?,?)", rows)
            self.db.execute("INSERT INTO schedules VALUES(?,?,?,?,?,1)", ("daily-ops","09:00","UTC",canonical({"channel":"ops-demo","filters":{}}),"2026-11-02T09:00:00+00:00"))

    def _where(self, filters):
        clauses, args = [], []
        for name, op in (("start", ">="), ("end", "<")):
            if name in filters:
                v = date.fromisoformat(filters[name]).isoformat()
                clauses.append(f"created_at {op} ?")
                args.append(v+"T00:00:00+00:00")
        if "start" in filters and "end" in filters and filters["start"] >= filters["end"]:
            raise ValueError("start must precede end (exclusive)")
        if "ids" in filters:
            ids=filters["ids"]
            if not ids:
                raise ValueError("ids must not be empty")
            clauses.append("id IN ("+",".join("?" for _ in ids)+")")
            args.extend(ids)
        for key in ("status", "region"):
            if key in filters:
                clauses.append(f"{key} = ?")
                args.append(filters[key])
        return (" WHERE "+" AND ".join(clauses) if clauses else ""), args

    def query(self, filters, cursor="", limit=20):
        where, args = self._where(filters)
        where += (" AND " if where else " WHERE ")+"id > ?"
        rows = [dict(row) for row in self.db.execute(
            "SELECT * FROM orders"+where+" ORDER BY id LIMIT ?", [*args,cursor,limit+1])]
        return {"rows": rows[:limit], "next_cursor": rows[limit-1]["id"] if len(rows)>limit else None}

    def aggregate(self, filters, group_by="none"):
        where, args = self._where(filters)
        group = "" if group_by=="none" else ", "+{"status":"status","region":"region"}[group_by]
        sql = "SELECT currency"+group+", COUNT(*) AS count, SUM(amount_cents) AS total_cents FROM orders"+where
        return [dict(row) for row in self.db.execute(sql+" GROUP BY currency"+group+" ORDER BY currency"+group,args)]

    def find(self, filters, limit=50):
        page = self.query(filters, limit=limit)
        return {"objects":[{"id":r["id"],"version":r["version"],"status":r["status"]} for r in page["rows"]],
                "truncated":page["next_cursor"] is not None}

    def _previous(self, key, fingerprint):
        row = self.db.execute("SELECT * FROM mutations WHERE idempotency_key=?", (key,)).fetchone()
        if row is None:
            return None
        if row["fingerprint"] != fingerprint:
            raise ValueError("idempotency key reused with different operation")
        return json.loads(row["result"])

    def update(self, objects, target_status, idempotency_key, actor, now=NOW):
        fp = canonical(["update", actor, objects, target_status])
        with self.db:
            prior = self._previous(idempotency_key, fp)
            if prior is not None:
                return prior
            if len({o["id"] for o in objects}) != len(objects):
                raise ValueError("duplicate order")
            for item in objects:
                row = self.db.execute("SELECT * FROM orders WHERE id=?", (item["id"],)).fetchone()
                if row is None or row["version"] != item["version"]:
                    raise ValueError("missing order or version conflict")
                if target_status not in TRANSITIONS.get(row["status"], set()):
                    raise ValueError("illegal status transition")
                cur = self.db.execute("UPDATE orders SET status=?,version=version+1 WHERE id=? AND version=?",
                                      (target_status,item["id"],item["version"]))
                if cur.rowcount != 1:
                    raise ValueError("concurrent update")
                self.db.execute("INSERT INTO order_events(order_id,prior_status,next_status,actor,at) VALUES(?,?,?,?,?)",
                                (item["id"],row["status"],target_status,actor,now))
            result = {"updated":[{"id":o["id"],"version":o["version"]+1,"status":target_status} for o in objects]}
            self.db.execute("INSERT INTO mutations VALUES(?,?,?)",(idempotency_key,fp,canonical(result)))
        return result

    def _enqueue(self, channel, payload, key, now):
        if channel not in CHANNELS:
            raise ValueError("only sandbox channels are allowed")
        prior = self.db.execute("SELECT * FROM outbox WHERE idempotency_key=?", (key,)).fetchone()
        if prior:
            if prior["channel"] != channel or prior["payload"] != payload:
                raise ValueError("idempotency key conflict")
            return {"message_id":prior["message_id"],"state":prior["state"],"channel":channel}
        cur = self.db.execute("INSERT INTO outbox(channel,payload,idempotency_key,state,created_at) VALUES(?,?,?,?,?)",
                              (channel,payload,key,"queued",now))
        return {"message_id":cur.lastrowid,"state":"queued","channel":channel}

    def enqueue(self, channel, payload, idempotency_key, now=NOW):
        with self.db:
            return self._enqueue(channel,payload,idempotency_key,now)

    @staticmethod
    def next_daily(cadence, zone, now):
        hh, mm = map(int,cadence.split(":"))
        if not 0<=hh<24 or not 0<=mm<60:
            raise ValueError("invalid daily HH:MM")
        tz = ZoneInfo(zone)
        local = parse_time(now).astimezone(tz)
        # Only UTC and fixed supported zones; skip nonexistent DST wall times.
        for offset in range(3):
            day = local.date()+timedelta(days=offset)
            candidate = datetime(day.year,day.month,day.day,hh,mm,tzinfo=tz,fold=0)
            utc = candidate.astimezone(timezone.utc)
            back = utc.astimezone(tz)
            if (back.date(),back.hour,back.minute)!=(day,hh,mm):
                continue
            if utc > parse_time(now):
                return utc.isoformat()
        raise ValueError("no next occurrence")

    def upsert_schedule(self, schedule_id, cadence, timezone_name, task_spec, idempotency_key, actor, now=NOW):
        fp = canonical(["schedule",actor,schedule_id,cadence,timezone_name,task_spec])
        self._where(task_spec["filters"])
        if task_spec["channel"] not in CHANNELS:
            raise ValueError("invalid sandbox channel")
        next_run = self.next_daily(cadence,timezone_name,now)
        with self.db:
            prior = self._previous(idempotency_key,fp)
            if prior is not None:
                return prior
            self.db.execute("""INSERT INTO schedules VALUES(?,?,?,?,?,1)
              ON CONFLICT(id) DO UPDATE SET cadence=excluded.cadence,timezone=excluded.timezone,
              task_spec=excluded.task_spec,next_run_at=excluded.next_run_at,enabled=1""",
                            (schedule_id,cadence,timezone_name,canonical(task_spec),next_run))
            result = {"schedule_id":schedule_id,"next_run_at":next_run,"enabled":True}
            self.db.execute("INSERT INTO mutations VALUES(?,?,?)",(idempotency_key,fp,canonical(result)))
        return result

    def tick(self, now):
        """Trusted local scheduler: execute authorized notification task, at most once per due schedule per tick.
        Missed occurrences are coalesced; next occurrence is computed from the supplied clock.
        """
        now = parse_time(now).isoformat()
        results = []
        with self.db:
            due = list(self.db.execute("SELECT * FROM schedules WHERE enabled=1 AND next_run_at<=? ORDER BY id",(now,)))
            for row in due:
                spec = json.loads(row["task_spec"])
                key = f"schedule:{row['id']}:{row['next_run_at']}"
                payload = canonical({"summary":self.aggregate(spec["filters"]),"scheduled_at":row["next_run_at"]})
                result = self._enqueue(spec["channel"],payload,key,now)
                self.db.execute("INSERT INTO schedule_runs VALUES(?,?,?)",(row["id"],row["next_run_at"],canonical(result)))
                nxt = self.next_daily(row["cadence"],row["timezone"],now)
                self.db.execute("UPDATE schedules SET next_run_at=? WHERE id=?",(nxt,row["id"]))
                results.append({"schedule_id":row["id"],"skill":"notification",**result})
        return results

    def compare(self, first, second):
        def metrics(filters):
            rows = self.aggregate(filters,"status")
            count = sum(r["count"] for r in rows)
            amount = sum(r["total_cents"] for r in rows)
            cancelled = sum(r["count"] for r in rows if r["status"]=="cancelled")
            return {"count":count,"total_cents":amount,"cancelled":cancelled,
                    "cancellation_rate":cancelled/count if count else None,"currency":"USD"}
        a,b = metrics(first),metrics(second)
        return {"first":a,"second":b,"delta_total_cents":b["total_cents"]-a["total_cents"],
                "amount_change_rate":(b["total_cents"]-a["total_cents"])/a["total_cents"] if a["total_cents"] else None}
