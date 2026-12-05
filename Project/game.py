import math


# 크기는 cm. 같은 종류라도 큰 물고기가 더 어렵게
STAGES = [
    {"name": "연못", "target": 80, "fish": [
        {"name": "작은 물고기", "score": 10, "weight": 50, "size": (5, 15), "reaction": (1.2, 1.8)},
        {"name": "잉어", "score": 20, "weight": 30, "size": (15, 35), "reaction": (1.0, 1.5)},
        {"name": "금붕어", "score": 50, "weight": 15, "size": (10, 25), "reaction": (0.8, 1.2)},
        {"name": "희귀 물고기", "score": 100, "weight": 5, "size": (25, 45), "reaction": (0.6, 1.0)},
    ]},
    {"name": "강", "target": 150, "fish": [
        {"name": "피라미", "score": 15, "weight": 45, "size": (8, 18), "reaction": (1.0, 1.5)},
        {"name": "송어", "score": 30, "weight": 30, "size": (20, 45), "reaction": (0.8, 1.2)},
        {"name": "연어", "score": 60, "weight": 20, "size": (40, 80), "reaction": (0.6, 1.0)},
        {"name": "철갑상어", "score": 120, "weight": 5, "size": (80, 150), "reaction": (0.5, 0.8)},
    ]},
    {"name": "바다", "target": 200, "fish": [
        {"name": "고등어", "score": 20, "weight": 40, "size": (20, 40), "reaction": (0.9, 1.3)},
        {"name": "도미", "score": 40, "weight": 35, "size": (25, 60), "reaction": (0.7, 1.1)},
        {"name": "참치", "score": 80, "weight": 20, "size": (80, 180), "reaction": (0.5, 0.9)},
        {"name": "청새치", "score": 150, "weight": 5, "size": (150, 300), "reaction": (0.4, 0.7)},
    ]},
]


STAGE_SECONDS = 60.0
SHADOW_SECONDS = 5.0
CATCH_SECONDS = 10.0
PROGRESS_GOAL = 3.0
RESULT_SECONDS = 1.5
MOVE_SPEED = 80.0
CAST_RANGE = 24
PLAYER_HALF = 0.03
GRAVITY = 0.9
IMPULSE = 0.45
MAX_RISE_SPEED = 1.2
# 바만 느리게, 제한 시간까지 느려지면 안 됨
CATCH_MOTION_SCALE = 0.75
UPGRADES = {
    "range": ("긴 낚싯대", "시작 거리: 24 → 40픽셀"),
    "control": ("직접 조작", "상하 방향키로 바 이동"),
    "speed": ("빠른 발걸음", "이동 속도: 80 → 110"),
    "width": ("넓은 목표", "목표 영역 크기 +30%"),
    "score": ("추가 점수", "포획 점수 +25%"),
    "quality": ("희귀종 사냥꾼", "최저 점수 물고기 제외"),
}


def new_game():
    # 새 게임에서는 강화도 전부 초기화
    return dict(state="TITLE", stage=0, score=0, stage_score=0,
                remaining=STAGE_SECONDS, x=120.0, upgrades=set(), shadow=None,
                result_age=0.0, success=False, awarded=0, bonus=0.0, upgrade=None)


def select_fish(stage, upgrades, rng):
    # 최저 점수 제외 강화부터 적용하고 물고기 뽑기
    fishes = STAGES[stage]["fish"]
    if "quality" in upgrades:
        lowest = min(f["score"] for f in fishes)
        fishes = [f for f in fishes if f["score"] > lowest]
    fish = rng.choices(fishes, weights=[f["weight"] for f in fishes], k=1)[0]
    small, large = fish["size"]
    size = rng.randint(small, large)
    fast, slow = fish["reaction"]
    reaction = slow - (slow - fast) * (size - small) / (large - small)
    difficulty = max(0, min(1, (1.8 - reaction) / 1.4))
    return dict(fish, size_cm=size, target_height=0.40 - 0.16 * difficulty,
                period=(4.0 - 1.5 * difficulty) / CATCH_MOTION_SCALE)


def spawn_shadow(g, rng):
    # 바로 전 위치랑은 좀 떨어져서 나오게
    old = g["shadow"]
    positions = [x for x in range(50, 221) if old is None or abs(x - old["x"]) >= 40]
    g["shadow"] = dict(x=rng.choice(positions), age=0.0,
                       fish=select_fish(g["stage"], g["upgrades"], rng))
    g["state"] = "SEARCH"


def cast_range(g):
    return 40 if "range" in g["upgrades"] else CAST_RANGE


def can_cast(g):
    # 거리 기준은 캐릭터가 아니라 낚싯줄 끝
    return abs(g["x"] + 30 - g["shadow"]["x"]) <= cast_range(g)


def target_bounds(g):
    # 위아래 왕복은 사인 함수로. 범위 확대 강화도 여기서
    fish = g["shadow"]["fish"]
    height = fish["target_height"] * (1.3 if "width" in g["upgrades"] else 1)
    center = 0.5 + 0.3 * math.sin(2 * math.pi * g["catch_age"] / fish["period"])
    return max(0, center - height / 2), min(1, center + height / 2)


def finish_catch(g, success):
    # 성공했을 때만 접근 보너스랑 강화 보너스 합산
    g.update(state="RESULT", success=success, result_age=0.0, awarded=0)
    if success:
        points = g["shadow"]["fish"]["score"] * (1 + g["bonus"])
        points *= 1.25 if "score" in g["upgrades"] else 1
        g["awarded"] = int(points + 0.5)
        g["score"] += g["awarded"]
        g["stage_score"] += g["awarded"]


def update_game(g, held, pressed, dt, rng):
    # 화면 바뀌면 바로 return. A 한 번에 다음 낚시까지 시작하지 않도록
    state = g["state"]
    if state == "TITLE" and "B" in pressed:
        g.update(state="RANKINGS", records_loaded=False)
        return
    if state == "RANKINGS":
        if "A" in pressed:
            g.update(state="TITLE", records_loaded=False)
        return
    if state in ("TITLE", "GAMEOVER", "WIN"):
        if (state == "TITLE" and pressed) or "A" in pressed:
            g.clear()
            g.update(new_game())
            spawn_shadow(g, rng)
        return
    if state == "STAGE_CLEAR":
        if "A" in pressed:
            upgrade = rng.choice([u for u in UPGRADES if u not in g["upgrades"]])
            g["upgrades"].add(upgrade)
            g.update(state="UPGRADE", upgrade=upgrade)
        return
    if state == "UPGRADE":
        if "A" in pressed:
            g.update(stage=g["stage"] + 1, stage_score=0, remaining=STAGE_SECONDS,
                     x=120.0, shadow=None)
            spawn_shadow(g, rng)
        return

    # 한 프레임이 길어져도 바가 튀지 않게 잘게 나눠 계산
    left = max(0.0, dt)
    while left > 1e-9:
        step = min(left, 0.02)
        left -= step
        cleared = g["stage_score"] >= STAGES[g["stage"]]["target"]
        if not (state == "RESULT" and cleared):
            g["remaining"] = max(0.0, g["remaining"] - step)
            if g["remaining"] <= 1e-9:
                g.update(state="GAMEOVER", remaining=0.0)
                return
        if state == "SEARCH":
            speed = 110 if "speed" in g["upgrades"] else MOVE_SPEED
            g["x"] = max(20, min(190, g["x"] + speed * step * (("R" in held) - ("L" in held))))
            g["shadow"]["age"] += step
            if g["shadow"]["age"] >= SHADOW_SECONDS - 1e-9:
                spawn_shadow(g, rng)
                return
        elif state == "CATCH":
            g["catch_age"] += step
            if g["catch_age"] >= CATCH_SECONDS - 1e-9:
                finish_catch(g, False)
                return
            motion_step = step * CATCH_MOTION_SCALE
            if "control" in g["upgrades"]:
                g["bar"] += 0.6 * motion_step * (("D" in held) - ("U" in held))
                g["velocity"] = 0.0
            else:
                g["bar"] += g["velocity"] * motion_step + 0.5 * GRAVITY * motion_step * motion_step
                g["velocity"] += GRAVITY * motion_step
            if g["bar"] <= PLAYER_HALF or g["bar"] >= 1 - PLAYER_HALF:
                g["bar"] = max(PLAYER_HALF, min(1 - PLAYER_HALF, g["bar"]))
                g["velocity"] = 0.0
            low, high = target_bounds(g)
            inside = low <= g["bar"] - PLAYER_HALF and g["bar"] + PLAYER_HALF <= high
            g["progress"] = max(0.0, g["progress"] + step * (1 if inside else -0.5))
            if g["progress"] >= PROGRESS_GOAL - 1e-9:
                finish_catch(g, True)
                return
        elif state == "RESULT":
            g["result_age"] += step
            if g["result_age"] >= RESULT_SECONDS - 1e-9:
                if cleared:
                    g["state"] = "WIN" if g["stage"] == 2 else "STAGE_CLEAR"
                else:
                    spawn_shadow(g, rng)
                return
    # 시간 초과 확인이 먼저, 그다음 버튼 처리
    if state == "SEARCH" and "A" in pressed and can_cast(g):
        g.update(state="CATCH", catch_age=0.0, bar=0.5, velocity=0.0, progress=0.0,
                 bonus=0.5 * (1 - g["shadow"]["age"] / SHADOW_SECONDS))
    elif state == "CATCH" and "B" in pressed and "control" not in g["upgrades"]:
        g["velocity"] = max(-MAX_RISE_SPEED, g["velocity"] - IMPULSE)
