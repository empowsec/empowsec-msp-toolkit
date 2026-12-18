"""Which API operations (``operationId`` in the OpenAPI description) each command calls.

``tests/test_parity.py`` checks this table against ``spec/empowsec-api.yaml`` and against the requests
the commands really send; the README's scope table is derived from it.
"""

from __future__ import annotations

COMMAND_OPERATIONS: dict[str, tuple[str, ...]] = {
    "companies list": ("partnerListCompanies",),
    "companies show": ("partnerListCompanies", "partnerGetCompany"),
    "companies create": ("partnerCreateCompany",),
    "companies update": ("partnerListCompanies", "partnerPatchCompany"),
    "companies suspend": ("partnerListCompanies", "partnerSuspendCompany"),
    "companies unsuspend": ("partnerListCompanies", "partnerUnsuspendCompany"),
    "onboard": (
        "partnerListCompanies",
        "partnerCreateCompany",
        "partnerUpdateCompanySeats",
        "partnerListUsers",
        "partnerCreateUser",
    ),
    "seats show": ("partnerGetSeatSummary", "partnerListCompanies", "partnerGetCompanySeats", "partnerUsageReport"),
    "seats set": ("partnerListCompanies", "partnerGetCompanySeats", "partnerUpdateCompanySeats"),
    "seats sync": ("partnerListCompanies", "partnerSyncCompanySeats"),
    "seats reconcile": ("partnerListCompanies", "partnerUpdateCompanySeats"),
    "usage export": ("partnerUsageReport", "partnerListUsers"),
    "reports training": ("partnerTrainingReport", "partnerListCompanies"),
    "reports phishing": ("partnerPhishingReport", "partnerListCompanies"),
    "reports sms": ("partnerSmsReport", "partnerListCompanies"),
    "reports voice": ("partnerVoiceReport", "partnerListCompanies"),
    "dead-accounts list": ("partnerListDeadAccounts", "partnerListCompanies"),
    "dead-accounts show": ("partnerGetDeadAccount",),
    "dead-accounts reactivate": ("partnerReactivateDeadAccount",),
    "dead-accounts dismiss": ("partnerDismissDeadAccount",),
    "dead-accounts remove": ("partnerRemoveDeadAccountNow",),
    "profile list": (),
    "profile show": (),
    "profile add": (),
    "profile remove": (),
    "profile set-secret": (),
    "profile path": (),
}
"""``partnerListCompanies`` appears wherever a company can be given by name."""


def operations_used() -> set[str]:
    return {operation for operations in COMMAND_OPERATIONS.values() for operation in operations}
