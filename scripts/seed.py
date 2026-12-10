"""Demo data so every page has something to show. Run once:  python seed.py
Creates an admin, two trainers, several members in different membership states, plans, equipment, etc.
Demo passwords are for local testing only. Change them or delete the database before real use."""
from datetime import date, datetime, timedelta
import os
import sys

# Allow running this script directly:  python scripts/seed.py
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from app.models import (Attendance, Equipment, Exercise, MaintenanceReport, Member, Membership, Payment,
                        Plan, Trainer, User, WorkoutPlan, db)
from app.utils import apply_payment, next_code


def mk_user(name, email, role, pw, phone=""):
    u = User(name=name, email=email, role=role, phone=phone)
    u.set_password(pw)
    db.session.add(u)
    db.session.flush()
    return u


def seed():
    if User.query.first():
        print("Database already has data. Run:  python scripts/seed.py --reset  (wipes and reseeds)")
        return
    admin = mk_user("Gym Admin", "admin@gymora.com", "admin", "admin123", "9000000001")

    trainers = []
    for name, email, spec in [("Ravi Kumar", "ravi@gymora.com", "Strength training"),
                              ("Anita Sharma", "anita@gymora.com", "Yoga and mobility")]:
        u = mk_user(name, email, "trainer", "trainer123", "98000000" + str(len(trainers) + 10))
        t = Trainer(user_id=u.id, code=next_code("FT-T", Trainer), specialization=spec, availability="Mon-Sat 6am-12pm")
        db.session.add(t)
        db.session.flush()
        trainers.append(t)

    plans = [Plan(name="Monthly", duration_days=30, price=1500, description="Perfect to get started.", features="Gym floor access\nLocker room"),
             Plan(name="Quarterly", duration_days=90, price=4000, description="Best value for regulars.", features="Gym floor access\nLocker room\nOne trainer session"),
             Plan(name="Annual", duration_days=365, price=12000, description="Commit for the year.", features="Everything in Quarterly\nMonthly body check\nGuest passes")]
    db.session.add_all(plans)
    db.session.flush()

    today = date.today()
    # (name, email, trainer idx, plan idx, days ago membership started or None)
    specs = [("Arjun Mehta", "member@gymora.com", 0, 0, 5),      # active
             ("Priya Nair", "priya@gymora.com", 0, 0, 25),       # expiring soon
             ("Karthik S", "karthik@gymora.com", 1, 0, 45),      # expired
             ("Divya R", "divya@gymora.com", 1, 1, 10),          # active
             ("Mohan Lal", "mohan@gymora.com", None, None, None)]  # no membership
    members = []
    for i, (name, email, ti, pi, ago) in enumerate(specs):
        u = mk_user(name, email, "member", "member123", f"970000000{i}")
        m = Member(user_id=u.id, code=next_code("FT-M", Member), join_date=today - timedelta(days=(ago or 3) + 20),
                   trainer_id=trainers[ti].id if ti is not None else None,
                   trainer_assigned_at=today - timedelta(days=(ago or 3)) if ti is not None else None)
        db.session.add(m)
        db.session.flush()
        if pi is not None:
            plan = plans[pi]
            start = today - timedelta(days=ago)
            pay = Payment(member_id=m.id, plan_id=plan.id, amount=plan.price, method="UPI", reference=f"UPI{1000 + i}",
                          status="PAID", paid_at=datetime.combine(start, datetime.min.time()) + timedelta(hours=11),
                          verified_by_id=admin.id, applied=True)
            db.session.add(pay)
            db.session.flush()
            db.session.add(Membership(member_id=m.id, plan_id=plan.id, payment_id=pay.id, start_date=start,
                                      end_date=start + timedelta(days=plan.duration_days - 1)))
        members.append(m)

    # a renewal waiting for the admin to verify
    db.session.add(Payment(member_id=members[1].id, plan_id=plans[0].id, amount=plans[0].price, method="UPI", reference="UPI-PENDING-77"))

    for m in members[:2] + members[3:4]:
        for d in range(1, 6):
            e = datetime.combine(today - timedelta(days=d), datetime.min.time()) + timedelta(hours=7, minutes=m.id)
            db.session.add(Attendance(member_id=m.id, entry_time=e, exit_time=e + timedelta(hours=1, minutes=10)))

    eq = [Equipment(code=next_code("EQ-", Equipment) if False else f"EQ-{i + 1:04d}", name=n, category=c, location=l, last_maintenance=today - timedelta(days=30 * (i + 1)))
          for i, (n, c, l) in enumerate([("Treadmill 1", "Cardio", "Floor 1"), ("Leg Press", "Strength", "Floor 1"),
                                         ("Rowing Machine", "Cardio", "Floor 2"), ("Dumbbell Set", "Free weights", "Floor 2")])]
    db.session.add_all(eq)
    db.session.flush()
    db.session.add(MaintenanceReport(equipment_id=eq[0].id, title="Belt slipping", description="Belt slips at speeds above 10 km/h.",
                                     priority="HIGH", reported_by_id=members[0].user_id))
    eq[0].availability = "UNDER_REPAIR"
    db.session.add(MaintenanceReport(equipment_id=eq[2].id, title="Seat wobble", priority="LOW", status="FIXED",
                                     reported_by_id=admin.id, resolved_at=datetime.now(), resolution_notes="Tightened the seat rail bolts."))

    wp = WorkoutPlan(name="Strength Foundations", member_id=members[0].id, trainer_id=trainers[0].id, description="Full-body strength base.",
                     start_date=today - timedelta(days=5), end_date=today + timedelta(days=25), difficulty="BEGINNER", schedule="Mon,Wed,Fri")
    db.session.add(wp)
    db.session.flush()
    db.session.add_all([Exercise(plan_id=wp.id, name="Barbell squat", muscle="Legs", sets=4, reps=8, rest_sec=90, day="Mon",
                                 instructions="Keep your chest up and knees tracking over toes.", completed_at=datetime.now() - timedelta(days=2)),
                        Exercise(plan_id=wp.id, name="Bench press", muscle="Chest", sets=3, reps=10, rest_sec=90, day="Wed"),
                        Exercise(plan_id=wp.id, name="Plank", muscle="Core", sets=3, duration_min=1, rest_sec=45, day="Fri")])
    db.session.commit()
    print("Seeded. Logins:\n  admin@gymora.com / admin123\n  ravi@gymora.com / trainer123\n  member@gymora.com / member123")


if __name__ == "__main__":
    reset = "--reset" in sys.argv or "--fresh" in sys.argv
    with create_app().app_context():
        if reset:
            db.drop_all()
            db.create_all()
        seed()
