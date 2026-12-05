from app.platform.links import Link, LinkOrigin, add_link, links_of, remove_links_of

OWNER_ID = 1  # created by the db_session fixture


def test_add_link_is_idempotent_per_edge(db_session):
    first = add_link(db_session, OWNER_ID, ("transaction", 1), ("liability", 3), "repayment", LinkOrigin.AUTO)
    again = add_link(db_session, OWNER_ID, ("transaction", 1), ("liability", 3), "repayment", LinkOrigin.USER)

    assert again.id == first.id
    assert db_session.query(Link).count() == 1


def test_different_kinds_between_the_same_rows_are_separate_links(db_session):
    add_link(db_session, OWNER_ID, ("transaction", 1), ("account", 2), "contribution", LinkOrigin.AUTO)
    add_link(db_session, OWNER_ID, ("transaction", 1), ("account", 2), "transfer", LinkOrigin.AUTO)
    assert db_session.query(Link).count() == 2


def test_links_of_finds_both_directions(db_session):
    outgoing = add_link(db_session, OWNER_ID, ("liability", 3), ("account", 9), "secured_by", LinkOrigin.USER)
    incoming = add_link(db_session, OWNER_ID, ("transaction", 1), ("liability", 3), "repayment", LinkOrigin.RULE)
    add_link(db_session, OWNER_ID, ("transaction", 2), ("liability", 4), "repayment", LinkOrigin.RULE)

    assert [link.id for link in links_of(db_session, OWNER_ID, ("liability", 3))] == [outgoing.id, incoming.id]


def test_remove_links_of_removes_only_that_rows_links(db_session):
    add_link(db_session, OWNER_ID, ("transaction", 1), ("liability", 3), "repayment", LinkOrigin.RULE)
    add_link(db_session, OWNER_ID, ("liability", 3), ("account", 9), "secured_by", LinkOrigin.USER)
    kept = add_link(db_session, OWNER_ID, ("transaction", 2), ("liability", 4), "repayment", LinkOrigin.RULE)

    remove_links_of(db_session, OWNER_ID, ("liability", 3))

    assert [link.id for link in db_session.query(Link).all()] == [kept.id]


def test_links_are_scoped_to_their_owner(db_session):
    from app.core.users import User

    other = User(username="other")
    db_session.add(other)
    db_session.flush()
    add_link(db_session, other.id, ("transaction", 1), ("liability", 3), "repayment", LinkOrigin.RULE)

    assert links_of(db_session, OWNER_ID, ("liability", 3)) == []
    remove_links_of(db_session, OWNER_ID, ("liability", 3))
    assert db_session.query(Link).count() == 1


def test_deleting_a_row_through_the_api_removes_its_links(api):
    user = api.create_user("alice")
    client = api.act_as(user)
    liability_id = client.post(
        "/liabilities", json={"name": "Loan", "type": "other", "initial_amount": "10", "remaining_amount": "5"}
    ).json()["id"]
    with api.session_factory() as db:
        add_link(db, user.id, ("transaction", 1), ("liability", liability_id), "repayment", LinkOrigin.RULE)
        add_link(db, user.id, ("transaction", 2), ("envelope", 7), "spending", LinkOrigin.RULE)
        db.commit()

    assert client.delete(f"/liabilities/{liability_id}").status_code == 204

    with api.session_factory() as db:
        assert [(link.target_type, link.target_id) for link in db.query(Link).all()] == [("envelope", 7)]
