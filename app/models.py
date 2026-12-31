"""Initial relational model for identities, customers, categories and tickets."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    FetchedValue,
    Identity as IdentityGenerator,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    column,
    false,
    text,
)
from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.catalogs import TICKET_PRIORITIES


class Base(DeclarativeBase):
    """Declarative base used by the initial schema and Alembic."""

    metadata = MetaData(naming_convention={"pk": "pk_%(table_name)s"})


class Client(Base):
    __tablename__ = "clients"
    __table_args__ = (
        CheckConstraint("id > 0", name="ck_clients_id_positive"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (
        CheckConstraint("length(btrim(name)) > 0", name="ck_categories_name_nonblank"),
        UniqueConstraint("name", name="uq_categories_name"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger,
        IdentityGenerator(always=False),
        primary_key=True,
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)


class Identity(Base):
    __tablename__ = "identities"
    __table_args__ = (
        CheckConstraint(
            "role IN ('client', 'support', 'operations')",
            name="ck_identities_role_allowed",
        ),
        CheckConstraint(
            "(role = 'client' AND client_id IS NOT NULL AND support_level IS NULL) "
            "OR (role = 'support' AND client_id IS NULL "
            "AND support_level IS NOT NULL AND support_level BETWEEN 1 AND 3) "
            "OR (role = 'operations' AND client_id IS NULL "
            "AND support_level IS NULL)",
            name="ck_identities_role_association",
        ),
        UniqueConstraint("username", name="uq_identities_username"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger,
        IdentityGenerator(always=False),
        primary_key=True,
    )
    username: Mapped[str] = mapped_column(String(128), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    client_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("clients.id", ondelete="RESTRICT", name="fk_identities_client_id_clients"),
        nullable=True,
    )
    support_level: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)


class Session(Base):
    __tablename__ = "sessions"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_sessions_token_hash"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger,
        IdentityGenerator(always=False),
        primary_key=True,
    )
    identity_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("identities.id", ondelete="RESTRICT", name="fk_sessions_identity_id_identities"),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Ticket(Base):
    __tablename__ = "tickets"
    __table_args__ = (
        CheckConstraint(
            "(reporter_name IS NULL AND reporter_contact IS NULL) OR "
            "(status = 'abierto' AND reporter_name IS NOT NULL AND reporter_contact IS NOT NULL)",
            name="ck_tickets_reporter",
        ),
        CheckConstraint(
            column("priority").in_(TICKET_PRIORITIES),
            name="ck_tickets_priority_allowed",
        ),
        CheckConstraint("level BETWEEN 1 AND 3", name="ck_tickets_level_range"),
        CheckConstraint(
            "(first_response_text IS NULL) = (first_response_at IS NULL)",
            name="ck_tickets_first_response_pair",
        ),
        CheckConstraint(
            "first_response_author_id IS NULL OR first_response_at IS NOT NULL",
            name="ck_tickets_first_response_author",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger,
        IdentityGenerator(always=False),
        primary_key=True,
    )
    client_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("clients.id", ondelete="RESTRICT", name="fk_tickets_client_id_clients"),
        nullable=False,
    )
    category_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("categories.id", ondelete="RESTRICT", name="fk_tickets_category_id_categories"),
        nullable=False,
    )
    priority: Mapped[str] = mapped_column(String(16), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    reporter_name: Mapped[str | None] = mapped_column(Text)
    reporter_contact: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default=text("'abierto'"),
    )
    assignee_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("identities.id", ondelete="RESTRICT", name="fk_tickets_assignee_id_identities"),
        nullable=True,
    )
    level: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        server_default=text("1"),
    )
    receipt_acknowledged: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=false(),
    )
    first_response_author_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("identities.id", name="fk_tickets_first_response_author", ondelete="RESTRICT"),
    )
    first_response_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    first_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    first_response_due_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=FetchedValue(),
    )
    resolution_due_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=FetchedValue(),
    )
    first_response_breach_marked: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=false(),
    )
    resolution_breach_marked: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=false(),
    )


class TicketResponse(Base):
    __tablename__ = "ticket_responses"
    __table_args__ = (Index("ix_ticket_responses_history", "ticket_id", "registered_at", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, IdentityGenerator(), primary_key=True)
    ticket_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tickets.id", name="fk_responses_ticket", ondelete="RESTRICT"),
    )
    author_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("identities.id", name="fk_responses_author", ondelete="RESTRICT"),
    )
    text: Mapped[str] = mapped_column(Text)
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
