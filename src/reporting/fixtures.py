"""One small, hand-checkable dataset used by the tests AND by `manage.py seed_reporting`.
Reference date for the snapshot figures: 2026-10-15."""
from datetime import date

from stubs.models import (Application, ApplicationChoice, Booking, Borough, Offer, Residence, Student,
                          Unavailability, Unit, UnitType)


def build_dataset():
    d = {}
    # get_or_create everywhere so it can run after `seed_finance` without clashes
    d["camden"], d["greenwich"] = Borough.objects.get_or_create(name="Camden")[0], Borough.objects.get_or_create(name="Greenwich")[0]
    d["single"], d["studio"] = UnitType.objects.get_or_create(label="Single room")[0], UnitType.objects.get_or_create(label="Studio")[0]

    def residence(name, borough):
        r = Residence.objects.get_or_create(name=name)[0]
        r.borough = borough
        r.save()
        return r
    d["r1"], d["r2"] = residence("Camden Court", d["camden"]), residence("Greenwich House", d["greenwich"])
    mk = lambda code, res, typ: Unit.objects.get_or_create(code=code, defaults=dict(residence=d[res], unit_type=d[typ]))[0]
    d["u"] = {1: mk("C1", "r1", "single"), 2: mk("C2", "r1", "single"), 3: mk("C3", "r1", "studio"),
              4: mk("C4", "r1", "studio"), 5: mk("G5", "r2", "single"), 6: mk("G6", "r2", "studio")}
    stu = lambda n: Student.objects.get_or_create(email=f"{n.lower()}@example.uk", defaults=dict(first_name=n, last_name="Test"))[0]
    d["s"] = {n: stu(n) for n in ["Amy", "Bob", "Cat", "Dan", "Eve", "Fay"]}
    u, s = d["u"], d["s"]

    # occupancy side
    Booking.objects.create(unit=u[1], student=s["Amy"], start_date=date(2026, 9, 1), end_date=date(2027, 6, 30))
    Booking.objects.create(unit=u[5], student=s["Bob"], start_date=date(2026, 9, 16), end_date=date(2027, 6, 15))
    Booking.objects.create(unit=u[6], student=s["Cat"], start_date=date(2026, 9, 1), end_date=date(2027, 6, 30), status="cancelled")
    Unavailability.objects.create(unit=u[3], start_date=date(2026, 10, 10), end_date=date(2026, 10, 20), reason="Boiler")
    pending_app = Application.objects.create(student=s["Dan"], submitted_at=date(2026, 9, 20), status="accepted")
    Offer.objects.create(application=pending_app, unit=u[2], offer_start=date(2026, 10, 1), offer_end=date(2027, 6, 30),
                         expires_at=date(2099, 1, 1), status="pending")

    # application side (all submitted in October 2026)
    def app(name, day, status, *choices):
        a = Application.objects.create(student=s[name], submitted_at=date(2026, 10, day), status=status)
        for rank, kw in enumerate(choices, 1):
            ApplicationChoice.objects.create(application=a, preference_rank=rank, **kw)
        return a
    a1 = app("Amy", 2, "accepted", dict(unit_type=d["single"], residence=d["r1"]), dict(borough=d["greenwich"]))
    app("Bob", 5, "rejected", dict(borough=d["greenwich"], unit_type=d["studio"]))
    app("Cat", 9, "wait_listed", dict(residence=d["r2"]))
    app("Dan", 12, "incomplete", dict(unit_type=d["single"]))
    app("Eve", 3, "under_review")              # submitted in November below
    Application.objects.filter(student=s["Eve"]).update(submitted_at=date(2026, 11, 3))
    app("Fay", 20, "withdrawn")
    offer = Offer.objects.create(application=a1, unit=u[1], offer_start=date(2026, 9, 1), offer_end=date(2027, 6, 30), status="accepted")
    Booking.objects.filter(unit=u[1]).update(offer=offer)
    return d
