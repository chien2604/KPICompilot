"""Read-only comparison of evaluation data with the original screen APIs."""
import json
from pathlib import Path
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.encoders import jsonable_encoder
from sqlalchemy import event, text
from api.routes import kpi
from db.database import SessionLocal, engine
from db.models.users import User


def main():
    month = kpi.resolve_period_month(None)
    with SessionLocal() as db:
        db.execute(text("SET TRANSACTION READ ONLY"))
        people = [person for person in db.query(User).order_by(User.id).all() if person.is_active and person.is_kpi_eligible]
        selected = {}
        for person in people:
            selected.setdefault(person.organization_role, person.id)

    for role, person_id in selected.items():
        snapshots = []
        for optimized in (False, True):
            with SessionLocal() as db:
                db.execute(text("SET TRANSACTION READ ONLY"))
                viewer = db.get(User, person_id)
                statements = []
                def record(_conn, _cursor, statement, _params, _context, _many):
                    statements.append(statement)
                event.listen(engine, "before_cursor_execute", record)
                started = perf_counter()
                try:
                    if optimized:
                        data = kpi.evaluation_data(person_id, month, db, viewer)
                    else:
                        profile = kpi.user_profile(person_id, month, db, viewer)
                        data = {**profile, "criteria": kpi.criteria(profile["user"]["kpi_role_template"], db, viewer),
                                "inputs": kpi.get_assessment_inputs(person_id, month, db, viewer)}
                        # Original page also fetched the same score separately.
                        try:
                            kpi.user_score(person_id, month, db, viewer)
                        except kpi.HTTPException as error:
                            if error.status_code != 404:
                                raise
                    elapsed = (perf_counter() - started) * 1000
                finally:
                    event.remove(engine, "before_cursor_execute", record)
                snapshots.append((data, elapsed, len(statements), len(json.dumps(jsonable_encoder(data)).encode())))
        old, new = snapshots
        assert new[0]["user"] == {key: old[0]["user"][key] for key in new[0]["user"]}
        for key in ("criteria", "inputs", "score"):
            assert old[0][key] == new[0][key], (role, key)
        print(f"{role}: data MATCH; queries {old[2]} -> {new[2]}; payload {old[3]} -> {new[3]} bytes; handler {old[1]:.1f} -> {new[1]:.1f} ms", flush=True)


if __name__ == "__main__":
    main()
