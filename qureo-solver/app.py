import os
import time
import secrets
import threading
from collections import OrderedDict

import requests
from curl_cffi import requests as browser_requests
from flask import Flask, jsonify, request, make_response, send_from_directory

APP_DIR = os.path.dirname(os.path.abspath(__file__))
PORTAL = "https://me-portal.qureo.education"
API = "https://me-tp.qureo.education/api/study"
ANSWER_BANK_URL = os.environ.get(
    "ANSWER_BANK_URL",
    "https://raw.githubusercontent.com/Yosef-Dev/QureoSolver/main/qureo_answers.json"
)
SESSION_COOKIE = "qureo_session"
SESSION_TTL = 6 * 60 * 60
MAX_SESSIONS = 100
HTTP_TIMEOUT = (10, 35)

app = Flask(__name__, static_folder="public")
sessions = OrderedDict()
sessions_lock = threading.RLock()
answer_bank = {}
answer_bank_loaded_at = 0
answer_bank_error = None


def load_answer_bank(force=False):
    global answer_bank, answer_bank_loaded_at, answer_bank_error
    if answer_bank and not force and time.time() - answer_bank_loaded_at < 1800:
        return answer_bank
    try:
        response = requests.get(ANSWER_BANK_URL, timeout=HTTP_TIMEOUT)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Answer bank format is not an object")
        normalized = {}
        for chapter_id, questions in payload.items():
            if isinstance(questions, dict):
                normalized[str(chapter_id)] = {
                    str(question_id): value
                    for question_id, value in questions.items()
                    if isinstance(value, list) and len(value) == 2
                }
        answer_bank = normalized
        answer_bank_loaded_at = time.time()
        answer_bank_error = None
    except Exception as exc:
        answer_bank_error = type(exc).__name__
        if not answer_bank:
            answer_bank = {}
    return answer_bank


def safe_json(response):
    try:
        return response.json()
    except Exception:
        return None


def get_session():
    token = request.cookies.get(SESSION_COOKIE, "")
    if not token:
        return None
    now = time.time()
    with sessions_lock:
        item = sessions.get(token)
        if not item:
            return None
        if now - item["created_at"] > SESSION_TTL:
            sessions.pop(token, None)
            return None
        sessions.move_to_end(token)
        return item


def set_session_cookie(response, token):
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_TTL,
        httponly=True,
        secure=True,
        samesite="Lax",
        path="/"
    )
    return response


def q_get(session, path):
    response = session.get(API + path, timeout=HTTP_TIMEOUT)
    response.raise_for_status()
    return safe_json(response)


def q_put(session, path, payload=None):
    response = session.put(API + path, json=payload or {}, timeout=HTTP_TIMEOUT)
    if not response.ok:
        raise RuntimeError("QUREO rejected a request (HTTP %s)" % response.status_code)
    return safe_json(response)


def get_course_data(session, available_course):
    content_id = available_course.get("content_id")
    if not content_id:
        return None
    course_data = q_get(session, "/courses/%s" % content_id) or {}
    course = course_data.get("course") or {}
    basic_section = course_data.get("basic_section") or {}
    section_id = basic_section.get("id")
    if not section_id:
        return None
    section_data = q_get(session, "/sections/%s" % section_id) or {}
    chapters = section_data.get("chapters") or []
    progress_rows = q_get(session, "/students/sections/%s/chapters" % section_id) or []
    progress = {row.get("chapter_id"): row for row in progress_rows if isinstance(row, dict)}
    result_chapters = []
    for chapter in chapters:
        chapter_id = chapter.get("id")
        p = progress.get(chapter_id) or {}
        status = "completed" if p.get("completed_at") else "incomplete" if p else "missing"
        q_count = int(chapter.get("question_count") or 0)
        bank = load_answer_bank().get(str(chapter_id), {})
        covered = 0
        for question_id in bank:
            covered += 1
        result_chapters.append({
            "id": chapter_id,
            "seq": chapter.get("seq"),
            "name": chapter.get("name"),
            "question_count": q_count,
            "test_type": chapter.get("test_type") or "review",
            "status": status,
            "answer_count": covered,
            "bank_coverage": round(min(100, covered / q_count * 100), 1) if q_count else 0
        })
    return {
        "content_id": content_id,
        "name": course.get("name") or available_course.get("name") or str(content_id),
        "course_id": course.get("id"),
        "section_id": section_id,
        "total_chapters": len(chapters),
        "completed_chapters": sum(1 for c in result_chapters if c["status"] == "completed"),
        "incomplete_chapters": sum(1 for c in result_chapters if c["status"] == "incomplete"),
        "chapters": result_chapters
    }


def safe_upstream_detail(response):
    """Return a short, redacted upstream diagnostic without cookies or tokens."""
    content_type = response.headers.get("Content-Type", "unknown").split(";")[0]
    sample = (response.text or "").replace("\\r", " ").replace("\\n", " ").strip()[:180]
    for marker in ("access_token", "refresh_token", "password", "authorization", "cookie"):
        lower = sample.lower()
        pos = lower.find(marker)
        if pos >= 0:
            sample = sample[:pos] + "[redacted]"
            break

    # These response headers help distinguish an application-level 403 from
    # a CDN/WAF edge denial. Never include Set-Cookie or request credentials.
    edge = []
    for key in ("Server", "Via", "X-Cache", "X-Amz-Cf-Pop", "CF-Ray"):
        value = response.headers.get(key)
        if value:
            edge.append("%s=%s" % (key, value[:100]))
    details = " · ".join(edge)
    base = "HTTP %s · %s" % (response.status_code, content_type)
    if details:
        base += " · " + details
    return base + " · " + (sample or "empty response")

def fetch_account(session, student_id, password):
    # Start with a real portal page visit so QUREO can establish any
    # preliminary cookies required by its login flow.
    try:
        session.get(
            PORTAL + "/login",
            headers={
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "ar-EG,ar;q=0.9,en;q=0.8",
                "Upgrade-Insecure-Requests": "1"
            },
            timeout=HTTP_TIMEOUT
        )
    except Exception:
        pass

    # Match a normal browser navigation: the portal may complete SSO by
    # redirecting to the learning host and setting cookies along the way.
    login = session.post(
        PORTAL + "/oauth2/password-login",
        json={"student_id": student_id, "password": password},
        headers={
            "Origin": PORTAL,
            "Referer": PORTAL + "/login",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "ar-EG,ar;q=0.9,en;q=0.8",
            "Content-Type": "application/json"
        },
        allow_redirects=True,
        timeout=HTTP_TIMEOUT
    )
    if login.status_code in (401, 403):
        # A 403 can be generated by an edge security layer, not just bad
        # credentials. Preserve safe response metadata for accurate diagnosis.
        raise ValueError("بوابة QUREO رفضت طلب تسجيل الدخول: " + safe_upstream_detail(login))
    if login.status_code not in (200, 201, 202, 204):
        raise ValueError("بوابة QUREO رفضت طلب تسجيل الدخول: " + safe_upstream_detail(login))

    # QUREO's learning host may need to be visited once before its study API
    # session is initialized. The portal /userinfo route can return the SPA
    # HTML shell, so it is not used as the authoritative login check.
    try:
        session.get(
            "https://me-tp.qureo.education/?content_id=javascript_ar",
            headers={"Referer": PORTAL + "/"},
            timeout=HTTP_TIMEOUT
        )
    except Exception:
        pass

    student_url = API + "/students/me"
    student = session.get(
        student_url,
        headers={"Accept": "application/json", "Referer": "https://me-tp.qureo.education/"},
        timeout=HTTP_TIMEOUT
    )
    student_data = safe_json(student)
    student_is_json = (
        student.status_code == 200
        and isinstance(student_data, dict)
        and "json" in student.headers.get("Content-Type", "").lower()
    )

    if not student_is_json:
        # Some QUREO sessions are established through the refresh hand-off
        # from the learning host. Follow that flow once, then re-check /me.
        try:
            session.get(
                "https://me-tp.qureo.education/oauth2/refresh",
                params={
                    "redirect_url": "/api/study/students/me",
                    "fallback_url": "https://me-tp.qureo.education/login"
                },
                headers={"Referer": "https://me-tp.qureo.education/"},
                allow_redirects=True,
                timeout=HTTP_TIMEOUT
            )
        except Exception:
            pass
        student = session.get(
            student_url,
            headers={"Accept": "application/json", "Referer": "https://me-tp.qureo.education/"},
            timeout=HTTP_TIMEOUT
        )
        student_data = safe_json(student)
        student_is_json = (
            student.status_code == 200
            and isinstance(student_data, dict)
            and "json" in student.headers.get("Content-Type", "").lower()
        )

    if not student_is_json:
        raise ValueError(
            "تم إرسال تسجيل الدخول لكن QUREO لم يؤكد جلسة الطالب عبر واجهة البيانات: "
            + safe_upstream_detail(student)
        )

    # User profile is optional; on some portal versions this URL returns the
    # frontend HTML shell even though the learning API session is valid.
    user_response = session.get(
        PORTAL + "/oauth2/userinfo",
        headers={"Accept": "application/json"},
        allow_redirects=False,
        timeout=HTTP_TIMEOUT
    )
    user = safe_json(user_response) if user_response.status_code == 200 else None
    if isinstance(user, dict) and isinstance(user.get("data"), dict):
        user = user["data"]
    if isinstance(user, dict) and isinstance(user.get("user"), dict):
        user = user["user"]
    if not isinstance(user, dict):
        user = {}

    available_courses = user.get("available_courses")
    if not isinstance(available_courses, list):
        available_courses = student_data.get("available_courses", [])
    if not isinstance(available_courses, list):
        available_courses = []

    courses, errors = [], []
    for available in available_courses:
        if not isinstance(available, dict):
            continue
        try:
            course = get_course_data(session, available)
            if course:
                courses.append(course)
        except Exception:
            errors.append({"content_id": available.get("content_id"), "error": "تعذر تحميل بيانات هذا المسار"})

    safe_user = {
        k: v for k, v in user.items()
        if k not in ("access_token", "refresh_token", "password", "authorization")
    }
    return {
        "student": student_data,
        "user": safe_user,
        "courses": courses,
        "course_errors": errors
    }

def solve_chapter(session_item, chapter_id):
    session = session_item["http"]
    chapter = None
    for course in session_item["account"].get("courses", []):
        for item in course.get("chapters", []):
            if str(item.get("id")) == str(chapter_id):
                chapter = item
                break
    if not chapter:
        raise ValueError("الفصل غير موجود ضمن حساب QUREO الحالي.")
    questions = q_get(session, "/chapters/%s/test" % chapter_id) or []
    if isinstance(questions, dict):
        questions = questions.get("questions") or []
    if not isinstance(questions, list) or not questions:
        return {"success": False, "error": "لم تصل أسئلة الفصل من المنصة."}

    bank = load_answer_bank().get(str(chapter_id), {})
    prepared = []
    missing = []
    for item in questions:
        question = item.get("question") if isinstance(item, dict) else None
        qid = str((question or {}).get("id") or "")
        if not qid:
            missing.append("unknown")
            continue
        stored = bank.get(qid)
        choices = item.get("choices") or []
        if not stored:
            missing.append(qid)
            continue
        kind, value = stored[0], stored[1]
        if choices:
            valid_ids = {str(choice.get("id")) for choice in choices}
            if kind != "choice" or str(value) not in valid_ids:
                missing.append(qid)
                continue
            prepared.append((qid, "choice", {"choice_id": value}))
        else:
            if kind != "description" or not isinstance(value, str) or not value.strip():
                missing.append(qid)
                continue
            prepared.append((qid, "description", {"answer_code": value}))

    if missing:
        return {
            "success": False,
            "blocked": True,
            "message": "لم يبدأ الحل لأن بنك الإجابات لا يغطي كل الأسئلة أو لا يطابق أنواعها. لم يتم إرسال إجابات تخمينية.",
            "total_questions": len(questions),
            "matched_questions": len(prepared),
            "missing_question_ids": missing[:30]
        }

    test_type = chapter.get("test_type") if chapter.get("test_type") in ("test", "review") else "review"
    base = "test-questions" if test_type == "test" else "review-questions"
    result_path = "/students/chapters/%s/%s/result" % (chapter_id, test_type)

    q_put(session, "/students/chapters/%s/test" % chapter_id)
    for qid, kind, payload in prepared:
        q_put(session, "/students/%s/%s/answer/%s" % (base, qid, kind), payload)

    result = q_get(session, result_path) or {}
    if isinstance(result.get("result"), dict):
        result = result["result"]
    correct = result.get("correct_count")
    return {
        "success": True,
        "chapter_id": chapter_id,
        "total_questions": len(questions),
        "submitted_questions": len(prepared),
        "correct_count": correct,
        "test_type": test_type,
        "message": "تم إرسال الإجابات المطابقة لبنك الحلول."
    }



agent_lock = threading.RLock()


def run_agent(session_item):
    state = session_item.get("agent")
    if not state:
        return
    try:
        chapters = []
        for course in session_item["account"].get("courses", []):
            for chapter in course.get("chapters", []):
                if chapter.get("status") != "completed":
                    chapters.append((chapter, course.get("name", "مسار")))
        with agent_lock:
            state["total"] = len(chapters)
        for chapter, course_name in chapters:
            with agent_lock:
                if state.get("stop_requested"):
                    state["status"] = "stopped"
                    break
            chapter_id = str(chapter.get("id") or "")
            coverage = float(chapter.get("bank_coverage") or 0)
            if not chapter_id or coverage < 100:
                result = {"chapter_id": chapter_id, "chapter": chapter.get("name") or "فصل", "course": course_name, "status": "skipped", "message": "تم التخطي: بنك الإجابات لا يغطي كل الأسئلة."}
            else:
                try:
                    solved = solve_chapter(session_item, chapter_id)
                    if solved.get("success"):
                        chapter["status"] = "completed"
                        result = {"chapter_id": chapter_id, "chapter": chapter.get("name") or "فصل", "course": course_name, "status": "submitted", "message": solved.get("message", "تم إرسال الإجابات المطابقة."), "submitted_questions": solved.get("submitted_questions", 0), "total_questions": solved.get("total_questions", 0), "correct_count": solved.get("correct_count")}
                    else:
                        result = {"chapter_id": chapter_id, "chapter": chapter.get("name") or "فصل", "course": course_name, "status": "skipped", "message": solved.get("message") or solved.get("error") or "لم يتم إرسال إجابات."}
                except Exception:
                    result = {"chapter_id": chapter_id, "chapter": chapter.get("name") or "فصل", "course": course_name, "status": "error", "message": "حدث خطأ في هذا الفصل؛ انتقل الوكيل للفصل التالي."}
            with agent_lock:
                state["results"].append(result)
                state["processed"] += 1
                if result["status"] == "submitted":
                    state["success_count"] += 1
                else:
                    state["skipped_count"] += 1
        else:
            with agent_lock:
                state["status"] = "completed"
    except Exception:
        with agent_lock:
            state["status"] = "error"
            state["error"] = "تعذر إكمال تشغيل الوكيل."
    finally:
        with agent_lock:
            if state.get("status") == "running":
                state["status"] = "completed"


def public_agent_state(session_item):
    state = session_item.get("agent") or {}
    with agent_lock:
        return {"status": state.get("status", "idle"), "total": state.get("total", 0), "processed": state.get("processed", 0), "success_count": state.get("success_count", 0), "skipped_count": state.get("skipped_count", 0), "results": list(state.get("results", [])), "error": state.get("error")}


@app.post("/api/qureo/agent/start")
def agent_start():
    item = get_session()
    if not item:
        return jsonify({"success": False, "error": "سجّل الدخول أولًا."}), 401
    current = item.get("agent")
    if current and current.get("status") == "running":
        return jsonify({"success": True, "agent": public_agent_state(item)})
    item["agent"] = {"status": "running", "total": 0, "processed": 0, "success_count": 0, "skipped_count": 0, "results": [], "stop_requested": False}
    threading.Thread(target=run_agent, args=(item,), daemon=True).start()
    return jsonify({"success": True, "agent": public_agent_state(item)})


@app.get("/api/qureo/agent/status")
def agent_status():
    item = get_session()
    if not item:
        return jsonify({"success": False, "error": "انتهت الجلسة. سجّل الدخول مرة أخرى."}), 401
    return jsonify({"success": True, "agent": public_agent_state(item)})


@app.post("/api/qureo/agent/stop")
def agent_stop():
    item = get_session()
    if not item:
        return jsonify({"success": False, "error": "انتهت الجلسة. سجّل الدخول مرة أخرى."}), 401
    state = item.get("agent")
    if state and state.get("status") == "running":
        with agent_lock:
            state["stop_requested"] = True
    return jsonify({"success": True, "agent": public_agent_state(item)})


@app.get("/")
def home():
    return send_from_directory("public", "index.html")


@app.get("/api/health")
def health():
    bank = load_answer_bank()
    return jsonify({
        "ok": True,
        "app": "QureoSolver",
        "portal": PORTAL + "/login",
        "answer_bank_chapters": len(bank),
        "answer_bank_loaded": bool(bank),
        "answer_bank_error": answer_bank_error
    })


@app.post("/api/qureo/connect")
def connect():
    body = request.get_json(silent=True) or {}
    student_id = str(body.get("student_id") or "").strip()
    password = str(body.get("password") or "")
    grade = str(body.get("grade") or "first")
    school_type = str(body.get("school_type") or "government")
    if grade not in ("first", "second"):
        return jsonify({"success": False, "error": "اختر الصف الدراسي الصحيح."}), 400
    if school_type not in ("government", "languages", "private", "technical", "bakaloria"):
        return jsonify({"success": False, "error": "اختر نوع التعليم الصحيح."}), 400
    if not student_id or not password:
        return jsonify({"success": False, "error": "أدخل كود الطالب وكلمة المرور."}), 400

    http = browser_requests.Session(impersonate="chrome")
    http.headers.update({
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json",
        "Referer": PORTAL + "/login"
    })
    try:
        account = fetch_account(http, student_id, password)
        account["student_profile"] = {
            "grade": grade,
            "school_type": school_type
        }
    except Exception as exc:
        http.close()
        message = str(exc) if isinstance(exc, ValueError) else "تعذر الاتصال بمنصة QUREO. حاول مرة أخرى."
        return jsonify({"success": False, "error": message}), 401
    token = secrets.token_urlsafe(32)
    with sessions_lock:
        sessions[token] = {"http": http, "account": account, "created_at": time.time()}
        while len(sessions) > MAX_SESSIONS:
            _, old = sessions.popitem(last=False)
            try:
                old["http"].close()
            except Exception:
                pass
    response = make_response(jsonify({"success": True, "authenticated": True, "user": account}))
    return set_session_cookie(response, token)


@app.get("/api/qureo/me")
def me():
    item = get_session()
    if not item:
        return jsonify({"success": False, "error": "سجّل الدخول أولًا."}), 401
    return jsonify({"success": True, "user": item["account"]})


@app.post("/api/qureo/disconnect")
def disconnect():
    token = request.cookies.get(SESSION_COOKIE, "")
    with sessions_lock:
        item = sessions.pop(token, None)
    if item:
        item["http"].close()
    response = make_response(jsonify({"success": True}))
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@app.post("/api/qureo/solve")
def solve():
    item = get_session()
    if not item:
        return jsonify({"success": False, "error": "انتهت الجلسة. سجّل الدخول مرة أخرى."}), 401
    body = request.get_json(silent=True) or {}
    chapter_id = str(body.get("chapter_id") or "").strip()
    if not chapter_id:
        return jsonify({"success": False, "error": "معرّف الفصل مطلوب."}), 400
    try:
        result = solve_chapter(item, chapter_id)
        status = 200 if result.get("success") else 409
        return jsonify(result), status
    except Exception:
        return jsonify({"success": False, "error": "حدث خطأ أثناء حل الفصل. لم يتم تسجيل بيانات الدخول."}), 502


if __name__ == "__main__":
    load_answer_bank(force=True)
    port = int(os.environ.get("PORT", "8080"))
    app.run(host="0.0.0.0", port=port, threaded=True)
