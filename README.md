# Pi-crastinator

A working, human-centered system that helps you protect focused time, reduce distraction, and form small sustainable habits. It combines a lightweight web todo + Pomodoro flow with two Raspberry Pi clients: a camera-driven phone detector (RPi 5) and a Raspberry Pi Pico W that runs the timer and display.

This was built for the OSC Mini Hackathon!

---

## Why this matters
- Save mental energy: start focused work in one click and let the system handle timing and transitions so you can get into flow faster.
- Reduce interruptions: the system provides gentle, physical nudges (short buzzer tones, LED progress bar) that encourage better habits without shaming.
- Low friction: physical controls on the Pico W let you take actions without touching your computer or phone.
- Respect privacy: phone detection runs locally; frames are processed in memory and not stored.

---

## Key features
- Quick task entry and one-click session start from the browser.
- Standard Pomodoro workflow (25/5 minutes with a longer break after four sessions) coordinated by the server.
- Physical controls on the Pico W:
  - Complete / skip tasks.
  - Skip or switch current period (work ↔ break).
  - Delete current task.
  - Toggle phone-monitoring on/off with a switch — full control from the device.
- Local, camera-based phone detection running on RPi 5 to nudge you when a phone appears in view.
- Calm feedback loop: LCD status, short buzzer tones, and a 10-segment LED bar for progress — designed to be useful without creating stress.

---

## How it works
1. You add tasks through the web UI and start a session.
2. The server marks the task as active and starts a timer (server-side).
3. The Pico W polls the server and displays the current task and countdown on the LCD.
4. When the RPi 5 detects a phone, it sends a small status update to the server.
5. If phone-monitoring is enabled, the Pico W prompts the buzzer to go off, prompting you to put the phone away.
6. You can control the session from the Pico W buttons without touching any devices (phones, laptop, etc).

---

## Next steps
- Add integration with iCloud, Microsoft ToDo, and Google Tasks.
- Add opt-in analytics to visualize your productivity over time.
- Improve phomne detection robustness and lower false positives.
- Analyze behavior to automatically suggest focus blocks.
- Provide a configuration page for durations, buzzer volume, and LED behavior.
