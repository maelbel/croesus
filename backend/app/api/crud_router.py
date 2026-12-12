from collections.abc import Callable

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Column
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.household import (
    SCOPE_DESCRIPTION,
    Scope,
    get_readable_or_404,
    owner_names,
    readable,
)
from app.core.ownership import Owned, get_owned_or_404, scoped
from app.core.users import User
from app.platform.links import remove_links_of

# What a model's rows are read through when household members share them (#205): (root, via). The root
# is the shared model (an account, a loan); `via` is the model's column pointing at root.id, or None
# when the model is the root itself.
SharedVia = tuple[type, Column | None]


def with_owners(db: Session, items: list, user: User, read_schema: type) -> list:
    """Root items as read by `user`: another member's shared item says who owns it, read-only."""
    names = owner_names(db, {item.user_id for item in items if item.user_id != user.id})
    return [
        item if item.user_id == user.id else read_schema.model_validate(
            {**read_schema.model_validate(item).model_dump(), "owner": {"id": item.user_id, "name": names[item.user_id]},
             "read_only": True}
        )
        for item in items
    ]


def _add_list_route(
    router: APIRouter,
    model: type[Owned],
    read_schema: type,
    order_by: Column,
    filter_column: Column | None,
    filter_param_name: str,
    shared_via: SharedVia | None,
) -> None:
    @router.get("", response_model=list[read_schema])
    def list_items(
        filter_value: int | None = Query(
            default=None, alias=filter_param_name, include_in_schema=filter_column is not None
        ),
        scope: Scope = Query(
            Scope.MINE, include_in_schema=shared_via is not None, description=SCOPE_DESCRIPTION,
        ),
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user),
    ):
        if shared_via is None:
            query = scoped(db, model, user)
        else:
            root, via = shared_via
            query = readable(db, model, user, scope, root, via)
        if filter_column is not None and filter_value is not None:
            query = query.filter(filter_column == filter_value)
        items = query.order_by(order_by).all()
        if shared_via is not None and shared_via[1] is None:
            return with_owners(db, items, user, read_schema)
        return items


def make_crud_router(
    *,
    prefix: str,
    tag: str,
    model: type[Owned],
    create_schema: type,
    update_schema: type,
    read_schema: type,
    entity_name: str,
    order_by: Column,
    link_type: str | None = None,
    filter_column: Column | None = None,
    filter_param_name: str = "account_id",
    validate_write: Callable[[Session, dict, User], None] | None = None,
    include_get_by_id: bool = False,
    include_list: bool = True,
    after_write: Callable[[Session, object, str], None] | None = None,
    check_change: Callable[[Session, object, dict, str], None] | None = None,
    shared_via: SharedVia | None = None,
) -> APIRouter:
    """CRUD routes over an owned model. Every route acts for the current user: lists only
    return their rows, create stamps them as owner, and get/update/delete on another owner's id
    is a 404.

    `validate_write(db, fields, user)` runs before create (all fields) and update (only the
    fields being set), e.g. to check that a referenced account belongs to the user.

    `after_write(db, item, action)`, action being "create"/"update"/"delete", runs after the
    mutation is flushed (so it sees the change) but before the commit that persists it — so any
    writes it makes land in the same transaction. For "delete", `item` is still fully readable at
    that point (flush, unlike commit, doesn't expire ORM objects).

    `check_change(db, item, fields, action)`, action being "update"/"delete", runs on the existing
    row before it changes (`fields` are those being set; empty for "delete"), and may raise to
    refuse the change.

    `link_type` names this model's rows in the links table (default: entity_name lowercased);
    deleting a row removes its links.

    `include_list=False` leaves out GET "" for a router that needs its own list filters; it must
    still scope the query to the current user.

    `shared_via` makes the rows readable by the other members of the owner's household when their
    root is shared (#205): the list takes `scope=mine|household`, and get-by-id opens a shared row
    in any scope. Writes are unchanged: another member's shared row is a 404 to change."""
    router = APIRouter(prefix=prefix, tags=[tag])
    link_type = link_type or entity_name.lower()

    if include_list:
        _add_list_route(router, model, read_schema, order_by, filter_column, filter_param_name, shared_via)

    @router.post("", response_model=read_schema, status_code=201)
    def create_item(
        payload: create_schema,
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user),
    ):
        fields = payload.model_dump()
        if validate_write is not None:
            validate_write(db, fields, user)
        item = model(**fields, user_id=user.id)
        db.add(item)
        db.flush()
        if after_write is not None:
            after_write(db, item, "create")
        db.commit()
        db.refresh(item)
        return item

    if include_get_by_id:

        @router.get("/{item_id}", response_model=read_schema)
        def get_item(
            item_id: int,
            db: Session = Depends(get_db),
            user: User = Depends(get_current_user),
        ):
            if shared_via is None:
                return get_owned_or_404(db, model, item_id, user, entity_name)
            root, via = shared_via
            item = get_readable_or_404(db, model, item_id, user, entity_name, root, via)
            return with_owners(db, [item], user, read_schema)[0] if via is None else item

    @router.patch("/{item_id}", response_model=read_schema)
    def update_item(
        item_id: int,
        payload: update_schema,
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user),
    ):
        item = get_owned_or_404(db, model, item_id, user, entity_name)
        fields = payload.model_dump(exclude_unset=True)
        if validate_write is not None:
            validate_write(db, fields, user)
        if check_change is not None:
            check_change(db, item, fields, "update")
        for field, value in fields.items():
            setattr(item, field, value)
        db.flush()
        if after_write is not None:
            after_write(db, item, "update")
        db.commit()
        db.refresh(item)
        return item

    @router.delete("/{item_id}", status_code=204)
    def delete_item(
        item_id: int,
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user),
    ):
        item = get_owned_or_404(db, model, item_id, user, entity_name)
        if check_change is not None:
            check_change(db, item, {}, "delete")
        remove_links_of(db, user.id, (link_type, item.id))
        db.delete(item)
        db.flush()
        if after_write is not None:
            after_write(db, item, "delete")
        db.commit()

    return router
