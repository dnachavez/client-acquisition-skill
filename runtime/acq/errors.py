"""Machine-readable CLI errors.

Every failure carries a code, an exit status, and a repair hint so an agent can
recover from a rejected call instead of retrying with another guess.
"""

EXIT_CODES = {
    "ok": 0,
    "usage": 2,
    "precondition_denied": 3,
    "not_found": 4,
    "needs_review": 5,
    "needs_reconcile": 5,
    "conflict": 6,
    "internal": 70,
}


class AcqError(Exception):
    code = "internal"

    def __init__(self, message, field=None, hint=None, next_command=None, detail=None):
        super().__init__(message)
        self.message = message
        self.field = field
        self.hint = hint
        self.next_command = next_command
        self.detail = detail or {}

    @property
    def exit_code(self):
        return EXIT_CODES.get(self.code, 70)

    def to_dict(self):
        error = {
            "code": self.code,
            "message": self.message,
        }
        if self.field:
            error["field"] = self.field
        if self.hint:
            error["hint"] = self.hint
        if self.next_command:
            error["next_command"] = self.next_command
        if self.detail:
            error["detail"] = self.detail
        return {"ok": False, "error": error}


class UsageError(AcqError):
    code = "usage"


class PreconditionDenied(AcqError):
    code = "precondition_denied"


class NotFound(AcqError):
    code = "not_found"


class NeedsReview(AcqError):
    code = "needs_review"


class NeedsReconcile(AcqError):
    code = "needs_reconcile"


class Conflict(AcqError):
    code = "conflict"
