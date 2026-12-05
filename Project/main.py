import math
from pathlib import Path
import queue
import random
import sys
import threading
import time

from PIL import Image, ImageDraw, ImageFont

from game import (STAGES, UPGRADES, SHADOW_SECONDS, CATCH_SECONDS, PROGRESS_GOAL,
                  PLAYER_HALF, new_game, update_game, can_cast, cast_range, target_bounds)

from scores import prepare_records

WIDTH = HEIGHT = 240
FRAME_SECONDS = 0.04
BUTTONS = "ABCLUDR"
DEBOUNCE_SECONDS = 0.03
B_DEBOUNCE_SECONDS = 0.01
INPUT_SECONDS = 0.005
FONT = ImageFont.truetype(str(Path(__file__).resolve().parent / "assets" / "NanumGothic.ttf"), 13)


# 입력 처리
def read_inputs(pins, stable, candidates, changed_at, now):
    # 누르고 있는 상태랑 새로 누른 순간은 구분해서 쓰기
    pressed = set()
    for name, pin in pins.items():
        value = not pin.value
        if value != candidates[name]:
            candidates[name] = value
            changed_at[name] = now
        debounce = B_DEBOUNCE_SECONDS if name == "B" else DEBOUNCE_SECONDS
        if value != stable[name] and now - changed_at[name] >= debounce:
            stable[name] = value
            if value:
                pressed.add(name)
    return {name for name, value in stable.items() if value}, pressed


def poll_inputs(pins, stable, events, stop):
    # 화면 전송 중에도 연타는 놓치면 안 됨
    candidates = stable.copy()
    changed_at = dict.fromkeys(pins, time.monotonic())
    try:
        while not stop.is_set():
            now = time.monotonic()
            held, pressed = read_inputs(pins, stable, candidates, changed_at, now)
            # 버튼 변화가 없어도 시간은 보내줘야 게임이 계속 진행됨
            events.put((now, held, pressed))
            stop.wait(INPUT_SECONDS)
    except Exception as error:
        events.put(error)


def process_inputs(game, events, previous, held, rng):
    # 쌓인 입력도 순서대로. 여러 번 누른 걸 하나로 합치면 안 됨
    for _ in range(events.qsize()):
        sample = events.get_nowait()
        if isinstance(sample, Exception):
            raise sample
        now, current, pressed = sample
        update_game(game, held, pressed, max(0, now - previous), rng)
        prepare_records(game)
        previous, held = now, current
    return previous, held


# 화면 그리기
def center_text(draw, text, y, color="white", spacing=4):
    # 띄어쓰기 넓힌 만큼도 계산에 넣기
    words = text.split()
    widths = [draw.textlength(word, font=FONT) for word in words]
    gap = draw.textlength(" ", font=FONT) + spacing
    x = (WIDTH - sum(widths) - gap * (len(words) - 1)) / 2
    for word, width in zip(words, widths):
        draw.text((x, y), word, fill=color, font=FONT)
        x += width + gap


def draw_background(draw, stage_index):
    # 하늘은 공통, 물가만 단계별로 다르게
    draw.rectangle((0, 0, WIDTH, 100), fill=(135, 206, 235))
    draw.rectangle((0, 100, WIDTH, HEIGHT), fill=(80, 170, 120))

    if stage_index == 0:
        draw.ellipse((5, 105, 235, 230), fill=(40, 120, 190))
        for x in range(20, 230, 40):
            draw.arc((x, 145, x + 25, 155), 0, 180, fill=(180, 220, 255))
            draw.arc((x + 10, 185, x + 35, 195), 0, 180, fill=(180, 220, 255))

    elif stage_index == 1:
        draw.polygon(
            ((0, 135), (80, 128), (160, 135), (239, 128),
             (239, 220), (160, 228), (80, 220), (0, 228)),
            fill=(35, 145, 170)
        )
        for y in (153, 181, 207):
            for x in range(-10, 240, 60):
                draw.line((x, y, x + 32, y), fill=(165, 230, 225), width=2)
                draw.line((x + 27, y - 3, x + 32, y), fill=(165, 230, 225))
        for x in (10, 65, 180, 220):
            draw.ellipse((x, 126, x + 12, 132), fill=(135, 145, 140))
            draw.ellipse((x - 5, 230, x + 9, 236), fill=(135, 145, 140))

    else:
        draw.rectangle((0, 100, WIDTH, 132), fill=(225, 202, 145))
        draw.rectangle((0, 133, WIDTH, HEIGHT), fill=(25, 85, 165))
        draw.rectangle((0, 133, WIDTH, 151), fill=(45, 160, 190))
        for y in (153, 181, 229):
            for x in range(-15, 240, 40):
                draw.arc((x, y, x + 40, y + 12), 0, 180,
                         fill=(210, 240, 250), width=2)
        for x in (25, 190):
            draw.line((x, 65, x + 5, 61, x + 10, 65, x + 15, 61, x + 20, 65),
                      fill=(245, 250, 255), width=2)

def draw_player(draw, x, lift=0):
    # 몸이랑 낚싯대가 같이 움직이도록 x 기준으로 그림
    draw.ellipse((x - 10, 75 - lift, x + 10, 95 - lift), fill=(255, 210, 160))
    draw.rectangle((x - 10, 95 - lift, x + 10, 125 - lift), fill=(50, 50, 180))
    draw.line((x + 8, 100 - lift, x + 35, 65 - lift), fill=(90, 60, 30), width=2)


def render(g):
    # 화면만 그리는 쪽. 점수나 상태 변경은 game.py에서
    screen = Image.new("RGB", (WIDTH, HEIGHT), (20, 50, 80))
    draw = ImageDraw.Draw(screen)
    state = g["state"]
    stage = STAGES[g["stage"]]
    if state in ("WIN", "RANKINGS"):
        center_text(draw, "최종 클리어!" if state == "WIN" else "최고 기록 10위", 4, "yellow")
        if state == "WIN":
            center_text(draw, f"이번 점수: {g['score']}점", 23)
        center_text(draw, g.get("record_message", "최종 클리어 기록"), 42, "cyan", spacing=1)
        rows = g.get("records", [])
        for index, row in enumerate(rows):
            y = 63 + index * 14
            draw.text((8, y), f"{index + 1:2}위", font=FONT, fill="white")
            draw.text((50, y), f"{row['score']}점", font=FONT, fill="white")
            draw.text((143, y), row['date'][:10], font=FONT, fill="white")
        if not rows:
            center_text(draw, "표시할 기록이 없습니다", 110)
        center_text(draw, "A: 다시 시작" if state == "WIN" else "A: 처음 화면", 220)
        return screen
    if state == "TITLE":
        center_text(draw, "픽셀 낚시", 65, "yellow")
        center_text(draw, "좌우 방향키: 이동", 110)
        center_text(draw, "A: 그림자 근처에서 낚시", 135)
        center_text(draw, "포획 중 B: 바 올리기", 160)
        center_text(draw, "A: 시작   B: 최고 기록", 205)
        return screen
    if state in ("STAGE_CLEAR", "UPGRADE", "GAMEOVER"):
        if state == "STAGE_CLEAR":
            center_text(draw, f"{stage['name']} 클리어!", 55, "yellow")
            center_text(draw, f"누적 점수: {g['score']}", 95)
            center_text(draw, "무료 낚싯대 강화", 135)
            center_text(draw, "A를 눌러 강화 뽑기", 190)
        elif state == "UPGRADE":
            name, effect = UPGRADES[g["upgrade"]]
            center_text(draw, "낚싯대 강화 완료!", 45, "yellow")
            center_text(draw, name, 85, "cyan")
            center_text(draw, effect, 120, spacing=1)
            center_text(draw, f"다음: {STAGES[g['stage'] + 1]['name']}", 160)
            center_text(draw, "A를 눌러 다음 단계", 200)
        else:
            center_text(draw, "시간 초과!", 65, "yellow")
            center_text(draw, f"최종 점수: {g['score']}", 110)
            center_text(draw, "A를 눌러 다시 시작", 180)
        return screen

    if state == "SEARCH":
        draw_background(draw, g["stage"])
        # 위치에 맞춰 살짝 들썩이기. 멈추면 동작도 멈추게 하기
        lift = round(2 * abs(math.sin(g["x"] / 8)))
        draw_player(draw, g["x"], lift)
        x = g["shadow"]["x"]
        # 사라지기 전  0.8초 동안 배경에 섞어서 흐려지게 하기
        shadow = screen.copy()
        shadow_draw = ImageDraw.Draw(shadow)
        shadow_draw.ellipse((x - 10, 153, x + 10, 163), fill=(15, 45, 65))
        shadow_draw.polygon(((x + 7, 158), (x + 15, 152), (x + 15, 164)), fill=(15, 45, 65))
        opacity = max(0, min(1, (SHADOW_SECONDS - g["shadow"]["age"]) / 0.8))
        screen = Image.blend(screen, shadow, opacity)
        draw = ImageDraw.Draw(screen)
        aim = g["x"] + 30
        color = "yellow" if can_cast(g) else "white"
        draw.line((aim, 65 - lift, aim, 148), fill=color)
        reach = cast_range(g)
        draw.line((max(0, aim - reach), 170, min(239, aim + reach), 170), fill=color)
        draw.line((aim, 166, aim, 174), fill=color)
        draw.rectangle((0, 194, 239, 239), fill=(20, 50, 80))
        center_text(draw, "A를 눌러 낚시 시작" if can_cast(g) else "그림자 가까이 이동하세요", 201, color)
        center_text(draw, f"다시 등장: {max(0, SHADOW_SECONDS - g['shadow']['age']):.1f}초", 222)
    elif state == "CATCH":
        low, high = target_bounds(g)
        top, height = 48, 146
        draw.rectangle((28, top, 84, top + height), outline="white")
        draw.rectangle((30, top + low * height, 82, top + high * height), fill=(35, 145, 85))
        y = top + g["bar"] * height
        draw.rectangle((32, y - PLAYER_HALF * height, 80, y + PLAYER_HALF * height), fill="yellow")
        draw.text((103, 65), "포획 진행도", font=FONT, fill="white")
        draw.rectangle((103, 89, 224, 105), outline="white")
        progress = min(1, g["progress"] / PROGRESS_GOAL)
        if progress > 0:
            draw.rectangle((105, 91, 105 + 117 * progress, 103), fill="lime")
        draw.text((103, 119), f"{int(progress * 100)}%", font=FONT, fill="white")
        draw.text((98, 145), f"남은 시간: {max(0, CATCH_SECONDS - g['catch_age']):.1f}초", font=FONT, fill="white")
        center_text(draw, "노란 바를 초록 영역 안에!", 205, spacing=2)
        center_text(draw, "상하 방향키: 바 이동" if "control" in g["upgrades"] else "B 연타: 바 올리기", 223)
    elif state == "RESULT":
        center_text(draw, "포획 성공!" if g["success"] else "물고기를 놓쳤어요!", 65, "yellow")
        if g["success"]:
            fish = g["shadow"]["fish"]
            center_text(draw, f"{fish['name']}  {fish['size_cm']} cm", 100, spacing=2)
            center_text(draw, f"빠른 접근: +{g['bonus'] * 100:.0f}%", 133)
            center_text(draw, f"낚싯대 보너스: {'25' if 'score' in g['upgrades'] else '0'}%", 158)
            center_text(draw, f"+{g['awarded']}점", 190, "yellow")

    draw.rectangle((0, 0, 239, 39), fill=(20, 50, 80))
    draw.text((5, 5), f"점수: {g['score']}", font=FONT, fill="white")
    draw.text((185, 5), f"{math.ceil(g['remaining'])}초", font=FONT, fill="white")
    draw.text((5, 24), f"{stage['name']}  {g['stage_score']}/{stage['target']}", font=FONT, fill="white")
    return screen


def main():
    # 버튼은 따로 읽고 여기서는 게임 진행이랑 화면 출력
    from Joystick import Joystick

    joystick = None
    input_thread = None
    stop = threading.Event()
    exit_code = 0
    try:
        joystick = Joystick()
        pins = {name: getattr(joystick, f"button_{name}") for name in BUTTONS}
        stable = {name: not pin.value for name, pin in pins.items()}
        previous = time.monotonic()
        held = {name for name, value in stable.items() if value}
        events = queue.Queue()
        rng = random.Random()
        game = new_game()
        input_thread = threading.Thread(target=poll_inputs,
                                        args=(pins, stable, events, stop),
                                        name="gpio-input")
        input_thread.start()
        while True:
            started = time.monotonic()
            previous, held = process_inputs(game, events, previous, held, rng)
            joystick.disp.image(render(game))
            time.sleep(max(0, FRAME_SECONDS - (time.monotonic() - started)))
    except KeyboardInterrupt:
        print("게임을 종료합니다.", flush=True)
    except Exception as error:
        print(f"게임 실행 실패: {error}", file=sys.stderr)
        exit_code = 1
    finally:
        # 입력 스레드부터 멈추고 GPIO 닫기
        stop.set()
        if input_thread is not None and input_thread.ident is not None:
            input_thread.join()
        if joystick is not None:
            try:
                joystick.close()
            except Exception as error:
                print(f"장치 해제 실패: {error}", file=sys.stderr)
                exit_code = 1
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
