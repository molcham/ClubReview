import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime
from zoneinfo import ZoneInfo

from club.config import DB, HOME, SPACE, ReviewError, digest


def now():
    return datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="microseconds")


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


@contextmanager
def transaction():
    if DB:
        import psycopg

        conn = psycopg.connect(DB, connect_timeout=10, prepare_threshold=None)
    else:
        conn = sqlite3.connect(HOME / "club.db", timeout=60)

    def query(sql, *args):
        return conn.execute(sql.replace("?", "%s") if DB else sql, args)

    try:
        if DB:
            query("CREATE SCHEMA IF NOT EXISTS club_private")
            query("SET LOCAL search_path TO club_private")
            query("SELECT pg_advisory_xact_lock(363601)")
        else:
            query("BEGIN IMMEDIATE")
        yield query
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init():
    with transaction() as q:
        q(
            "CREATE TABLE IF NOT EXISTS posts(space text,id text,revision text,body text,stage text,note text,ai text,PRIMARY KEY(space,id))"
        )
        q("CREATE TABLE IF NOT EXISTS files(hash text PRIMARY KEY,content bytea NOT NULL)")
        q(
            "CREATE TABLE IF NOT EXISTS events(space text,id text PRIMARY KEY,post text,stamp text,stage text,detail text)"
        )
        q(
            "CREATE TABLE IF NOT EXISTS crawl_runs(space text,id text PRIMARY KEY,"
            "started text,finished text,status text,trigger text,detail text)"
        )
        q("CREATE INDEX IF NOT EXISTS crawl_runs_space_started ON crawl_runs(space,started)")
        q(
            "CREATE TABLE IF NOT EXISTS crawl_alerts(space text,kind text,active integer,"
            "notified integer,incident text,PRIMARY KEY(space,kind))"
        )
        if DB:
            q("REVOKE ALL ON SCHEMA club_private FROM PUBLIC")


def remember(post, files):
    data = dict(post, assets=[dict(meta, hash=digest(raw)) for meta, raw in files])
    rev = digest(dump(data).encode())
    with transaction() as q:
        old = q(
            "SELECT revision,stage FROM posts WHERE space=? AND id=?", SPACE, data["id"]
        ).fetchone()
        if old and old[0] == rev:
            return False
        if old and old[1] == "pending":
            raise ReviewError("전송 대기 건을 먼저 확인하세요.")
        for meta, raw in files:
            q(
                "INSERT INTO files VALUES(?,?) ON CONFLICT(hash) DO NOTHING",
                digest(raw),
                raw,
            )
        note = "원문이 변경되었습니다. 이전 반영 내역도 확인하세요." if old else ""
        q(
            "INSERT INTO posts VALUES(?,?,?,?,?,?,?) ON CONFLICT(space,id) DO UPDATE SET revision=excluded.revision,body=excluded.body,stage=excluded.stage,note=excluded.note,ai=excluded.ai",
            SPACE,
            data["id"],
            rev,
            dump(data),
            "open",
            note,
            "{}",
        )
    return True


def posts():
    with transaction() as q:
        rows = q(
            "SELECT body,revision,stage,note,ai FROM posts WHERE space=?", SPACE
        ).fetchall()
    return sorted(
        [
            dict(json.loads(b), rev=r, stage=s, note=n, ai=json.loads(a))
            for b, r, s, n, a in rows
        ],
        key=lambda p: p["date"],
        reverse=True,
    )


def post_ids():
    with transaction() as q:
        return {pid for (pid,) in q("SELECT id FROM posts WHERE space=?", SPACE)}


def blob(asset):
    with transaction() as q:
        return bytes(q("SELECT content FROM files WHERE hash=?", asset["hash"]).fetchone()[0])


def event(q, pid, stage, detail):
    eid = uuid.uuid4().hex
    q(
        "INSERT INTO events VALUES(?,?,?,?,?,?)",
        SPACE,
        eid,
        pid,
        now(),
        stage,
        dump(detail),
    )
    return eid


def history():
    with transaction() as q:
        return [
            dict(id=i, post=p, date=d, stage=s, **json.loads(t))
            for i, p, d, s, t in q(
                "SELECT id,post,stamp,stage,detail FROM events WHERE space=? ORDER BY stamp DESC",
                SPACE,
            )
        ]


def ensure_current(q, p):
    row = q(
        "SELECT revision,stage FROM posts WHERE space=? AND id=?", SPACE, p["id"]
    ).fetchone()
    if not row or row != (p["rev"], p["stage"]) or row[1] in ("pending", "done"):
        raise ReviewError("이미 처리했거나 변경된 글입니다. 목록을 갱신하세요.")


def save_ai(p, ai):
    with transaction() as q:
        ensure_current(q, p)
        q("UPDATE posts SET ai=? WHERE space=? AND id=?", dump(ai), SPACE, p["id"])


def hold(p, note, actor):
    with transaction() as q:
        ensure_current(q, p)
        q(
            "UPDATE posts SET stage='hold',note=? WHERE space=? AND id=?",
            note,
            SPACE,
            p["id"],
        )
        event(q, p["id"], "hold", dict(actor=actor, note=note, title=p["title"]))


@contextmanager
def crawl_lock():
    """A session lock survives short write transactions, but not a dead worker."""
    if DB:
        import psycopg

        with psycopg.connect(
            DB, connect_timeout=10, autocommit=True, prepare_threshold=None
        ) as conn:
            key = int(digest(("crawl:" + SPACE).encode())[:15], 16)
            acquired = conn.execute("SELECT pg_try_advisory_lock(%s)", (key,)).fetchone()[0]
            try:
                yield acquired
            finally:
                if acquired:
                    conn.execute("SELECT pg_advisory_unlock(%s)", (key,))
    else:
        from filelock import FileLock, Timeout

        lock = FileLock(HOME / "crawl.lock")
        try:
            lock.acquire(timeout=0)
        except Timeout:
            yield False
        else:
            try:
                yield True
            finally:
                lock.release()


def start_crawl(trigger):
    rid = uuid.uuid4().hex
    with transaction() as q:
        # The caller owns crawl_lock, so any previous running row lost its worker.
        stale = q(
            "SELECT id,detail FROM crawl_runs WHERE space=? AND status='running'", SPACE
        ).fetchall()
        for old_id, detail in stale:
            data = dict(json.loads(detail), reason="interrupted")
            q(
                "UPDATE crawl_runs SET finished=?,status='failed',detail=? WHERE id=?",
                now(),
                dump(data),
                old_id,
            )
        q(
            "INSERT INTO crawl_runs VALUES(?,?,?,?,?,?,?)",
            SPACE,
            rid,
            now(),
            "",
            "running",
            trigger,
            dump({"boards": {}}),
        )
    return rid


def save_crawl(rid, status, detail, finished=False):
    with transaction() as q:
        q(
            "UPDATE crawl_runs SET status=?,detail=?,finished=? WHERE space=? AND id=?",
            status,
            dump(detail),
            now() if finished else "",
            SPACE,
            rid,
        )


def crawl_runs(limit=20):
    with transaction() as q:
        rows = q(
            "SELECT id,started,finished,status,trigger,detail FROM crawl_runs "
            "WHERE space=? ORDER BY started DESC,id DESC LIMIT ?",
            SPACE,
            limit,
        ).fetchall()
    return [
        dict(id=i, started=s, finished=f, status=r, trigger=t, **json.loads(d))
        for i, s, f, r, t, d in rows
    ]


def crawl_summary():
    with transaction() as q:
        rows = []
        for clause in ("", " AND status='success'"):
            row = q(
                "SELECT id,started,finished,status,trigger,detail FROM crawl_runs "
                "WHERE space=?" + clause + " ORDER BY started DESC,id DESC LIMIT 1",
                SPACE,
            ).fetchone()
            rows.append(
                dict(
                    id=row[0],
                    started=row[1],
                    finished=row[2],
                    status=row[3],
                    trigger=row[4],
                    **json.loads(row[5]),
                )
                if row
                else None
            )
    return dict(last_attempt=rows[0], last_success=rows[1])
