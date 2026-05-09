# catalogue/services.py

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import Book, Loan

MAX_ACTIVE_LOANS_PER_MEMBER = 5
LOAN_DURATION_DAYS = 14


def borrow_book(user, book_id):
    """
    Orchestrates the full borrow workflow across Book and Loan.
    Raises ValidationError if business rules are not satisfied.
    Returns the newly created Loan on success.
    """
    with transaction.atomic():
        # select_for_update locks this Book row for the duration of the
        # transaction so concurrent borrow attempts can't both succeed.
        try:
            book = Book.objects.select_for_update().get(pk=book_id)
        except Book.DoesNotExist:
            raise ValidationError("Book not found.")

        if not book.is_available:
            raise ValidationError("This book is not currently available.")

        # OneToOneField reverse access — every authenticated user has a Member.
        member = user.member

        # Reuse the chainable QuerySet methods you already built.
        active_loan_count = Loan.objects.active().for_member(member).count()
        if active_loan_count >= MAX_ACTIVE_LOANS_PER_MEMBER:
            raise ValidationError(
                "Loan limit reached. Return a book before borrowing another."
            )

        book.is_available = False
        book.save()

        today = timezone.now().date()
        return Loan.objects.create(
            book=book,
            member=member,
            date_borrowed=today,
            date_due=today + timedelta(days=LOAN_DURATION_DAYS),
            status='active',
        )
