import re
import shutil
from urllib.parse import quote

from club.config import (
    COHORT,
    HOME,
    IDS,
    NAMES,
    ROOT,
    SINK,
    TABS,
    TEAM,
    ReviewError,
    book,
    roster,
)


class Local:
    def path(self, key):
        path = HOME / (key + ".xlsx")
        if not path.exists():
            shutil.copyfile(ROOT / "templates" / path.name, path)
        return path

    def read(self, key, tab):
        import openpyxl

        return list(openpyxl.load_workbook(self.path(key))[tab].values)

    def write(self, key, tab, values):
        import openpyxl

        path = self.path(key)
        w = openpyxl.load_workbook(path)
        for cell, v in values.items():
            w[tab][cell] = v
        w.calculation = openpyxl.workbook.properties.CalcProperties(
            fullCalcOnLoad=True, calcMode="auto"
        )
        tmp = path.with_suffix(".tmp")
        w.save(tmp)
        tmp.replace(path)


class Google:
    def __init__(self):
        from google.auth.transport.requests import AuthorizedSession

        from club.integrations.google_auth import credentials

        if not all(re.fullmatch(r"[\w-]{20,}", i) for i in IDS.values()):
            raise ReviewError("Google 문서 ID 세 개를 확인하세요.")
        self.http = AuthorizedSession(credentials())

    def url(self, key):
        return "https://sheets.googleapis.com/v4/spreadsheets/" + IDS[key] + "/values"

    def read(self, key, tab):
        area = quote("'" + tab + "'!A1:P200", safe="")
        r = self.http.get(
            self.url(key) + "/" + area,
            params={"valueRenderOption": "FORMULA"},
            timeout=20,
        )
        r.raise_for_status()
        return r.json().get("values", [])

    def write(self, key, tab, values):
        rows = [{"range": f"'{tab}'!{c}", "values": [[v]]} for c, v in values.items()]
        self.http.post(
            self.url(key) + ":batchUpdate",
            json={"valueInputOption": "RAW", "data": rows},
            timeout=20,
        ).raise_for_status()


def client():
    return Google() if SINK == "google" else Local()


def at(row, i):
    return row[i] if i < len(row) else None


def check_members(s):
    rows = s.read("members", "전체 인원")
    if not rows or any(
        at(rows[0], column) != title
        for column, title in ((1, "기수"), (4, "이름"), (10, "휴동"))
    ):
        raise ReviewError(
            "활동 인원 시트의 헤더와 데이터 열을 확인하세요. "
            "현재 연결은 B1=기수, E1=이름, K1=휴동을 사용합니다. "
            "헤더만 바꾸기 전에 아래 데이터도 해당 의미인지 확인하세요."
        )
    names = [at(r, 4) for r in rows[1:] if at(r, 1) == COHORT and not at(r, 10)]
    if sorted(map(str, names)) != sorted(NAMES):
        raise ReviewError("활동 명단의 기수·이름·휴동 여부를 확인하세요.")


def grid(s, kind):
    rows = s.read(book(kind), TABS[kind])
    h = int(kind == "task")
    if len(rows) <= h or any(at(rows[h], i + 1) != f"{i}주차" for i in range(1, 8)):
        raise ReviewError("주차 헤더가 데모 양식과 다릅니다.")
    result = {}
    for index, row in enumerate(rows[h + 1 :], h + 2):
        name = at(row, 1)
        if name not in roster(kind):
            continue
        expected = TEAM[name] if kind == "mentor" else COHORT
        if name in result or at(row, 0) != expected:
            raise ReviewError("중복 이름 또는 기수·조 불일치")
        result[name] = [(f"{chr(67 + i)}{index}", at(row, i + 2)) for i in range(7)]
    if set(result) != set(roster(kind)):
        raise ReviewError("시트에서 대상 회원을 찾지 못했습니다.")
    return result


def plan(s, kind, week, marks):
    table = grid(s, kind)
    return {
        n: dict(cell=table[n][week - 1][0], before=table[n][week - 1][1], value=v)
        for n, v in marks.items()
    }


def check_conflicts(rows):
    for n, r in rows.items():
        if r["before"] not in (None, "", r["value"], str(r["value"])):
            raise ReviewError(
                f"{n} {r['cell']}에 다른 값 또는 수식이 있습니다. 시트를 확인하세요."
            )


def sync(s, d):
    check_members(s)
    kind, w, marks = d["kind"], d["week"], d["marks"]
    current = plan(s, kind, w, marks)
    check_conflicts(current)
    if any(r["cell"] != d["rows"][n]["cell"] for n, r in current.items()):
        raise ReviewError("행 위치가 바뀌었습니다. 전송을 중지했습니다.")
    updates = {r["cell"]: r["value"] for r in current.values() if r["before"] in (None, "")}
    if updates:
        s.write(book(kind), TABS[kind], updates)
    actual = plan(s, kind, w, marks)
    if any(
        str(r["before"]) != str(r["value"]) or r["cell"] != current[n]["cell"]
        for n, r in actual.items()
    ):
        raise ReviewError("시트 재확인 실패. 전송 대기에서 재시도하세요.")


def main():
    try:
        target = client()
        check_members(target)
        for activity, tab in TABS.items():
            print(tab, len(grid(target, activity)), "명 · 7주 확인")
        print("명단과 양식 읽기 완료. 쓰기 권한은 첫 승인 때 확인됩니다.")
    except ReviewError as error:
        raise SystemExit(str(error)) from None
    except Exception as error:
        raise SystemExit(
            f"확인 실패 ({type(error).__name__}). 문서 ID, 키 파일, 공유 권한과 탭 이름을 확인하세요."
        ) from None


if __name__ == "__main__":
    main()
