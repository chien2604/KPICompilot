"""Compare dashboard API results with database records in a read-only transaction.

No personnel, tasks, scores or accounts are changed. Exercises each permission
scope present in the database, including units and deputy management scopes.
"""

from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text

from api.routes import kpi
from core.organization import LEADERSHIP_ROLE, UNIT_HEAD_ROLE, UNIT_DEPUTY_ROLE
from core.permissions import get_visible_users, is_admin
from db.database import SessionLocal
from db.models.kpi import KPIScore
from db.models.tasks import Task
from db.models.users import User


def check():
    with SessionLocal() as database:
        database.execute(text("SET TRANSACTION READ ONLY"))
        users = database.query(User).all()
        tasks = database.query(Task).all()
        scores = database.query(KPIScore).filter(KPIScore.score_status == "CONFIRMED").all()
        period = kpi.resolve_period_month(None)
        representatives = {}
        for user in users:
            if user.is_active:
                key = (user.role, user.organization_role, user.department_id,
                       str(user.management_scope_json))
                representatives.setdefault(key, user)
        assert representatives, "No active accounts available to audit"
        scopes = Counter()
        for actor in representatives.values():
            visible_ids = {user.id for user in get_visible_users(actor, users)}
            whole_organization = is_admin(actor) or actor.organization_role == LEADERSHIP_ROLE
            expected_scope = "organization" if whole_organization else (
                "department" if actor.organization_role in {UNIT_HEAD_ROLE, UNIT_DEPUTY_ROLE}
                else "personal")
            payload = kpi.dashboard(month=period, database_session=database, current_user=actor)
            assert payload["scope"] == expected_scope
            assert payload["period_month"] == period
            scoped_users = [user for user in users if user.id in visible_ids and user.role == "user"]
            assert payload["total_users"] == len(scoped_users)
            assert payload["kpi_eligible_users"] == sum(user.is_kpi_eligible for user in scoped_users)

            scoped_tasks = tasks if whole_organization else [
                task for task in tasks if any(item.user_id in visible_ids for item in task.assignments)
            ]
            now = datetime.utcnow()
            expected_counts = Counter(
                "OVERDUE" if task.status in {"NOT_STARTED", "IN_PROGRESS"}
                and task.deadline is not None and task.deadline < now else task.status
                for task in scoped_tasks
            )
            assert payload["task_status"] == dict(expected_counts)
            assert payload["task_total"] == len(scoped_tasks)
            assert payload["task_completed"] == expected_counts["VERIFIED"]
            assert payload["task_overdue"] == expected_counts["OVERDUE"]

            visible_scores = [score for score in scores if whole_organization or score.user_id in visible_ids]
            period_scores = [score.total_score for score in visible_scores if score.period_month == period]
            expected_average = round(sum(period_scores) / len(period_scores), 1) if period_scores else None
            assert payload["avg_kpi"] == expected_average
            by_period = defaultdict(list)
            for score in visible_scores:
                by_period[score.period_month].append(score.total_score)
            expected_trend = [{"month": month, "score": round(sum(by_period[month]) / len(by_period[month]), 1)}
                              for month in sorted(by_period)[-12:]]
            assert payload["kpi_trend"] == expected_trend

            if expected_scope == "personal":
                assert payload["top_users"] == payload["low_users"] == []
            else:
                # These fields replace the redundant /ranking request on the overview.
                ranking = kpi.ranking(month=period, database_session=database, current_user=actor)
                assert [item["score"] for item in payload["top_users"]] == [item["score"] for item in ranking[:5]]
                assert [item["score"] for item in payload["low_users"]] == sorted(item["score"] for item in ranking)[:5]
                assert all(item["user_id"] in visible_ids for item in payload["top_users"] + payload["low_users"])
            scopes[expected_scope] += 1

            if whole_organization:
                rows = kpi.heatmap(month=period, database_session=database, current_user=actor)
                for row in rows:
                    members = [user for user in users if user.department_id == row["department_id"]
                               and user.role == "user" and user.organization_domain == "UBND"]
                    assert row["user_count"] == len(members) == len(row["members"])
                    assert {person["id"] for person in row["members"]} == {user.id for user in members}
                    assert all(person["department_id"] == row["department_id"] for person in row["members"])
                    assert row["kpi_eligible_count"] == sum(user.is_kpi_eligible for user in members)
                    # Compact overview previously counted /users results by department.
                    previous_members = [user for user in users if user.id in visible_ids
                                        and user.department_id == row["department_id"] and not is_admin(user)]
                    assert len(previous_members) == len(members), "Replacing /users changed a unit's headcount"
                    member_scores = [person["score"] for person in row["members"] if person["score"] is not None]
                    average = round(sum(member_scores) / len(member_scores), 1) if member_scores else None
                    assert row["avg_kpi"] == average
        database.rollback()
        print(f"Read-only database audit: PASS ({len(representatives)} account/permission combinations; scopes={dict(scopes)})")
        print("Verified: staff counts, distinct task totals/statuses, confirmed KPI averages/history, rankings and heatmap member counts.")


if __name__ == "__main__":
    check()
