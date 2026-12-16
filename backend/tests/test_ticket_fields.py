import json

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models import Category, Department, OutboxEvent, Ticket
from scripts.seed_taxonomy import sync

TAXONOMY = {
    "departments": ["HR", "Finance"],
    "categories": [
        {
            "slug": "software",
            "name": "Software",
            "children": [{"slug": "software-application", "name": "Application"}],
        },
        {
            "slug": "email",
            "name": "Email",
            "children": [{"slug": "email-outlook", "name": "Outlook"}],
        },
    ],
}


@pytest.fixture()
def taxonomy(db):
    sync(db, TAXONOMY)
    return {d.name: d.id for d in db.scalars(select(Department))}


@pytest.fixture()
def user_h(make_user, auth_headers):
    make_user("user@example.com", name="Alex Example")
    return auth_headers("user@example.com")


@pytest.fixture()
def staff_h(make_user, auth_headers):
    make_user("agent@example.com", role="agent")
    return auth_headers("agent@example.com")


def post_ticket(client, headers, **extra):
    body = {"title": "Printer jam", "description": "Paper stuck", **extra}
    return client.post("/tickets", json=body, headers=headers)


# --- numbers and types ---------------------------------------------------------


def test_numbers_are_sequential_per_type(client, user_h):
    first = post_ticket(client, user_h).json()
    second = post_ticket(client, user_h).json()
    request = post_ticket(client, user_h, ticket_type="request").json()
    assert (first["number"], second["number"], request["number"]) == (
        "INC0000001",
        "INC0000002",
        "REQ0000001",
    )
    assert (first["ticket_type"], request["ticket_type"]) == ("incident", "request")


def test_users_cannot_create_problems_or_changes(client, user_h):
    assert post_ticket(client, user_h, ticket_type="problem").status_code == 422
    assert post_ticket(client, user_h, ticket_type="change").status_code == 422


def test_tickets_created_directly_get_a_number(db, make_user):
    user = make_user("direct@example.com")
    ticket = Ticket(title="t", description="d", requester_id=user.id)
    db.add(ticket)
    db.commit()
    assert ticket.number == "INC0000001"
    assert ticket.ticket_type == "incident"


# --- contact details -------------------------------------------------------------


def test_contact_details_fall_back_to_the_profile(client, user_h):
    ticket = post_ticket(client, user_h).json()
    assert ticket["contact_name"] == "Alex Example"
    assert ticket["contact_email"] == "user@example.com"
    assert ticket["contact_phone"] == "+64 21 555 0100"
    assert ticket["contact_hours"] == "9am to 5pm"


def test_blank_contact_fields_use_the_profile(client, user_h):
    response = post_ticket(client, user_h, contact_phone="", contact_hours="  ", contact_name="")
    assert response.status_code == 201
    assert response.json()["contact_phone"] == "+64 21 555 0100"


def test_contact_phone_and_hours_are_required(client, make_user, auth_headers):
    make_user("bare@example.com", phone=None, contact_hours=None)
    headers = auth_headers("bare@example.com")
    missing_phone = post_ticket(client, headers)
    assert missing_phone.status_code == 422
    assert "phone" in missing_phone.json()["detail"]
    missing_hours = post_ticket(client, headers, contact_phone="021 555 0100")
    assert missing_hours.status_code == 422
    assert "reach you" in missing_hours.json()["detail"]
    ok = post_ticket(client, headers, contact_phone="021 555 0100", contact_hours="Mornings")
    assert ok.status_code == 201


def test_bad_phone_numbers_are_rejected(client, user_h):
    assert post_ticket(client, user_h, contact_phone="call me maybe").status_code == 422


def test_contact_details_can_be_saved_to_the_profile(client, make_user, auth_headers):
    make_user("bare@example.com", phone=None, contact_hours=None)
    headers = auth_headers("bare@example.com")
    post_ticket(
        client,
        headers,
        contact_phone="021 555 0199",
        contact_hours="Afternoons",
        save_to_profile=True,
    )
    profile = client.get("/users/me", headers=headers).json()
    assert (profile["phone"], profile["contact_hours"]) == ("021 555 0199", "Afternoons")


def test_details_are_not_saved_without_the_flag(client, make_user, auth_headers):
    make_user("bare@example.com", phone=None, contact_hours=None)
    headers = auth_headers("bare@example.com")
    post_ticket(client, headers, contact_phone="021 555 0199", contact_hours="Afternoons")
    assert client.get("/users/me", headers=headers).json()["phone"] is None


# --- departments -------------------------------------------------------------------


def test_department_on_a_ticket(client, user_h, staff_h, taxonomy):
    ticket = post_ticket(client, user_h, department_id=taxonomy["HR"]).json()
    assert ticket["department"]["name"] == "HR"
    post_ticket(client, user_h)  # no department
    only_hr = client.get(f"/tickets?department_id={taxonomy['HR']}", headers=staff_h).json()
    assert [t["number"] for t in only_hr["items"]] == [ticket["number"]]


def test_unknown_or_inactive_departments_are_rejected(client, db, user_h, taxonomy):
    assert post_ticket(client, user_h, department_id=9999).status_code == 422
    finance = db.get(Department, taxonomy["Finance"])
    finance.active = False
    db.commit()
    assert post_ticket(client, user_h, department_id=finance.id).status_code == 422


def test_profile_department_is_used_by_default(client, user_h, taxonomy):
    client.patch("/users/me", json={"department_id": taxonomy["Finance"]}, headers=user_h)
    assert post_ticket(client, user_h).json()["department"]["name"] == "Finance"


# --- categories --------------------------------------------------------------------


def test_valid_category_and_subcategory(client, user_h, taxonomy):
    ticket = post_ticket(client, user_h, category="software", subcategory="software-application")
    assert ticket.status_code == 201
    assert ticket.json()["subcategory"] == "software-application"


@pytest.mark.parametrize(
    "extra",
    [
        {"category": "email", "subcategory": "software-application"},  # wrong parent
        {"subcategory": "email-outlook"},  # no category
        {"category": "no-such-category"},
        {"category": "email-outlook"},  # a subcategory is not a category
    ],
)
def test_invalid_classification_is_rejected(client, user_h, taxonomy, extra):
    assert post_ticket(client, user_h, **extra).status_code == 422


def test_staff_can_reclassify(client, user_h, staff_h, taxonomy):
    ticket = post_ticket(client, user_h).json()
    url = f"/tickets/{ticket['id']}"
    done = client.patch(
        url, json={"category": "software", "subcategory": "software-application"}, headers=staff_h
    )
    assert done.status_code == 200
    assert done.json()["subcategory"] == "software-application"
    moved = client.patch(url, json={"category": "email"}, headers=staff_h).json()
    assert (moved["category"], moved["subcategory"]) == (
        "email",
        None,
    )  # the old subcategory is dropped
    bad = client.patch(url, json={"subcategory": "software-application"}, headers=staff_h)
    assert bad.status_code == 422
    cleared = client.patch(url, json={"category": None}, headers=staff_h).json()
    assert (cleared["category"], cleared["subcategory"]) == (None, None)


def test_unrelated_updates_do_not_revalidate_old_categories(client, db, make_user, staff_h):
    user = make_user("legacy@example.com")
    ticket = Ticket(title="t", description="d", requester_id=user.id, category="legacy-slug")
    db.add(ticket)
    db.commit()
    response = client.patch(f"/tickets/{ticket.id}", json={"priority": "high"}, headers=staff_h)
    assert response.status_code == 200


def test_catalog_endpoints(client, db, user_h, taxonomy):
    assert client.get("/categories").status_code == 401
    assert client.get("/departments").status_code == 401
    tree = client.get("/categories", headers=user_h).json()
    assert [c["slug"] for c in tree] == ["software", "email"]
    assert tree[1]["children"] == [{"slug": "email-outlook", "name": "Outlook"}]
    assert [d["name"] for d in client.get("/departments", headers=user_h).json()] == [
        "HR",
        "Finance",
    ]
    db.scalar(select(Category).where(Category.slug == "email-outlook")).active = False
    db.commit()
    assert client.get("/categories", headers=user_h).json()[1]["children"] == []


def test_taxonomy_sync_is_repeatable(db):
    assert sync(db, TAXONOMY) == {"departments": 2, "categories": 4}
    assert sync(db, TAXONOMY) == {"departments": 0, "categories": 0}


# --- resolution --------------------------------------------------------------------


def test_resolving_needs_a_resolution(client, user_h, staff_h):
    ticket = post_ticket(client, user_h).json()
    url = f"/tickets/{ticket['id']}"
    assert client.patch(url, json={"status": "resolved"}, headers=staff_h).status_code == 422
    assert client.patch(url, json={"status": "closed"}, headers=staff_h).status_code == 422
    bad_code = client.patch(
        url, json={"status": "resolved", "resolution_code": "banana"}, headers=staff_h
    )
    assert bad_code.status_code == 422


def test_resolution_lifecycle(client, user_h, staff_h):
    ticket = post_ticket(client, user_h).json()
    url = f"/tickets/{ticket['id']}"
    resolved = client.patch(
        url,
        json={
            "status": "resolved",
            "resolution_code": "solved_by_on_call",
            "resolution_note": "Replaced toner",
        },
        headers=staff_h,
    ).json()
    assert resolved["resolution_code"] == "solved_by_on_call"
    assert resolved["resolved_at"] is not None
    # the requester can see how it was resolved
    seen = client.get(url, headers=user_h).json()
    assert (seen["resolution_code"], seen["resolution_note"]) == (
        "solved_by_on_call",
        "Replaced toner",
    )
    # closing an already-resolved ticket keeps the resolution
    closed = client.patch(url, json={"status": "closed"}, headers=staff_h).json()
    assert closed["resolution_code"] == "solved_by_on_call"
    # reopening clears it
    reopened = client.patch(url, json={"status": "open"}, headers=staff_h).json()
    assert reopened["resolution_code"] is None
    assert reopened["resolution_note"] is None
    assert reopened["resolved_at"] is None


def test_resolution_cannot_be_set_on_an_open_ticket(client, user_h, staff_h):
    ticket = post_ticket(client, user_h).json()
    response = client.patch(
        f"/tickets/{ticket['id']}", json={"resolution_code": "solution_provided"}, headers=staff_h
    )
    assert response.status_code == 422


def test_users_cannot_resolve_tickets(client, user_h):
    ticket = post_ticket(client, user_h).json()
    response = client.patch(
        f"/tickets/{ticket['id']}",
        json={"status": "resolved", "resolution_code": "resolved_by_user"},
        headers=user_h,
    )
    assert response.status_code == 403


# --- search and filters -----------------------------------------------------------------


def test_search_by_number_and_title(client, user_h, staff_h):
    post_ticket(client, user_h, title="Printer jam")
    request = post_ticket(client, user_h, ticket_type="request", title="New monitor").json()

    def search(**params):
        return client.get("/tickets", params=params, headers=staff_h).json()["items"]

    assert [t["number"] for t in search(q="REQ0000001")] == [request["number"]]
    assert [t["number"] for t in search(q="req00")] == [request["number"]]  # prefix, any case
    assert [t["title"] for t in search(q="monitor")] == ["New monitor"]
    assert [t["title"] for t in search(ticket_type="incident")] == ["Printer jam"]
    assert search(q="%") == []  # wildcards are matched literally


def test_users_search_only_their_own_tickets(client, make_user, auth_headers):
    make_user("a@example.com")
    make_user("b@example.com")
    a, b = auth_headers("a@example.com"), auth_headers("b@example.com")
    post_ticket(client, a, title="Alice VPN")
    post_ticket(client, b, title="Bob VPN")
    titles = [
        t["title"] for t in client.get("/tickets", params={"q": "vpn"}, headers=a).json()["items"]
    ]
    assert titles == ["Alice VPN"]


# --- profile -------------------------------------------------------------------------------


def test_profile_endpoints(client, user_h, taxonomy):
    assert client.get("/users/me").status_code == 401
    profile = client.get("/users/me", headers=user_h).json()
    assert profile["phone"] == "+64 21 555 0100"
    assert "password_hash" not in profile
    assert client.patch("/users/me", json={"phone": "nope"}, headers=user_h).status_code == 422
    assert (
        client.patch("/users/me", json={"department_id": 9999}, headers=user_h).status_code == 422
    )
    updated = client.patch(
        "/users/me",
        json={"phone": "021 555 0111", "department_id": taxonomy["HR"], "name": "Alex E"},
        headers=user_h,
    ).json()
    assert (updated["phone"], updated["department_id"], updated["name"]) == (
        "021 555 0111",
        taxonomy["HR"],
        "Alex E",
    )
    cleared = client.patch("/users/me", json={"phone": ""}, headers=user_h).json()
    assert cleared["phone"] is None
    assert cleared["name"] == "Alex E"  # untouched fields stay


# --- what leaves the system ----------------------------------------------------------------


def test_webhook_payload_carries_numbers_but_no_private_details(
    client, db, user_h, staff_h, taxonomy, monkeypatch
):
    monkeypatch.setattr(settings, "webhook_url", "http://receiver.test/hook")
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(
        settings, "outbox_events", "ticket.created,ticket.updated,ticket.resolved,ticket.urgent"
    )
    ticket = post_ticket(
        client,
        user_h,
        description="very private description",
        department_id=taxonomy["HR"],
        contact_phone="021 555 0123",
        contact_email="other@example.com",
    ).json()
    client.patch(
        f"/tickets/{ticket['id']}",
        json={
            "status": "resolved",
            "resolution_code": "solution_provided",
            "resolution_note": "secret note",
        },
        headers=staff_h,
    )
    db.expire_all()
    events = list(db.scalars(select(OutboxEvent).where(OutboxEvent.channel == "webhook")))
    assert len(events) == 3  # created, updated, resolved
    created = events[0].payload["ticket"]
    assert created["number"] == "INC0000001"
    assert created["department"] == "HR"
    text = json.dumps([e.payload for e in events])
    for private in ("very private description", "021 555 0123", "other@example.com", "secret note"):
        assert private not in text
    resolved_changes = events[-1].payload["changes"]
    assert resolved_changes["resolution_code"] == {"from": None, "to": "solution_provided"}
    assert "resolution_note" not in resolved_changes


def test_notifications_go_to_the_account_email_not_the_contact_email(
    client, db, user_h, monkeypatch
):
    monkeypatch.setattr(settings, "webhook_url", "")
    monkeypatch.setattr(settings, "smtp_host", "mailpit")
    monkeypatch.setattr(settings, "staff_notify_email", "agents@example.com")
    monkeypatch.setattr(
        settings, "outbox_events", "ticket.created,ticket.updated,ticket.resolved,ticket.urgent"
    )
    post_ticket(client, user_h, contact_email="someone-else@example.com")
    db.expire_all()
    emails = list(db.scalars(select(OutboxEvent).where(OutboxEvent.channel == "email")))
    assert [e.payload["to"] for e in emails] == ["user@example.com"]
