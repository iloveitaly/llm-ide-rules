---
description: Python App
globs: ["**/*.py"]
alwaysApply: false
---

## Python App

Here's how the python application is organized:

- `app/lib/` large modules not specific to this project that with some effort could be extracted into a pypi package.
- `app/helpers` large modules that, if they weren't so tightly coupled to this project, could be extracted into their own package.
- `app/utils` small utility functions specific to a page, domain, or just general utilities that are too small to be extracted into a dedicated package.
- `app/__init__.py` is the entrypoint for the application which is run when _anything_ is executed (fastapi, celery, etc).
  - It primarily runs `configure_*` commands for any `app.configuration.*` modules. These modules primary setup API clients, database connections, python language configuration, etc.
  - Also makes sure anything that mutates global state loads early.
- FastAPI server and routes are specified in `app/routes/`
- SQLModels are specified in `app/models/`
- Files within `app/commands/` should have:
  - Are not designed for CLI execution, but instead are interactor-style internal commands.
  - Should not be used on the queuing system
  - A `perform` function that is the main entry point for the command.
  - Look at existing commands for examples of how to structure the command.
  - Use `TypeID` for any parameters that are IDs of models.
- Files within `app/jobs/` should have:
  - Are designed for use on the queuing system.
  - A `perform` function that is the main entry point for the job.
  - Look at existing jobs for examples of how to structure the job.
  - Use `TypeID | str` for any parameters that are IDs of models.
- When referencing a command, use the full-qualified name, e.g. `app.commands.transcript_deletion.perform`.
- When queuing a job or `perform`ing it in a test, use the full-qualified name, e.g. `app.jobs.transcript_deletion.perform`.
- `app/cli/` is for scripts or CLI tools that are specific to the application.
- Webhooks should be fired in the model layer, not in a router or command.
- Lifecycle logic (status/state transitions, webhook enqueue, access grants) should live on the model. Commands, routes, etc should not re-implement `after_save`-style logic.
- Alias classes which are commonly used in the application. This makes it easier to grep for instances of that class without worrying about namespace clashes.
  - Example: `from botocore.exceptions import ClientError as BotoCoreClientError` instead of a plain `ClientError`.
  - `BaseModel` from `activemodel` is commonly used in `models/*.py`, so `pydantic`'s `BaseModel` should be aliased to `PydanticBaseModel`

### 3rd Party APIs

- Always use an official client library if it exists.
- Be thoughtful about metadata fields. Only put data there for (a) reporting or (b) a joining key a downstream consumer actually reads. Do not duplicate keys or data in metadata fields without a clear and documented purpose.
- Log unexpected API responses or shapes to Sentry.

### Python Test Code Organization

* `tests/**/utils.py` is for test-specific code that is not a fixture or a factory.
* `app/factories/` is the single source of truth for factories used by tests, local playground code, and dev seeding helpers.
  This is in the `app/` folder so that it can be used by seeding scripts.
* `tests/**/assertions.py` all custom `assert_*` functions should go here.
* `tests/**/conftest.py` is for test-specific fixtures. This is the only place you should put fixtures.
* `tests/{commands,routes,jobs,models}/` map to corresponding application categories under `app/`.
* `tests/integration/` is for browser tests.
  * Certain complex 3rd party dependencies (like Stripe, Clerk, etc) may require complex helpers. If they do, create a
    dedicated helper file in `tests/integration/**` (i.e. `stripe.py`, `clerk.py`, etc) to contain helper methods.

### Factories

globs: app/factories/**/.py

* Each model should get it's own file under `app/factories/model_name.py`
* `ActiveModelFactory` (which is a polyfactory subclass) should be used.
* Use `BaseFactory.__faker__` to generate more specific fake data for important fields (used in routes, etc)
* Prefer `slug = BaseFactory.__faker__.unique.slug` to `slug = Use(lambda: BaseFactory.__faker__.unique.slug())`
* Only override factory fields that differ from defaults.

#### Factory Example

```python
class ScreeningFactory(ActiveModelFactory[Screening]):
    funding_goal = lambda: BaseFactory.__faker__.random_int(min=0, max=2000_00)

    ticket_price = DEFAULT_TICKET_PRICE
    status = ScreeningStatus.active

    # always None
    funding_ending_at = None

    # pick entry from a fixed list
    zip_code = lambda: BaseFactory.__faker__.random_element(elements=REAL_ZIP_CODES)

    host_name = BaseFactory.__faker__.name
    host_description = lambda: BaseFactory.__faker__.paragraph(nb_sentences=2)

    # this method runs before the model is persisted to the database
    @classmethod
    def post_build(cls, model):
        # if the user does not pass in a important relationship during creation, you can generate a factory fallback
        if not model.distribution_id:
            model.distribution_id = DistributionFactory.save().id

        return model.save()

    # runs after the model is persisted to the database
    @classmethod
    def post_save(cls, model):
        return model.save()
```

### Database & ORM

When accessing database records:

* SQLModel (wrapping SQLAlchemy) is used
* `Model.one(primary_key)` or `Model.get(primary_key)` should be used to retrieve a single record
* Do not manage database sessions, these are managed by a custom tool
  * Use `TheModel(...).save()` to persist a record
  * Use `TheModel.where(...).order_by(...)` to query records. `.where()` returns a SQLAlchemy select object that you can further customize the query.
  * To iterate over the records, you'll need to end your query chain with `.all()` which returns an interator: `TheModel.where(...)...all()`
* Default to `TheModel.where(...).order_by(...).all()` over `sqlmodel.select(...)` + `get_session()`.
  * Only drop down to `select(...)` + `get_session()` when you genuinely need a multi-column projection or join (`TheModel.select(col1, col2)` is still typed by ActiveModel as returning `TheModel`, not tuples).
* Do not wrap fields in `sqlmodel.col()` unless Pyright requires it (e.g. column methods like `.in_()`, `.ilike()`, `.desc()` on optional fields). Prefer `TheModel.deleted_at == None` and `.order_by(TheModel.id)` directly (`ruff` allows `== None` here).
* `SoftDeletionMixin` does not auto-filter `.where()` queries; filter explicitly with `TheModel.deleted_at == None`, and call `record.soft_delete()` to soft-delete.
* `TimestampsMixin` fields (`created_at`, `updated_at`) are `whenever.ZonedDateTime | None`. Their default `.format_iso()` appends `[Etc/UTC]`, which external RFC 3339/W3C consumers (like XML sitemaps) reject — pass `.format_iso(tz_id_display="omit")` for standard ISO 8601.
* Instead of repulling a record `order = HostScreeningOrder.one(order.id)` refresh it using `order.refresh()`

When writing database models:

* ActiveModel maps model docstrings and field documentation to database comments; changing them can require a migration even when no tables or columns change.
* Don't use `Field(...)` unless required (i.e. when specifying a JSON type for a `dict` or pydantic model using `Field(sa_type=JSONB)`). For instance, use `= None` instead of `= Field(default=None)`.
* Add enum classes close to where they are used, unless they are used across multiple classes (then put them at the top of the file)
* Use `ModelName.foreign_key()` when generating a foreign key field
* Store currency as an integer, e.g. $1 = 100.
* `before_save`, `after_save(self):`, `after_updated(self):` are lifecycle methods (modelled after ActiveRecord) you can use.
* Prefer to add constraints to the model over the frontend.

Example:

```python
from pydantic import BaseModel as PydanticBaseModel
from activemodel import BaseModel
from typeid import TypeID
from activemodel.mixins import (
    PydanticJSONMixin,
    SoftDeletionMixin,
    TimestampsMixin,
    TypeIDPrimaryKey,
)


# pydantic models should be defined outside of the model class if they are used in other codes or models
class Video(PydanticBaseModel):
    title: str
    "name of the video"


class Distribution(BaseModel, TimestampsMixin, SoftDeletionMixin, table=True):
    """
    Triple-quoted strings for multi-line class docstring
    """

    # nest enum definition classes inside the model
    # use `DistributionState` instead of `State` to avoid postgres enum name conflicts
    class DistributionState(StrEnum):
        pending = "pending"
        active = "active"
        archived = "archived"

    id: TypeID[Literal["dst"]] = TypeIDPrimaryKey("dst")

    date_field_with_comment: datetime | None = None
    "use a string under the field to add a comment about the field"

    # no need to add a comment about an obvious field; no need for line breaks if there are no field-level docstrings
    title: str = Field(unique=True)
    state: DistributionState = DistributionState.pending

    optional_field: str | None = None

    videos: list[Video] = Field(
        sa_type=JSONB,
        nullable=False,
        default_factory=list,
        # ensures there is a empty list when the record is created
        sa_column_kwargs={"server_default": sa.text("'[]'")},
    )
    "videos available alongside the main film"

    # here's how relationships are constructed
    doctor_id: TypeID = Doctor.foreign_key()
    doctor: Doctor = Relationship()

    @computed_field
    @property
    def order_count(self) -> int:
        return self.where(Order.distribution_id == self.id).count()
```
