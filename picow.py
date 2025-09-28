# CODE FLASHED ONTO RASPBERRY PI PICO W
import machine
import network
import urequests
import ujson
import time
import _thread
from machine import Pin, I2C

WIFI_SSID = "connector"
WIFI_PASSWORD = "piippiip"
SERVER_URL = "http://172.20.10.2:5000"

I2C_SDA = 4
I2C_SCL = 5
BAR_PINS = [6, 7, 8, 9, 10, 11, 12, 13, 14, 15]
BUZZER_PIN = 16
BUTTON_COMPLETE = 17
BUTTON_SKIP_TASK = 18
BUTTON_SKIP_PERIOD = 19
BUTTON_DELETE_TASK = 21
SWITCH_PHONE_MONITOR = 20


class LCD_I2C:
    def __init__(self, i2c, addr=0x3F):
        self.i2c = i2c
        self.addr = addr
        self.init_lcd()

    def write_nibble(self, nibble):
        data = nibble | 0x08
        self.i2c.writeto(self.addr, bytes([data]))
        data |= 0x04
        self.i2c.writeto(self.addr, bytes([data]))
        time.sleep_us(1)
        data &= ~0x04
        self.i2c.writeto(self.addr, bytes([data]))
        time.sleep_us(50)

    def write_byte(self, byte, mode=0):
        self.write_nibble((byte & 0xF0) | mode)
        self.write_nibble(((byte << 4) & 0xF0) | mode)

    def init_lcd(self):
        time.sleep_ms(50)
        for _ in range(3):
            self.write_nibble(0x30)
            time.sleep_ms(5)
        self.write_nibble(0x20)
        self.write_byte(0x28)
        self.write_byte(0x0C)
        self.write_byte(0x01)
        time.sleep_ms(2)
        self.write_byte(0x06)

    def clear(self):
        self.write_byte(0x01)
        time.sleep_ms(2)

    def set_cursor(self, row, col):
        addr = 0x80 + (0x40 * row) + col
        self.write_byte(addr)

    def print(self, text):
        for char in text:
            self.write_byte(ord(char), 0x01)


i2c = I2C(0, sda=Pin(I2C_SDA), scl=Pin(I2C_SCL), freq=400000)
lcd = LCD_I2C(i2c, addr=0x3F)
bar_segments = [Pin(p, Pin.OUT) for p in BAR_PINS]
buzzer = Pin(BUZZER_PIN, Pin.OUT)
btn_complete = Pin(BUTTON_COMPLETE, Pin.IN, Pin.PULL_DOWN)
btn_skip_task = Pin(BUTTON_SKIP_TASK, Pin.IN, Pin.PULL_DOWN)
btn_skip_period = Pin(BUTTON_SKIP_PERIOD, Pin.IN, Pin.PULL_DOWN)
btn_delete_task = Pin(BUTTON_DELETE_TASK, Pin.IN, Pin.PULL_DOWN)
switch_monitor = Pin(SWITCH_PHONE_MONITOR, Pin.IN, Pin.PULL_UP)

wifi_connected = False
current_state = {}
phone_blaring = False

last_button_times = {"complete": 0, "end_early": 0, "skip_period": 0, "delete_task": 0}
DEBOUNCE_MS = 300

last_switch_state = None


def connect_wifi():
    global wifi_connected
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    lcd.clear()
    lcd.print("Connecting WiFi...")
    wlan.connect(WIFI_SSID, WIFI_PASSWORD)
    timeout = 10
    while not wlan.isconnected() and timeout > 0:
        time.sleep(1)
        timeout -= 1
    if wlan.isconnected():
        wifi_connected = True
        ip = wlan.ifconfig()[0]
        print("Connected:", ip)
        lcd.clear()
        lcd.print("WiFi OK")
        time.sleep(1)
    else:
        lcd.clear()
        lcd.print("WiFi Failed!")
        time.sleep(2)


def beep(duration=0.1, times=1):
    for _ in range(times):
        buzzer.on()
        time.sleep(duration)
        buzzer.off()
        time.sleep(0.1)


def blare_buzzer():
    global phone_blaring
    while phone_blaring:
        buzzer.on()
        time.sleep(0.3)
        buzzer.off()
        time.sleep(0.1)


def api_request(method="GET", action=None, data=None):
    if not wifi_connected:
        return None
    try:
        url = f"{SERVER_URL}/api/pico"
        if method == "GET":
            res = urequests.get(url)
        elif method == "POST":
            headers = {"Content-Type": "application/json"}
            payload = {"action": action}
            if data:
                payload.update(data)

            res = urequests.post(url, data=ujson.dumps(payload), headers=headers)
        else:
            return None
        if res.status_code == 200:
            return res.json()
    except Exception as e:
        print("API error:", e)
    return None


def format_time(seconds):
    minutes = seconds // 60
    secs = seconds % 60
    return f"{minutes:02}:{secs:02}"


def update_bar(percentage):
    num_on = int((percentage / 100) * 10)
    for i, pin in enumerate(bar_segments):
        pin.value(1 if i < num_on else 0)


def update_display():
    if not current_state:
        return
    lcd.clear()
    task = current_state.get("task", {})
    timer = current_state.get("timer", {})

    if task.get("active"):
        lcd.set_cursor(0, 0)
        lcd.print(task["name"][:16])
        if timer.get("active"):
            time_str = format_time(timer["remaining_seconds"])
            status = "BREAK" if timer["is_break"] else "WORK"
            lcd.set_cursor(1, 0)
            lcd.print(f"{time_str} {status}")

            update_bar(timer["progress_percent"])

            if timer["remaining_seconds"] == 0:
                beep(0.1, 4)
        else:
            lcd.set_cursor(1, 0)
            lcd.print("Ready")
            update_bar(0)
    else:
        lcd.print("No task")
        lcd.set_cursor(1, 0)
        lcd.print("Waiting...")
        update_bar(0)


def handle_buttons():
    now = time.ticks_ms()
    if btn_complete.value():
        if time.ticks_diff(now, last_button_times["complete"]) > DEBOUNCE_MS:
            print("Button 1 pressed: skip_task")
            api_request("POST", "skip_task")
            state = api_request("GET")
            if state:
                current_state.update(state)
                update_display()
            beep(0.1, 3)
            last_button_times["complete"] = now
    if btn_skip_task.value():
        if time.ticks_diff(now, last_button_times["end_early"]) > DEBOUNCE_MS:
            print("Button 2 pressed: end_task_early")
            api_request("POST", "end_task_early")
            beep(0.1, 3)
            last_button_times["end_early"] = now
    if btn_skip_period.value():
        if time.ticks_diff(now, last_button_times["skip_period"]) > DEBOUNCE_MS:
            print("Button 3 pressed: skip_period")
            response = api_request("POST", "skip_period")
            print("Skip period API response:", response)
            beep(0.2, 1)
            if response:
                current_state.update(response)
                update_display()
            last_button_times["skip_period"] = now
    if btn_delete_task.value():
        print("GP21 button press detected")
        if time.ticks_diff(now, last_button_times["delete_task"]) > DEBOUNCE_MS:
            print("Button 4 pressed: delete_task")
            response = api_request("POST", "delete_task")
            print("Delete task API response:", response)
            beep(0.1, 3)
            last_button_times["delete_task"] = now


def handle_switch():
    global last_switch_state
    current = not switch_monitor.value()
    if current != last_switch_state:
        print(f"Switch toggled. New state: {current}")
        api_request("POST", "phone_monitoring_toggle", {"enabled": current})
        beep(0.1, 1 if current else 2)
        last_switch_state = current


def handle_phone_buzzer():
    global phone_blaring
    phone = current_state.get("phone", {})
    detected = phone.get("detected", False)
    enabled = phone.get("monitoring_enabled", False)
    if detected and enabled and not phone_blaring:
        phone_blaring = True
        _thread.start_new_thread(blare_buzzer, ())
    elif (not detected or not enabled) and phone_blaring:
        phone_blaring = False


def main():
    global current_state, last_switch_state
    connect_wifi()
    last_switch_state = not switch_monitor.value()
    while True:
        try:
            state = api_request("GET")
            if state:
                current_state = state
                update_display()
                handle_phone_buzzer()
            handle_buttons()
            handle_switch()
            time.sleep(0.1)
        except Exception as e:
            lcd.clear()
            lcd.print("Error!")
            time.sleep(5)


main()
