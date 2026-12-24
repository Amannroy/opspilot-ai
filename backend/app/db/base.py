from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

# Predictable constraint names (e.g. "uq_tickets_investigation_id") make database
# errors easy to recognise in code and tests, and keep future migrations clean.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Parent class of every database model; collects them into one metadata registry."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)
