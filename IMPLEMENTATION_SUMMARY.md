# Book Borrowing Service Layer - Implementation Summary

## Overview
Implemented a complete book borrowing service layer that allows members to borrow available books with the following features:
- Service layer with business logic and validation
- Borrow endpoint with error handling
- UI with conditional borrow button
- 5-loan limit per member enforcement
- Atomic transactions to prevent race conditions
- 14-day loan duration

---

## Files Modified/Created

### 1. `catalogue/services.py` (NEW FILE)

**Purpose:** Service layer containing the core borrowing business logic.

```python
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
```

**Key Features:**
- Atomic transaction with `select_for_update()` prevents race conditions
- Validates book exists and is available
- Checks member's active loan count (max 5)
- Auto-calculates `date_due` as 14 days from today
- Returns newly created Loan object
- Raises `ValidationError` with descriptive messages on failure

---

### 2. `catalogue/views.py` (MODIFIED)

**Changes:**
1. Added new imports for `BorrowBookView`
2. Updated `BookDetailView.get_context_data()` to add `can_borrow` flag
3. Added new `BorrowBookView` class

#### Imports Added:
```python
from django.shortcuts import render, redirect
from django.views import View
from django.contrib import messages
from django.core.exceptions import ValidationError
from .services import borrow_book
```

#### Updated `BookDetailView`:
```python
class BookDetailView(LoginRequiredMixin, DetailView):
    model = Book
    template_name = 'catalogue/book_detail.html'
    context_object_name = 'book'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['loan_history'] = Loan.objects.filter(
            book=self.object
        ).select_related('member__user').order_by('-date_borrowed')
        context['can_borrow'] = self.object.is_available and self.request.user.is_authenticated
        return context
```

**Added Line:** `context['can_borrow'] = self.object.is_available and self.request.user.is_authenticated`

#### New `BorrowBookView` Class:
```python
class BorrowBookView(LoginRequiredMixin, View):
    def post(self, request, pk):
        try:
            borrow_book(user=request.user, book_id=pk)
            messages.success(request, "Book borrowed successfully.")
        except ValidationError as e:
            messages.error(request, e.messages[0])
        return redirect("catalogue:book_detail", pk=pk)
```

**Features:**
- Requires user to be authenticated (LoginRequiredMixin)
- Handles POST requests only
- Calls `borrow_book()` service function
- Catches `ValidationError` and displays error message
- Redirects back to book detail page with success/error message
- Uses Django messages framework for user feedback

---

### 3. `catalogue/urls.py` (MODIFIED)

**Change:** Added new borrow route

#### Before:
```python
urlpatterns = [
    path('books/', views.BookListView.as_view(), name='book_list'),
    path('books/<int:pk>/', views.BookDetailView.as_view(), name='book_detail'),
    path('books/create/', views.BookCreateView.as_view(), name='book_create'),
    path('books/<int:pk>/edit/', views.BookUpdateView.as_view(), name='book_edit'),
    path('books/<int:pk>/delete/', views.BookDeleteView.as_view(), name='book_delete'),
]
```

#### After:
```python
urlpatterns = [
    path('books/', views.BookListView.as_view(), name='book_list'),
    path('books/<int:pk>/', views.BookDetailView.as_view(), name='book_detail'),
    path('books/<int:pk>/borrow/', views.BorrowBookView.as_view(), name='borrow_book'),
    path('books/create/', views.BookCreateView.as_view(), name='book_create'),
    path('books/<int:pk>/edit/', views.BookUpdateView.as_view(), name='book_edit'),
    path('books/<int:pk>/delete/', views.BookDeleteView.as_view(), name='book_delete'),
]
```

**Added Line:** `path('books/<int:pk>/borrow/', views.BorrowBookView.as_view(), name='borrow_book'),`

---

### 4. `catalogue/templates/catalogue/book_detail.html` (MODIFIED)

**Changes:**
1. Added conditional "Borrow Book" button after availability section
2. Added messages display block at the top of content

#### Added Borrow Button (after availability section):
```html
{% if can_borrow %}
<div style="margin-top: 25px;">
    <form method="post" action="{% url 'catalogue:borrow_book' book.pk %}" style="display: inline;">
        {% csrf_token %}
        <button type="submit" style="
            padding: 10px 20px;
            background-color: #28a745;
            color: white;
            border: none;
            border-radius: 4px;
            font-size: 16px;
            cursor: pointer;
            font-weight: bold;
        ">
            Borrow Book
        </button>
    </form>
</div>
{% endif %}
```

#### Added Messages Display:
```html
{% if messages %}
<div style="margin-bottom: 20px;">
    {% for message in messages %}
    <div style="
        padding: 15px;
        margin-bottom: 10px;
        border-radius: 4px;
        {% if message.tags %}
            {% if 'error' in message.tags %}
                background-color: #f8d7da;
                color: #721c24;
                border: 1px solid #f5c6cb;
            {% else %}
                background-color: #d4edda;
                color: #155724;
                border: 1px solid #c3e6cb;
            {% endif %}
        {% endif %}
    ">
        {{ message }}
    </div>
    {% endfor %}
</div>
{% endif %}
```

**Features:**
- Button only displays when book is available (`can_borrow` flag)
- Submits POST form to `borrow_book` endpoint
- Includes CSRF token for security
- Styled with green background for visual prominence
- Messages display with conditional styling (error = red, success = green)

---

## Business Logic

### Borrowing Rules Enforced:
1. **Book Availability:** User can only borrow available books
2. **Loan Limit:** Maximum 5 active loans per member at any time
3. **Loan Duration:** All loans are automatically 14 days
4. **Concurrent Access:** Atomic transactions prevent race conditions
5. **Authentication:** Only authenticated users (members) can borrow

### Error Scenarios Handled:
- Book not found
- Book not available
- Member has reached 5-loan limit

---

## Testing Results

✅ **Successful Borrow**
- Book borrowed and marked unavailable
- Loan created with correct dates (14-day duration)
- Success message displayed

✅ **Unavailable Book Protection**
- Borrow button disappears when book is unavailable
- Cannot borrow already-borrowed books

✅ **5-Loan Limit**
- Error message: "Loan limit reached. Return a book before borrowing another."
- Loan not created when limit is reached

✅ **Authentication**
- Only authenticated users can access borrow endpoint
- Requires valid Member relationship with User

---

## Architecture Highlights

### Service Layer Pattern
- Business logic isolated in `services.py`
- Views remain thin and focus on HTTP handling
- Easy to reuse `borrow_book()` function in other contexts (CLI, signals, etc.)

### Atomic Transactions
- `select_for_update()` prevents race conditions in concurrent borrow attempts
- Both records (Book availability + Loan creation) are transactional

### QuerySet Reuse
- Leverages existing `Loan.objects.active().for_member(member)` chainable methods
- Maintains consistency with existing codebase patterns

### User Feedback
- Django messages framework for non-intrusive notifications
- Styled error/success messages with visual distinction
- Redirects back to book detail to show updated state

---

## Dependencies Used

- `django.core.exceptions.ValidationError` — for business rule violations
- `django.db.transaction.atomic` — for concurrency safety
- `django.utils.timezone` — for date calculations
- `django.contrib.messages` — for user notifications
- `django.contrib.auth.mixins.LoginRequiredMixin` — for authentication
- Existing managers: `Loan.objects.active()`, `Loan.objects.for_member()`
