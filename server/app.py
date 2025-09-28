from flask import Flask, render_template, request, jsonify, redirect, url_for
from datetime import datetime, timedelta
import json
import os
import time

app = Flask(__name__)

global tasks
tasks = []
current_task = None
phone_detected = False
anti_phone_enabled = True

timer_state = {
    "active": False,
    "start_time": None,
    "duration": 25 * 60,
    "is_break": False,
    "session_count": 0,
}


@app.route("/api/current-task")
def get_current_task():
    global current_task, timer_state
    return jsonify(
        {
            "task": current_task,
            "phone_detected": phone_detected,
            "anti_phone_enabled": anti_phone_enabled,
            "timer": timer_state,
        }
    )


@app.route("/api/timer-status")
def get_timer_status():
    global timer_state
    if timer_state["active"] and timer_state["start_time"]:
        elapsed = time.time() - timer_state["start_time"]
        remaining = max(0, timer_state["duration"] - elapsed)

        return jsonify(
            {
                "active": timer_state["active"],
                "remaining": int(remaining),
                "duration": timer_state["duration"],
                "is_break": timer_state["is_break"],
                "session_count": timer_state["session_count"],
            }
        )
    else:
        return jsonify(
            {
                "active": False,
                "remaining": 0,
                "duration": timer_state["duration"],
                "is_break": timer_state["is_break"],
                "session_count": timer_state["session_count"],
            }
        )


@app.route("/api/phone-status", methods=["POST"])
def update_phone_status():
    global phone_detected
    data = request.get_json()
    phone_detected = data.get("detected", False)
    return jsonify({"status": "updated"})


@app.route("/api/phone-status")
def get_phone_status():
    return jsonify({"detected": phone_detected, "enabled": anti_phone_enabled})


@app.route("/api/toggle-anti-phone", methods=["POST"])
def toggle_anti_phone():
    global anti_phone_enabled
    anti_phone_enabled = not anti_phone_enabled
    return jsonify({"enabled": anti_phone_enabled})


@app.route("/")
def index():
    return render_template("index.html", tasks=tasks, current_task=current_task)


@app.route("/add-task", methods=["POST"])
def add_task():
    task_name = request.form["task_name"]

    new_task = {
        "id": len(tasks) + 1,
        "name": task_name,
        "completed": False,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }

    tasks.append(new_task)
    return redirect(url_for("index"))


@app.route("/start-task/<int:task_id>")
def start_task(task_id):
    global current_task, timer_state
    task = next((t for t in tasks if t["id"] == task_id), None)
    if task:
        current_task = task
        timer_state["active"] = True
        timer_state["start_time"] = time.time()
        timer_state["duration"] = 25 * 60
        timer_state["is_break"] = False
        timer_state["session_count"] += 1
    return redirect(url_for("index"))


@app.route("/api/pico", methods=["GET", "POST"])
def pico_api():
    global current_task, timer_state, phone_detected, anti_phone_enabled

    if request.method == "GET":
        remaining_time = 0
        if timer_state["active"] and timer_state["start_time"]:
            elapsed = time.time() - timer_state["start_time"]
            remaining_time = max(0, timer_state["duration"] - elapsed)

            if remaining_time == 0:
                if timer_state["is_break"]:
                    timer_state["active"] = False
                    timer_state["is_break"] = False
                else:
                    timer_state["start_time"] = time.time()
                    if timer_state["session_count"] % 4 == 0:
                        timer_state["duration"] = 15 * 60
                    else:
                        timer_state["duration"] = 5 * 60
                    timer_state["is_break"] = True
                    remaining_time = timer_state["duration"]

        progress_percent = 0
        if timer_state["duration"] > 0:
            progress_percent = int((remaining_time / timer_state["duration"]) * 100)

        return jsonify(
            {
                "status": "ok",
                "task": {
                    "name": current_task["name"] if current_task else "No active task",
                    "active": current_task is not None,
                },
                "timer": {
                    "active": timer_state["active"],
                    "remaining_seconds": int(remaining_time),
                    "remaining_minutes": int(remaining_time // 60),
                    "total_seconds": timer_state["duration"],
                    "is_break": timer_state["is_break"],
                    "progress_percent": progress_percent,
                    "session_count": timer_state["session_count"],
                },
                "phone": {
                    "detected": phone_detected,
                    "monitoring_enabled": anti_phone_enabled,
                },
            }
        )

    elif request.method == "POST":
        data = request.get_json()
        action = data.get("action")
        response = {"status": "ok", "message": "Unknown action"}

        if action == "complete_task":
            if current_task:
                task = next((t for t in tasks if t["id"] == current_task["id"]), None)
                if task:
                    task["completed"] = True
                current_task = None
                timer_state["active"] = False
                timer_state["start_time"] = None
                response["message"] = "Task completed"
            else:
                response["message"] = "No active task to complete"

        elif action == "skip_task":
            if current_task:
                task_to_move = current_task

                tasks[:] = [t for t in tasks if t["id"] != task_to_move["id"]]
                tasks.append(task_to_move)

                current_task = tasks[0] if tasks else None
                timer_state["active"] = False
                timer_state["start_time"] = None
                timer_state["duration"] = 25 * 60
                timer_state["is_break"] = False

                if current_task:
                    timer_state["active"] = True
                    timer_state["start_time"] = time.time()
                    response["message"] = (
                        f"Task '{task_to_move['name']}' skipped. Next task '{current_task['name']}' started."
                    )
                else:
                    response["message"] = (
                        f"Task '{task_to_move['name']}' skipped. No tasks remaining."
                    )

            else:
                if tasks:
                    current_task = tasks[0]
                    timer_state["active"] = True
                    timer_state["start_time"] = time.time()
                    timer_state["duration"] = 25 * 60
                    timer_state["is_break"] = False
                    response["message"] = (
                        f"No active task. First task '{current_task['name']}' selected and started."
                    )
                else:
                    response["message"] = (
                        "No active task to skip and no tasks available."
                    )
                app.logger.info(response["message"])

        elif action == "delete_task":
            if current_task:
                app.logger.info(f"Deleting task: {current_task['name']}")
                tasks[:] = [t for t in tasks if t["id"] != current_task["id"]]
                current_task = None
                timer_state["active"] = False
                timer_state["start_time"] = None
                timer_state["duration"] = 25 * 60
                timer_state["is_break"] = False
                response["message"] = "Current task deleted successfully."
            else:
                response["message"] = "No active task to delete."

        elif action == "end_task_early":
            if timer_state["active"] or current_task:
                current_task = None
                timer_state["active"] = False
                timer_state["start_time"] = None
                response["message"] = "Task ended early"
            else:
                response["message"] = "No active timer to stop"

        elif action == "skip_period":
            if timer_state["active"]:
                elapsed = time.time() - timer_state["start_time"]
                remaining = max(0, timer_state["duration"] - elapsed)

                if timer_state["is_break"]:
                    timer_state["start_time"] = time.time()
                    timer_state["duration"] = 25 * 60
                    timer_state["is_break"] = False
                    timer_state["session_count"] += 1

                    response["message"] = "Break skipped, work session started"
                else:
                    timer_state["start_time"] = time.time()
                    if timer_state["session_count"] % 4 == 0:
                        timer_state["duration"] = 15 * 60

                    else:
                        timer_state["duration"] = 5 * 60

                    timer_state["is_break"] = True

                    response["message"] = "Work skipped, break session started"

                timer_state["active"] = True
            else:
                timer_state["active"] = True
                timer_state["start_time"] = time.time()
                timer_state["duration"] = 25 * 60
                timer_state["is_break"] = False
                timer_state["session_count"] = 1

                response["message"] = "First work session started"

        elif action == "phone_detected":
            phone_detected = data.get("detected", False)
            response["message"] = f"Phone detection updated: {phone_detected}"

        elif action == "phone_monitoring_toggle":
            anti_phone_enabled = data.get("enabled", True)
            response["message"] = (
                f"Phone monitoring: {'enabled' if anti_phone_enabled else 'disabled'}"
            )

        remaining_time = 0
        if timer_state["active"] and timer_state["start_time"]:
            elapsed = time.time() - timer_state["start_time"]
            remaining_time = max(0, timer_state["duration"] - elapsed)

        progress_percent = 0
        if timer_state["duration"] > 0:
            progress_percent = int((remaining_time / timer_state["duration"]) * 100)

        response.update(
            {
                "task": {
                    "name": current_task["name"] if current_task else "No active task",
                    "active": current_task is not None,
                },
                "timer": {
                    "active": timer_state["active"],
                    "remaining_seconds": int(remaining_time),
                    "remaining_minutes": int(remaining_time // 60),
                    "total_seconds": timer_state["duration"],
                    "is_break": timer_state["is_break"],
                    "progress_percent": progress_percent,
                    "session_count": timer_state["session_count"],
                },
                "phone": {
                    "detected": phone_detected,
                    "monitoring_enabled": anti_phone_enabled,
                },
            }
        )

        return jsonify(response)


@app.route("/complete-task/<int:task_id>")
def complete_task(task_id):
    global current_task, timer_state
    task = next((t for t in tasks if t["id"] == task_id), None)
    if task:
        task["completed"] = True
        if current_task and current_task["id"] == task_id:
            current_task = None
            timer_state["active"] = False
            timer_state["start_time"] = None
    return redirect(url_for("index"))


@app.route("/delete-task/<int:task_id>")
def delete_task(task_id):
    global tasks, current_task, timer_state
    tasks = [t for t in tasks if t["id"] != task_id]
    if current_task and current_task["id"] == task_id:
        current_task = None
        timer_state["active"] = False
        timer_state["start_time"] = None
    return redirect(url_for("index"))


@app.route("/api/task-update", methods=["POST"])
def task_update():
    global current_task, timer_state
    data = request.get_json()
    action = data.get("action")

    if action == "extend":
        if timer_state["active"]:
            timer_state["duration"] += 25 * 60
    elif action == "complete":
        if current_task:
            task = next((t for t in tasks if t["id"] == current_task["id"]), None)
            if task:
                task["completed"] = True
            current_task = None
            timer_state["active"] = False
            timer_state["start_time"] = None
    elif action == "stop":
        current_task = None
        timer_state["active"] = False
        timer_state["start_time"] = None

    return jsonify(
        {"status": "updated", "current_task": current_task, "timer": timer_state}
    )


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
