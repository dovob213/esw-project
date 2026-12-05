from digitalio import DigitalInOut, Direction
from adafruit_rgb_display import st7789
import board


BUTTON_PINS = {"A": "D5", "B": "D6", "L": "D27", "R": "D23",
               "U": "D17", "D": "D22", "C": "D4"}


class Joystick:
    def __init__(self):
        # 중간에 실패한 경우에도 이미 잡은 핀은 해제
        try:
            self._initialize()
        except BaseException:
            try:
                self.close()
            except Exception as error:
                print(f"초기화 실패 후 장치 해제 오류: {error}")
            raise

    def _initialize(self):
        # 현재 보드 배선 기준. 화면 회전값도 여기
        self.cs_pin = DigitalInOut(board.CE0)
        self.dc_pin = DigitalInOut(board.D25)
        self.reset_pin = DigitalInOut(board.D24)

        self.spi = board.SPI()
        self.disp = st7789.ST7789(
            self.spi, height=240, y_offset=80, rotation=180,
            cs=self.cs_pin, dc=self.dc_pin, rst=self.reset_pin, baudrate=24_000_000)

        for name, pin in BUTTON_PINS.items():
            button = DigitalInOut(getattr(board, pin))
            setattr(self, f"button_{name}", button)
            button.direction = Direction.INPUT

        self.backlight = DigitalInOut(board.D26)
        self.backlight.switch_to_output()
        self.backlight.value = True

    def close(self):
        # 하나 해제하다 실패해도 나머지는 계속 정리하기
        errors = []
        backlight = getattr(self, "backlight", None)
        if backlight is not None:
            try:
                backlight.value = False
            except Exception as error:
                errors.append(f"backlight: {error}")
        names = [f"button_{name}" for name in "ABCLUDR"]
        names += ["backlight", "reset_pin", "dc_pin", "cs_pin", "spi"]
        for name in names:
            resource = getattr(self, name, None)
            if resource is not None:
                try:
                    resource.deinit()
                    setattr(self, name, None)
                except Exception as error:
                    errors.append(f"{name}: {error}")
        if errors:
            raise RuntimeError("; ".join(errors))
