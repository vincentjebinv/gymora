from datetime import date

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from ..models import Exercise, Member, WorkoutPlan, db
from ..core import profile_page
from ..utils import (DAYS, act, actions, badge, create_report, field, fmt_d, fmt_dt, form_values,
                     link, notify, paginate, parse_date, progress, role_required)

bp = Blueprint("trainer", __name__, url_prefix="/trainer")
trainer_only = role_required("trainer")

DIFFICULTY = [("BEGINNER", "Beginner"), ("INTERMEDIATE", "Intermediate"), ("ADVANCED", "Advanced")]


def _me():
    return current_user.trainer or abort(403)


def _my_member(mid):
    """Trainers can only touch members assigned to them."""
    return Member.query.filter_by(id=mid, trainer_id=_me().id).first() or abort(403)


def _my_plan(wid):
    return WorkoutPlan.query.filter_by(id=wid, trainer_id=_me().id).first() or abort(404)


def workout_context(w, can_edit, can_mark):
    groups = []
    for d in DAYS + ["Any"]:
        ex = [e for e in w.exercises if (e.day or "Any") == d]
        if ex:
            groups.append((d, ex))
    return dict(plan=w, groups=groups, can_edit=can_edit, can_mark=can_mark, days=DAYS + ["Any"])


# =============================== dashboard ===============================
@bp.route("/dashboard")
@trainer_only
def dashboard():
    t = _me()
    plans = WorkoutPlan.query.filter_by(trainer_id=t.id).all()
    done = sum(p.done for p in plans)
    total = sum(p.total for p in plans)
    stats = [("Assigned Members", len(t.members), "bi-people", ""),
             ("Active Workout Plans", sum(1 for p in plans if p.is_active), "bi-journal-text", ""),
             ("Completed Workouts", done, "bi-check2-circle", "success"),
             ("Pending Workouts", total - done, "bi-hourglass-split", "warning")]
    recent = sorted([(e, p) for p in plans for e in p.exercises if e.completed_at],
                    key=lambda x: x[0].completed_at, reverse=True)[:6]
    return render_template("trainer/dashboard.html", page_title="Dashboard", stats=stats, members=t.members[:6],
                           recent=recent, plans=[p for p in plans if p.is_active][:6])


@bp.route("/api/dashboard")
@trainer_only
def api_dashboard():
    plans = WorkoutPlan.query.filter_by(trainer_id=_me().id).all()
    done = sum(p.done for p in plans)
    total = sum(p.total for p in plans)
    return jsonify(completion={"labels": ["Completed", "Pending"], "datasets": [{"label": "Exercises", "data": [done, total - done]}]})


# =============================== members ===============================
@bp.route("/members")
@trainer_only
def members():
    t = _me()
    q = request.args.get("q", "").strip().lower()
    items = [m for m in t.members if not q or q in f"{m.user.name} {m.code}".lower()]
    page = paginate(items)
    rows = []
    for m in page.items:
        plans = sorted(m.workout_plans, key=lambda p: p.id, reverse=True)
        plan = next((p for p in plans if p.trainer_id == t.id and p.is_active), None)
        rows.append([m.code, m.user.name, badge(m.status), fmt_d(m.trainer_assigned_at),
                     link(plan.name, url_for("trainer.workout_detail", wid=plan.id)) if plan else "No plan yet",
                     progress(plan.progress) if plan else "—",
                     actions(act("Assign workout", url_for("trainer.assign_workout", member=m.id)))])
    return render_template("page_table.html", page_title="My Members", page=page, rows=rows,
                           columns=["Member ID", "Member Name", "Membership Status", "Assigned Date", "Workout Plan", "Progress", "Actions"],
                           filters=[dict(name="q", label="Search my members", type="search", options=[], value=request.args.get("q", ""))],
                           empty=("No members assigned", "Ask an administrator to assign members to you."))


# =============================== workout plans ===============================
@bp.route("/workout-plans")
@trainer_only
def workout_plans():
    t = _me()
    items = sorted(WorkoutPlan.query.filter_by(trainer_id=t.id).all(), key=lambda p: p.id, reverse=True)
    page = paginate(items)
    rows = [[link(p.name, url_for("trainer.workout_detail", wid=p.id)), p.member.user.name, p.difficulty.title(),
             f"{fmt_d(p.start_date)} – {fmt_d(p.end_date)}", p.schedule or "—", badge("ACTIVE" if p.is_active else "EXPIRED"),
             progress(p.progress), actions(act("Open", url_for("trainer.workout_detail", wid=p.id)),
                                           act("Edit", url_for("trainer.workout_edit", wid=p.id)))] for p in page.items]
    return render_template("page_table.html", page_title="Workout Plans", page=page, rows=rows,
                           columns=["Plan", "Member", "Difficulty", "Period", "Schedule", "Status", "Progress", "Actions"],
                           actions=[{"label": "Assign workout", "url": url_for("trainer.assign_workout")}],
                           empty=("No workout plans yet", "Create a plan for one of your members."))


def _plan_fields(t):
    return [field("name", "Workout plan name", required=True),
            field("member_id", "Assigned member", "select", required=True,
                  options=[("", "Select a member…")] + [(m.id, f"{m.user.name} ({m.code})") for m in t.members]),
            field("description", "Description", "textarea"),
            field("start_date", "Start date", "date", required=True, value=date.today().isoformat()),
            field("end_date", "End date", "date", required=True),
            field("difficulty", "Difficulty level", "select", options=DIFFICULTY),
            field("schedule", "Weekly schedule", "checkgroup", options=[(d, d) for d in DAYS], value=[])]


def _save_plan(plan, v, t, errors):
    if not v["name"]:
        errors["name"] = "Plan name is required."
    mem = Member.query.filter_by(id=int(v["member_id"]), trainer_id=t.id).first() if v["member_id"].isdigit() else None
    if not mem:
        errors["member_id"] = "Choose one of your assigned members."
    s, e = parse_date(v["start_date"]), parse_date(v["end_date"])
    if not s or not e:
        errors["end_date"] = "Enter valid start and end dates."
    elif e < s:
        errors["end_date"] = "End date must be on or after the start date."
    if not v["schedule"]:
        errors["schedule"] = "Pick at least one training day."
    if errors:
        return False
    plan.name, plan.member_id, plan.trainer_id = v["name"], mem.id, t.id
    plan.description, plan.start_date, plan.end_date = v["description"], s, e
    plan.difficulty, plan.schedule = v["difficulty"], ",".join(v["schedule"])
    return True


@bp.route("/assign-workout", methods=["GET", "POST"])
@trainer_only
def assign_workout():
    t = _me()
    fields, errors = _plan_fields(t), {}
    pre = request.args.get("member", type=int)
    if pre and request.method == "GET":
        for f in fields:
            if f["name"] == "member_id":
                f["value"] = pre
    if request.method == "POST":
        v, plan = form_values(fields), WorkoutPlan()
        if _save_plan(plan, v, t, errors):
            db.session.add(plan)
            db.session.flush()
            notify(plan.member.user_id, "New workout plan assigned", f"{t.user.name} assigned you “{plan.name}”.",
                   "workout", url_for("member.workout"))
            db.session.commit()
            flash("Workout plan created. Now add exercises.", "success")
            return redirect(url_for("trainer.workout_detail", wid=plan.id))
    return render_template("page_form.html", page_title="Assign workout", fields=fields, errors=errors,
                           submit_label="Create plan", cancel_url=url_for("trainer.workout_plans"),
                           note=None if t.members else "You have no assigned members yet.")


@bp.route("/workout-plans/<int:wid>/edit", methods=["GET", "POST"])
@trainer_only
def workout_edit(wid):
    t, plan = _me(), _my_plan(wid)
    fields, errors = _plan_fields(t), {}
    vals = {"name": plan.name, "member_id": plan.member_id, "description": plan.description or "",
            "start_date": plan.start_date.isoformat() if plan.start_date else "",
            "end_date": plan.end_date.isoformat() if plan.end_date else "", "difficulty": plan.difficulty,
            "schedule": (plan.schedule or "").split(",")}
    for f in fields:
        f["value"] = vals[f["name"]]
    if request.method == "POST":
        v = form_values(fields)
        if _save_plan(plan, v, t, errors):
            notify(plan.member.user_id, "Workout plan updated", f"“{plan.name}” was updated by your trainer.", "workout", url_for("member.workout"))
            db.session.commit()
            flash("Plan updated.", "success")
            return redirect(url_for("trainer.workout_detail", wid=plan.id))
    return render_template("page_form.html", page_title=f"Edit {plan.name}", fields=fields, errors=errors,
                           submit_label="Save changes", cancel_url=url_for("trainer.workout_detail", wid=plan.id))


@bp.route("/workout-plans/<int:wid>")
@trainer_only
def workout_detail(wid):
    plan = _my_plan(wid)
    return render_template("workout_detail.html", page_title=plan.name, back_url=url_for("trainer.workout_plans"),
                           **workout_context(plan, can_edit=True, can_mark=False))


def _int(v):
    try:
        n = int(v)
        return n if n >= 0 else None
    except (TypeError, ValueError):
        return None


@bp.post("/workout-plans/<int:wid>/exercises")
@trainer_only
def exercise_add(wid):
    plan = _my_plan(wid)
    name = request.form.get("name", "").strip()
    if not name:
        flash("Exercise name is required.", "error")
        return redirect(url_for("trainer.workout_detail", wid=wid))
    day = request.form.get("day", "Any")
    db.session.add(Exercise(plan_id=plan.id, name=name, muscle=request.form.get("muscle", "").strip(),
                            sets=_int(request.form.get("sets")), reps=_int(request.form.get("reps")),
                            duration_min=_int(request.form.get("duration_min")), rest_sec=_int(request.form.get("rest_sec")),
                            instructions=request.form.get("instructions", "").strip(), day=day if day in DAYS else "Any"))
    notify(plan.member.user_id, "Workout updated", f"“{name}” was added to {plan.name}.", "workout", url_for("member.workout"))
    db.session.commit()
    flash("Exercise added.", "success")
    return redirect(url_for("trainer.workout_detail", wid=wid))


@bp.post("/workout-plans/<int:wid>/exercises/<int:eid>/delete")
@trainer_only
def exercise_delete(wid, eid):
    plan = _my_plan(wid)
    ex = Exercise.query.filter_by(id=eid, plan_id=plan.id).first() or abort(404)
    db.session.delete(ex)
    db.session.commit()
    flash("Exercise removed.", "success")
    return redirect(url_for("trainer.workout_detail", wid=wid))


# =============================== progress ===============================
@bp.route("/progress")
@trainer_only
def progress_page():
    t = _me()
    rows = []
    for m in t.members:
        for p in WorkoutPlan.query.filter_by(member_id=m.id, trainer_id=t.id).order_by(WorkoutPlan.id.desc()):
            last = max((e.completed_at for e in p.exercises if e.completed_at), default=None)
            rows.append([m.user.name, link(p.name, url_for("trainer.workout_detail", wid=p.id)), f"{p.done} / {p.total}",
                         progress(p.progress), fmt_dt(last), badge("ACTIVE" if p.is_active else "EXPIRED")])
    page = paginate(rows)
    return render_template("page_table.html", page_title="Workout Progress", page=page, rows=page.items,
                           columns=["Member", "Plan", "Completed", "Progress", "Last Activity", "Plan Status"],
                           empty=("No progress to show", "Progress appears once members complete exercises."))


@bp.route("/profile", methods=["GET", "POST"])
@trainer_only
def profile():
    return profile_page()
