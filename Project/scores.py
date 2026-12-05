import json
import os
import sys
from datetime import datetime
from pathlib import Path
import tempfile


SCORE_PATH = Path(__file__).resolve().with_name("scores.json")


def load_scores(path=SCORE_PATH):
    # 파일이 깨졌으면 여기서 멈춤. 기존 기록을 덮어쓰면 안 됨
    try:
        rows = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    if not isinstance(rows, list):
        raise ValueError("점수 기록 형식이 올바르지 않습니다.")
    for row in rows:
        if (not isinstance(row, dict) or type(row.get("score")) is not int
                or row["score"] < 0 or not isinstance(row.get("date"), str)):
            raise ValueError("점수 기록 항목이 올바르지 않습니다.")
        datetime.fromisoformat(row["date"])
    return sorted(rows, key=lambda row: -row["score"])[:10]


def save_score(score, path=SCORE_PATH):
    # 동점은 먼저 달성한 기록 우선, 상위 10개만 남기기
    if type(score) is not int or score < 0:
        raise ValueError("점수는 0 이상의 정수여야 합니다.")
    path = Path(path)
    rows = load_scores(path)
    entry = {"score": score, "date": datetime.now().astimezone().isoformat(timespec="seconds")}
    rows.append(entry)
    rows = sorted(rows, key=lambda row: -row["score"])[:10]
    rank = next((i for i, row in enumerate(rows, 1) if row is entry), None)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".scores-", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(rows, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        # 다 써진 파일로 교체해야 저장 실패 때 기존 기록이 남음
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return rows, rank


def prepare_records(g, path=SCORE_PATH):
    # 결과 화면에 계속 있어도 같은 점수가 여러 번 저장되지 않게
    if g["state"] not in ("WIN", "RANKINGS") or g.get("records_loaded"):
        return
    g["records_loaded"] = True
    try:
        if g["state"] == "WIN":
            g["records"], rank = save_score(g["score"], path)
            g["record_message"] = f"새 기록 {rank}위!" if rank else "10위권 밖의 기록입니다"
        else:
            g["records"] = load_scores(path)
            g["record_message"] = "최종 클리어 기록"
    except (OSError, ValueError) as error:
        g["records"] = []
        g["record_message"] = "기록 저장 실패" if g["state"] == "WIN" else "기록 읽기 실패"
        print(f"{g['record_message']}: {error}", file=sys.stderr)
