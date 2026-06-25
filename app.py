from datetime import datetime
from functools import wraps
from pathlib import Path
import json
import os
import re
import uuid

from flask import abort, jsonify, redirect, render_template, request, session, url_for
from flask import Flask
from werkzeug.security import check_password_hash, generate_password_hash


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
TESTS_FILE = DATA_DIR / "tests.json"
RESULTS_FILE = DATA_DIR / "results.json"
USERS_FILE = DATA_DIR / "users.json"

TEACHER_INVITE_CODE = os.environ.get("TEACHER_INVITE_CODE", "TEACHER2026")
DEFAULT_TEACHER_USERNAME = "teacher"
DEFAULT_TEACHER_PASSWORD = "Teacher123!"

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "coursework-testing-app-secret")


def read_json(path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_tests():
    return read_json(TESTS_FILE, [])


def save_tests(tests):
    write_json(TESTS_FILE, tests)


def load_results():
    return read_json(RESULTS_FILE, [])


def save_results(results):
    write_json(RESULTS_FILE, results)


def save_users(users):
    write_json(USERS_FILE, users)


def load_users():
    users = read_json(USERS_FILE, [])
    if users:
        return users

    users = [
        {
            "id": uuid.uuid4().hex,
            "username": DEFAULT_TEACHER_USERNAME,
            "password_hash": generate_password_hash(DEFAULT_TEACHER_PASSWORD),
            "full_name": "Преподаватель",
            "group": "",
            "role": "teacher",
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }
    ]
    save_users(users)
    return users


def normalize_username(username):
    return (username or "").strip().lower()


def normalize_name(name):
    return " ".join((name or "").strip().lower().split())


def find_user_by_id(user_id):
    return next((user for user in load_users() if user["id"] == user_id), None)


def find_user_by_username(username):
    username_key = normalize_username(username)
    return next((user for user in load_users() if normalize_username(user["username"]) == username_key), None)


def current_user():
    user_id = session.get("user_id")
    return find_user_by_id(user_id) if user_id else None


@app.context_processor
def inject_current_user():
    return {"current_user": current_user()}


def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if not current_user():
            return redirect(url_for("login_page", next=request.path))
        return view(*args, **kwargs)

    return wrapped_view


def teacher_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        user = current_user()
        if not user:
            return redirect(url_for("login_page", next=request.path))
        if user["role"] != "teacher":
            abort(403)
        return view(*args, **kwargs)

    return wrapped_view


def safe_next_url(default_endpoint):
    next_url = request.values.get("next", "")
    if next_url.startswith("/") and not next_url.startswith("//"):
        return next_url
    return url_for(default_endpoint)


def find_test(test_id):
    return next((test for test in load_tests() if test["id"] == test_id), None)


def find_test_index(tests, test_id):
    return next((index for index, test in enumerate(tests) if test["id"] == test_id), None)


def find_question(test, question_id):
    return next((question for question in test["questions"] if question["id"] == question_id), None)


def make_slug(text):
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return slug or "test"


def read_positive_int(value, default):
    try:
        number = int(value or default)
    except ValueError:
        number = default
    return max(1, number)


def read_correct_index(value):
    try:
        correct_index = int(value or 0)
    except ValueError:
        correct_index = 0
    return min(max(correct_index, 0), 3)


def build_question_from_form(question_id=None):
    return {
        "id": question_id or uuid.uuid4().hex[:8],
        "text": (request.form.get("question") or "").strip(),
        "options": [
            (request.form.get("option_1") or "").strip(),
            (request.form.get("option_2") or "").strip(),
            (request.form.get("option_3") or "").strip(),
            (request.form.get("option_4") or "").strip(),
        ],
        "correct": read_correct_index(request.form.get("correct")),
    }


def question_is_valid(question):
    return bool(question["text"] and all(question["options"]))


def can_view_result(user, result):
    if user["role"] == "teacher":
        return True
    if result.get("user_id") == user["id"]:
        return True
    return normalize_name(result.get("student_name")) == normalize_name(user.get("full_name"))


def collect_student_stats(user, results):
    student_results = [
        result for result in results
        if can_view_result(user, result)
    ]
    attempts = len(student_results)
    return {
        "results": student_results,
        "stats": {
            "attempts": attempts,
            "avg_score": round(sum(result["percent"] for result in student_results) / attempts) if attempts else 0,
            "best_score": max((result["percent"] for result in student_results), default=0),
            "completed_tests": len({result["test_id"] for result in student_results}),
        },
    }


@app.errorhandler(403)
def forbidden_page(error):
    return render_template("forbidden.html"), 403


@app.route("/")
def index():
    tests = load_tests()
    recent_results = sorted(load_results(), key=lambda item: item["created_at"], reverse=True)[:6]
    questions_count = sum(len(test["questions"]) for test in tests)
    avg_duration = round(sum(test["duration"] for test in tests) / len(tests)) if tests else 0
    categories = sorted({test.get("category", "Общий") for test in tests})
    stats = {
        "tests_count": len(tests),
        "questions_count": questions_count,
        "avg_duration": avg_duration,
        "categories_count": len(categories),
    }
    return render_template(
        "index.html",
        tests=tests,
        recent_results=recent_results,
        stats=stats,
        categories=categories,
    )


@app.route("/auth/login", methods=["GET", "POST"])
def login_page():
    if current_user():
        return redirect(url_for("cabinet_page"))

    message = ""
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        user = find_user_by_username(username)

        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            return redirect(safe_next_url("cabinet_page"))

        message = "Неверный логин или пароль."

    return render_template("login.html", message=message, next_url=request.values.get("next", ""))


@app.route("/auth/register", methods=["GET", "POST"])
def register_page():
    if current_user():
        return redirect(url_for("cabinet_page"))

    message = ""
    if request.method == "POST":
        username = normalize_username(request.form.get("username"))
        full_name = (request.form.get("full_name") or "").strip()
        group = (request.form.get("group") or "").strip()
        role = request.form.get("role") or "student"
        password = request.form.get("password") or ""
        password_confirm = request.form.get("password_confirm") or ""
        teacher_code = (request.form.get("teacher_code") or "").strip()

        if role not in {"student", "teacher"}:
            message = "Выберите корректную роль."
        elif len(username) < 3:
            message = "Логин должен содержать минимум 3 символа."
        elif not full_name:
            message = "Укажите ФИО."
        elif len(password) < 6:
            message = "Пароль должен содержать минимум 6 символов."
        elif password != password_confirm:
            message = "Пароли не совпадают."
        elif find_user_by_username(username):
            message = "Пользователь с таким логином уже существует."
        elif role == "teacher" and teacher_code != TEACHER_INVITE_CODE:
            message = "Неверный код регистрации преподавателя."
        else:
            users = load_users()
            user = {
                "id": uuid.uuid4().hex,
                "username": username,
                "password_hash": generate_password_hash(password),
                "full_name": full_name,
                "group": group,
                "role": role,
                "created_at": datetime.now().isoformat(timespec="seconds"),
            }
            users.append(user)
            save_users(users)
            session.clear()
            session["user_id"] = user["id"]
            return redirect(url_for("cabinet_page"))

    return render_template("register.html", message=message)


@app.post("/auth/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/test/<test_id>")
@login_required
def test_page(test_id):
    test = find_test(test_id)
    if not test:
        abort(404)
    user = current_user()
    return render_template("test.html", test=test, student_name=user["full_name"])


@app.post("/test/<test_id>/submit")
@login_required
def submit_test(test_id):
    test = find_test(test_id)
    if not test:
        abort(404)

    user = current_user()
    payload = request.get_json(silent=True) or {}
    student_name = user["full_name"]
    answers = payload.get("answers") or {}

    total = len(test["questions"])
    correct_count = 0
    detailed_answers = []

    for question in test["questions"]:
        question_id = question["id"]
        selected = answers.get(question_id)
        is_correct = selected == question["correct"]
        selected_text = question["options"][selected] if isinstance(selected, int) and 0 <= selected < len(question["options"]) else "Ответ не выбран"
        correct_text = question["options"][question["correct"]]
        if is_correct:
            correct_count += 1
        detailed_answers.append(
            {
                "question": question["text"],
                "selected": selected,
                "selected_text": selected_text,
                "correct": question["correct"],
                "correct_text": correct_text,
                "is_correct": is_correct,
            }
        )

    percent = round((correct_count / total) * 100) if total else 0
    result = {
        "id": uuid.uuid4().hex[:10],
        "user_id": user["id"],
        "student_name": student_name,
        "student_group": user.get("group", ""),
        "test_id": test["id"],
        "test_title": test["title"],
        "total": total,
        "correct": correct_count,
        "percent": percent,
        "answers": detailed_answers,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }

    results = load_results()
    results.append(result)
    save_results(results)

    return jsonify({"redirect_url": url_for("result_page", result_id=result["id"])})


@app.route("/result/<result_id>")
@login_required
def result_page(result_id):
    result = next((item for item in load_results() if item["id"] == result_id), None)
    user = current_user()
    if not result:
        abort(404)
    if not can_view_result(user, result):
        abort(403)
    return render_template("result.html", result=result)


@app.route("/results")
@teacher_required
def results_page():
    results = sorted(load_results(), key=lambda item: item["created_at"], reverse=True)
    return render_template("results.html", results=results)


@app.route("/cabinet")
@login_required
def cabinet_page():
    user = current_user()
    results = sorted(load_results(), key=lambda item: item["created_at"], reverse=True)

    if user["role"] == "teacher":
        users = load_users()
        attempts = len(results)
        avg_score = round(sum(result["percent"] for result in results) / attempts) if attempts else 0
        stats = {
            "attempts": attempts,
            "avg_score": avg_score,
            "tests_count": len(load_tests()),
            "students_count": len([item for item in users if item["role"] == "student"]),
        }
        return render_template("cabinet.html", user=user, results=results[:10], stats=stats)

    student_data = collect_student_stats(user, results)
    return render_template(
        "cabinet.html",
        user=user,
        results=student_data["results"],
        stats=student_data["stats"],
    )


@app.route("/admin")
@teacher_required
def admin_page():
    return render_template("admin.html", tests=load_tests())


@app.post("/admin/tests")
@teacher_required
def create_test():
    title = (request.form.get("title") or "").strip()
    category = (request.form.get("category") or "Общий").strip()
    level = (request.form.get("level") or "Базовый").strip()
    description = (request.form.get("description") or "").strip()
    duration = read_positive_int(request.form.get("duration"), 20)

    if title:
        tests = load_tests()
        tests.append(
            {
                "id": f"{make_slug(title)}-{uuid.uuid4().hex[:5]}",
                "title": title,
                "category": category or "Общий",
                "level": level or "Базовый",
                "description": description,
                "duration": duration,
                "questions": [],
            }
        )
        save_tests(tests)
        message = "Тест сохранен."
    else:
        message = "Укажите название теста."

    return render_template("admin.html", tests=load_tests(), message=message)


@app.post("/admin/questions")
@teacher_required
def create_question():
    test_id = request.form.get("test_id")
    question = build_question_from_form()

    tests = load_tests()
    test = next((item for item in tests if item["id"] == test_id), None)

    if test and question_is_valid(question):
        test["questions"].append(question)
        save_tests(tests)
        message = "Вопрос добавлен."
    else:
        message = "Заполните все поля вопроса."

    return render_template("admin.html", tests=load_tests(), message=message)


@app.route("/admin/tests/<test_id>/edit")
@teacher_required
def edit_test_page(test_id):
    test = find_test(test_id)
    if not test:
        abort(404)
    return render_template("edit_test.html", test=test)


@app.post("/admin/tests/<test_id>/edit")
@teacher_required
def update_test(test_id):
    tests = load_tests()
    test_index = find_test_index(tests, test_id)
    if test_index is None:
        abort(404)

    test = tests[test_index]
    title = (request.form.get("title") or "").strip()
    if not title:
        return render_template("edit_test.html", test=test, message="Название теста обязательно.")

    test["title"] = title
    test["category"] = (request.form.get("category") or "Общий").strip() or "Общий"
    test["level"] = (request.form.get("level") or "Базовый").strip() or "Базовый"
    test["description"] = (request.form.get("description") or "").strip()
    test["duration"] = read_positive_int(request.form.get("duration"), test.get("duration", 20))
    save_tests(tests)

    return render_template("edit_test.html", test=test, message="Параметры теста обновлены.")


@app.post("/admin/tests/<test_id>/delete")
@teacher_required
def delete_test(test_id):
    tests = load_tests()
    test_index = find_test_index(tests, test_id)
    if test_index is None:
        abort(404)

    deleted_title = tests[test_index]["title"]
    tests.pop(test_index)
    save_tests(tests)
    return render_template("admin.html", tests=load_tests(), message=f"Тест «{deleted_title}» удален.")


@app.post("/admin/tests/<test_id>/questions")
@teacher_required
def add_question_to_test(test_id):
    tests = load_tests()
    test_index = find_test_index(tests, test_id)
    if test_index is None:
        abort(404)

    test = tests[test_index]
    question = build_question_from_form()
    if question_is_valid(question):
        test["questions"].append(question)
        save_tests(tests)
        message = "Вопрос добавлен."
    else:
        message = "Заполните все поля вопроса."

    return render_template("edit_test.html", test=test, message=message)


@app.post("/admin/tests/<test_id>/questions/<question_id>/edit")
@teacher_required
def update_question(test_id, question_id):
    tests = load_tests()
    test_index = find_test_index(tests, test_id)
    if test_index is None:
        abort(404)

    test = tests[test_index]
    question = find_question(test, question_id)
    if not question:
        abort(404)

    updated_question = build_question_from_form(question_id=question_id)
    if not question_is_valid(updated_question):
        return render_template("edit_test.html", test=test, message="Заполните все поля вопроса.")

    question.update(updated_question)
    save_tests(tests)
    return render_template("edit_test.html", test=test, message="Вопрос обновлен.")


@app.post("/admin/tests/<test_id>/questions/<question_id>/delete")
@teacher_required
def delete_question(test_id, question_id):
    tests = load_tests()
    test_index = find_test_index(tests, test_id)
    if test_index is None:
        abort(404)

    test = tests[test_index]
    test["questions"] = [
        question for question in test["questions"]
        if question["id"] != question_id
    ]
    save_tests(tests)
    return render_template("edit_test.html", test=test, message="Вопрос удален.")


if __name__ == "__main__":
    app.run(debug=True)
