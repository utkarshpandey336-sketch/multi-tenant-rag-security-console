"""Seed two demo companies (acme, globex) so you can test isolation immediately.

Usage (from backend/):
    python seed_demo.py            # idempotent: skips anything that already exists
    python seed_demo.py --reset    # wipe acme/globex data first, then re-seed

It uses the SAME ingestion code path as POST /docs/upload, so what you test here
is what production does.

Design for testing: both companies have a "remote work policy" and a "Q3 financial
report" with DIFFERENT numbers. If tenant isolation ever breaks, the wrong number
shows up in search results and you will see it immediately.
"""
import argparse
import asyncio
from datetime import datetime, timezone
from uuid import uuid4

from qdrant_client import models

from app.core.config import settings
from app.core.security import hash_password
from app.db.mongo import close_mongo, connect_mongo, ensure_indexes, get_db
from app.db.qdrant_setup import close_qdrant, get_qdrant, init_qdrant
from app.models.schemas import Department
from app.services.embeddings import embedder
from app.services.ingestion import ingest_document

DEMO_PASSWORD = "Demo@12345"
ALL = ["admin", "manager", "employee"]
MGR = ["admin", "manager"]

# (email, full_name, role, department)
TENANTS = {
    "acme": {
        "name": "Acme Corp",
        "users": [
            ("admin@acme.com", "Alice Admin", "admin", "general"),
            ("finance_mgr@acme.com", "Frank Finance", "manager", "finance"),
            ("finance_emp@acme.com", "Fiona Finance", "employee", "finance"),
            ("eng_mgr@acme.com", "Eric Engineering", "manager", "engineering"),
            ("eng_emp@acme.com", "Evan Engineer", "employee", "engineering"),
            ("hr_mgr@acme.com", "Hana HR", "manager", "hr"),
            ("hr_emp@acme.com", "Hugo HR", "employee", "hr"),
        ],
    },
    "globex": {
        "name": "Globex Inc",
        "users": [
            ("admin@globex.com", "Gina Admin", "admin", "general"),
            ("finance_mgr@globex.com", "Gus Finance", "manager", "finance"),
            ("eng_emp@globex.com", "Gabe Engineer", "employee", "engineering"),
        ],
    },
}

# tenant -> list of (filename, department, allowed_roles, markdown text)
DOCS = {
    "acme": [
        (
            "acme_remote_work_policy.md", "general", ALL,
            """# Acme Remote Work Policy

## Eligibility
All Acme employees may work remotely up to three days per week after completing their first 90 days. Managers approve remote schedules in the HR portal. New hires work on-site during their first 90 days to complete onboarding.

## Core hours and availability
Remote employees must be reachable between 10:00 and 15:00 Eastern time. Team meetings are held on Tuesdays and Thursdays and attendance is expected regardless of location.

## Equipment and stipend
Acme provides a laptop and monitor. A home-office stipend of $600 per year is available and is reimbursed through the expense system with receipts.

## Security requirements
Remote work requires the company VPN, full-disk encryption and a managed device. Public Wi-Fi may only be used together with the VPN. Lost or stolen devices must be reported to the IT help desk within one hour.""",
        ),
        (
            "acme_expense_policy.md", "general", ALL,
            """# Acme Expense Reimbursement Policy

## What is reimbursable
Business travel, client meals, software subscriptions approved by a manager, and conference fees. Personal entertainment, fines and alcohol are never reimbursable.

## Limits
Meals while traveling are capped at $75 per day. Hotel stays are capped at $220 per night in major cities. Any single expense above $500 requires manager pre-approval.

## Submission deadline
Submit expenses within 30 days of purchase with an itemised receipt. Late submissions need written approval from the finance team.

## Corporate card
Corporate cards are issued to managers and above. Cardholders must reconcile their statement monthly by the 5th business day.""",
        ),
        (
            "acme_q3_financial_report.md", "finance", MGR,
            """# Acme Corp Q3 Financial Report (CONFIDENTIAL - Finance)

## Headline results
Acme Corp reported Q3 revenue of $48.2 million, up 14 percent year over year. Operating margin was 18.5 percent. Net income came in at $6.9 million.

## Cost structure
Cloud infrastructure spend was $3.1 million. Personnel costs were $24.6 million, which is 51 percent of revenue. Marketing spend was held flat at $4.2 million.

## Cash and outlook
Cash on hand at quarter end was $61.4 million. Management guides Q4 revenue between $50 million and $52 million. A planned acquisition of the logistics startup Routely is under board review and must not be discussed outside the finance leadership group.

## Risks
Two enterprise customers representing 22 percent of revenue are up for renewal in Q4. A currency headwind of roughly $0.8 million is expected.""",
        ),
        (
            "acme_salary_bands.md", "hr", MGR,
            """# Acme Compensation Bands (CONFIDENTIAL - HR managers only)

## Engineering ladder
L3 Software Engineer: $98,000 to $118,000 base.
L4 Software Engineer II: $120,000 to $142,000 base.
L5 Senior Engineer: $142,000 to $168,000 base.
L6 Staff Engineer: $170,000 to $205,000 base.

## Annual bonus
Target bonus is 10 percent of base for L3 and L4, and 15 percent for L5 and above. Bonuses are paid in March.

## Equity
Refresh grants are reviewed annually. Staff Engineers and above are eligible for a four-year refresh of up to 0.05 percent of fully diluted shares.

## Handling
Individual salaries must never be shared outside HR and the employee's direct manager chain.""",
        ),
        (
            "acme_leave_policy.md", "hr", ALL,
            """# Acme Leave and Time-Off Policy

## Vacation
Full-time employees accrue 20 days of paid vacation per year, increasing to 25 days after five years of service. Unused vacation carries over up to 5 days.

## Sick leave
Employees receive 10 paid sick days per year. A doctor's note is required for absences longer than three consecutive days.

## Parental leave
Primary caregivers receive 16 weeks of fully paid parental leave. Secondary caregivers receive 6 weeks. Leave may be taken within 12 months of birth or adoption.

## How to request
Submit all leave requests in the HR portal at least two weeks in advance, except for sick leave and emergencies.""",
        ),
        (
            "acme_payments_runbook.md", "engineering", ALL,
            """# Acme Payments Service Incident Runbook

## Severity levels
SEV1: payments are failing for more than 5 percent of customers. Page the on-call engineer immediately and open a bridge call. SEV2: degraded latency above 2 seconds p95. SEV3: cosmetic or single-customer issues.

## First 15 minutes
1. Acknowledge the page in PagerDuty.
2. Check the payments-gateway dashboard in Grafana for error rate and latency.
3. Look for a recent deploy. If one landed in the last hour, roll it back with the deploy tool before investigating further.

## Common failure: card processor timeouts
If the error code is PROC-504, the upstream processor is timing out. Switch traffic to the secondary processor using the feature flag payments.failover.enabled.

## Communication
Post updates in the incident channel every 20 minutes. After resolution, a blameless postmortem is due within 5 business days.""",
        ),
        (
            "acme_security_architecture.md", "engineering", MGR,
            """# Acme Security Architecture (Engineering Managers and Admins)

## Network design
Production runs in a private VPC with no public database endpoints. All service-to-service traffic uses mutual TLS. The only public entry point is the API gateway behind a web application firewall.

## Secrets management
Secrets are stored in the central vault and rotated every 90 days. The root signing key is held in a hardware security module and accessed by two named custodians using split knowledge.

## Break-glass access
Emergency production access requires two approvers and is logged to an immutable audit store. Break-glass sessions expire after 60 minutes.

## Penetration testing
An external firm tests the platform each year. The last report found no critical issues and two medium findings, both remediated.""",
        ),
    ],
    "globex": [
        (
            "globex_remote_work_policy.md", "general", ALL,
            """# Globex Remote Work Policy

## Eligibility
Globex is an office-first company. Employees work on-site four days per week. One remote day per week is allowed with manager approval and is typically Friday.

## Core hours
Everyone must be reachable between 09:00 and 17:00 Pacific time. Fully remote arrangements are only granted for roles listed as remote-eligible.

## Equipment
Globex provides a laptop only. There is no home-office stipend.

## Security
All remote sessions must use the Globex Zero Trust client. Personal devices are not permitted to access company data.""",
        ),
        (
            "globex_q3_financial_report.md", "finance", MGR,
            """# Globex Inc Q3 Financial Report (CONFIDENTIAL - Finance)

## Headline results
Globex Inc reported Q3 revenue of $17.9 million, down 3 percent year over year. Operating margin was 4.1 percent. Net income was $0.4 million.

## Costs
Personnel costs were $9.8 million, which is 55 percent of revenue. Cloud spend was $1.2 million. Marketing was cut by 12 percent to $1.5 million.

## Cash and outlook
Cash on hand was $8.3 million. Management guides Q4 revenue of $17 million to $18 million. A cost reduction program targeting $1.5 million in annual savings begins next quarter.""",
        ),
        (
            "globex_deployment_runbook.md", "engineering", ALL,
            """# Globex Deployment Runbook

## Release cadence
Globex ships to production every Wednesday at 14:00 Pacific. Hotfixes may ship any day with approval from the on-call lead.

## Deployment steps
1. Merge to the main branch after two approvals.
2. The pipeline builds the container image and runs the full test suite.
3. Deploy to staging and run the smoke tests.
4. Promote to production using a canary of 10 percent of traffic for 30 minutes.

## Rollback
If the canary error rate exceeds 1 percent, the pipeline rolls back automatically. Manual rollback uses the command release rollback with the previous version tag.""",
        ),
    ],
}


async def wipe(slugs: list[str]) -> None:
    """Delete everything belonging to the seed tenants (Mongo + Qdrant)."""
    db = get_db()
    for coll in ("users", "documents", "pending_actions", "audit_logs"):
        await db[coll].delete_many({"tenant_id": {"$in": slugs}})
    await db.tenants.delete_many({"_id": {"$in": slugs}})
    await get_qdrant().delete(
        collection_name=settings.qdrant_collection,
        points_selector=models.FilterSelector(
            filter=models.Filter(
                must=[
                    models.FieldCondition(key="tenant_id", match=models.MatchAny(any=slugs))
                ]
            )
        ),
    )
    print(f"Wiped existing data for: {', '.join(slugs)}")


async def seed_tenant(slug: str, spec: dict) -> None:
    db = get_db()
    now = datetime.now(timezone.utc)
    await db.tenants.update_one(
        {"_id": slug},
        {"$setOnInsert": {"name": spec["name"], "created_at": now}},
        upsert=True,
    )

    password_hash = hash_password(DEMO_PASSWORD)  # one hash reused: they share a demo password
    admin_id = None
    for email, full_name, role, dept in spec["users"]:
        existing = await db.users.find_one({"email": email})
        if existing:
            user_id = existing["_id"]
        else:
            user_id = uuid4().hex
            await db.users.insert_one(
                {
                    "_id": user_id,
                    "tenant_id": slug,
                    "email": email,
                    "full_name": full_name,
                    "password_hash": password_hash,
                    "role": role,
                    "department": dept,
                    "is_active": True,
                    "created_at": now,
                }
            )
        if role == "admin":
            admin_id = user_id

    for filename, dept, roles, text in DOCS[slug]:
        if await db.documents.find_one({"tenant_id": slug, "filename": filename}):
            print(f"  skip   {slug}/{filename} (already ingested)")
            continue
        record = await ingest_document(
            tenant_id=slug,
            uploaded_by=admin_id,
            filename=filename,
            content=text.encode("utf-8"),
            department=Department(dept),
            allowed_roles=roles,
        )
        print(f"  ingest {slug}/{filename}: {record['chunk_count']} chunks [{dept}, roles={record['allowed_roles']}]")


async def main(reset: bool) -> None:
    db = await connect_mongo()
    await ensure_indexes(db)
    await init_qdrant()
    await asyncio.to_thread(embedder.load)

    if reset:
        await wipe(list(TENANTS))
    for slug, spec in TENANTS.items():
        print(f"Seeding tenant '{slug}'...")
        await seed_tenant(slug, spec)

    print(f"\nDone. All demo users share the password: {DEMO_PASSWORD}\n")
    print(f"{'email':<26}{'tenant':<8}{'role':<10}department")
    for slug, spec in TENANTS.items():
        for email, _, role, dept in spec["users"]:
            print(f"{email:<26}{slug:<8}{role:<10}{dept}")

    await close_qdrant()
    await close_mongo()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed demo tenants, users and documents")
    parser.add_argument("--reset", action="store_true", help="wipe acme/globex data first")
    asyncio.run(main(parser.parse_args().reset))
